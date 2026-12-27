"""
orchestrator.py - runs one application through the agents, in order, under the
control plane. A plain-Python state machine (no framework needed).

  INTAKE -> (missing docs? -> RETURN TO RM)
         -> EXTRACT -> SPREAD -> BANKING -> POLICY -> RISK
         -> DRAFT MEMO -> VERIFY -> (fail? redraft once -> still fail? -> MANUAL QUEUE)
         -> HUMAN REVIEW QUEUE   (a person decides; the system never does)

Any error, kill switch or suspension -> MANUAL QUEUE (the old process).

v3: documents are read from the encrypted document store, every result is saved
in the database, and every memo is stamped with code / policy / prompt / model versions.
"""
import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

from agents import banking, intake, memo, monitor, policy_agent, risk, spreading, verifier
from control_plane import AgentSuspended, ControlPlane, KillSwitchOn, PermissionDenied
from store import docstore, records, versions
from store.db import get_application

ROOT = Path(__file__).parent
FY_END_YEAR = 2026


def _append(path, row):
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if new:
            w.writeheader()
        w.writerow(row)


class Orchestrator:
    def __init__(self, root=ROOT, run_id=None):
        self.root = Path(root)
        self.cp = ControlPlane(self.root, run_id)
        self.conn = self.cp.conn
        self.policy = yaml.safe_load((self.root / "config" / "policy.yaml").read_text())
        bp = self.root / "config" / "benchmarks.yaml"
        self.benchmarks = yaml.safe_load(bp.read_text()) if bp.exists() else None
        for sub in ["memos", "facts"]:
            (self.root / "output" / sub).mkdir(parents=True, exist_ok=True)

    def _resolve(self, target):
        """Accept an application ID, or a plain folder (registered on the fly, used by tests)."""
        p = Path(str(target))
        if p.is_dir():
            app_id = p.name
            if not docstore.exists(self.root, app_id):
                import intake_service
                app_id = intake_service.register_folder(self.root, self.conn, p, "direct", enqueue=False)
            return app_id
        return str(target)

    def process(self, target):
        app_id = self._resolve(target)
        cp, t0 = self.cp, time.perf_counter()
        started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        row = {"run_id": cp.run_id, "app_id": app_id, "borrower": "", "sector": "", "amount_lakh": "",
               "status": "", "n_flags": 0, "n_high": 0, "flag_codes": "", "verifier_status": "NOT_RUN",
               "verifier_attempts": 0, "llm_mode": "", "pipeline_ms": 0, "started_at": started, "reason": ""}
        flags = []
        records.set_status(self.conn, app_id, "PROCESSING")
        try:
            with docstore.materialize(self.root, app_id) as app_folder:
                flags = self._run(app_id, app_folder, row)
        except KillSwitchOn as e:
            cp.to_manual_queue(app_id, str(e))
            row.update(status="MANUAL_QUEUE", reason="kill switch")
        except AgentSuspended as e:
            cp.to_manual_queue(app_id, str(e) + "; facts pack (if any) is in output/facts")
            row.update(status="MANUAL_QUEUE", reason=str(e))
        except PermissionDenied as e:
            cp.to_manual_queue(app_id, "permission denied: " + str(e))
            row.update(status="MANUAL_QUEUE", reason="permission denied")
        except Exception as e:                                      # any failure -> old process
            cp.to_manual_queue(app_id, "error: " + repr(e)[:200])
            row.update(status="MANUAL_QUEUE", reason="error: " + type(e).__name__)
        return self._finish(row, flags, t0)

    def _run(self, app_id, app_folder, row):
        cp = self.cp
        docs = cp.run_step("intake_agent", app_id, intake.check_documents, app_folder,
                           self.policy["required_documents"], reads=["read:application_file"])
        if docs["missing"]:
            flags = [{"code": "MISSING_DOCUMENT", "severity": "HIGH", "metric": "documents",
                      "observed": ";".join(docs["missing"]), "threshold": "all required",
                      "operator": "==", "message": "Required document(s) missing", "source": "intake",
                      "type": "completeness"}]
            cp.to_rm(app_id, docs["missing"])
            row.update(status="RETURNED_TO_RM", reason="missing: " + ";".join(docs["missing"]))
            return flags

        fileinfo = cp.run_step("intake_agent", app_id, intake.load_file, app_folder,
                               reads=["read:application_file"], writes=["write:extracted_data"])
        app = fileinfo["application"]
        row.update(borrower=app["borrower_name"], sector=app["sector"],
                   amount_lakh=app["loan_request"]["amount_lakh"])
        extracted = cp.run_step("intake_agent", app_id, intake.extract_financials, app_folder / "financials.pdf",
                                reads=["read:application_file"], writes=["write:extracted_data"])
        records.save_extraction(self.conn, app_id, extracted)
        # free text written by the borrower must never steer the AI: flag instruction-like content
        import gateway
        suspicious = [k for k in ("purpose",) if gateway.sanitize_free_text(app["loan_request"].get(k, ""))[1]]
        suspicious += ["collateral type"] if gateway.sanitize_free_text(app["collateral"].get("type", ""))[1] else []
        if suspicious:
            extracted.setdefault("dq_flags", []).append({
                "code": "DQ_SUSPICIOUS_TEXT", "severity": "HIGH", "metric": "free text",
                "observed": ", ".join(suspicious), "threshold": "plain description", "operator": "==",
                "message": "Borrower-supplied text contains instruction-like content; it was not passed to the AI.",
                "source": "application.json", "type": "data_quality"})
            cp.trace(app_id, "intake_agent", "suspicious_input", {"fields": suspicious})
        spread = cp.run_step("spreading_agent", app_id, spreading.compute_ratios, extracted, app,
                             self.policy["data_quality_checks"]["tolerance_lakh"],
                             reads=["read:extracted_data"], writes=["write:ratios"])
        bank = cp.run_step("banking_agent", app_id, banking.analyse, fileinfo["bank_rows"],
                           fileinfo["gst_rows"], extracted["latest"]["revenue"],
                           app["incorporation_year"], FY_END_YEAR, fileinfo["bank_format"],
                           reads=["read:application_file", "read:extracted_data"],
                           writes=["write:banking_metrics"])
        metrics = {**spread["ratios"], **bank["banking"]}
        records.save_metrics(self.conn, app_id, metrics)
        pol = cp.run_step("policy_agent", app_id, policy_agent.evaluate, self.policy, metrics,
                          spread["dq_flags"] + extracted.get("dq_flags", []),
                          reads=["read:policy", "read:ratios", "read:banking_metrics"],
                          writes=["write:policy_flags"])
        flags = pol["flags"]
        reg = cp.run_step("risk_agent", app_id, risk.build_register, flags,
                          reads=["read:policy_flags"], writes=["write:risk_register"])
        allowed = memo.allowed_numbers(app, extracted, spread["ratios"], bank["banking"], self.policy, pol,
                                       self.benchmarks)
        facts_pack = {"app_id": app_id, "application": app, "extracted": extracted,
                      "ratios": spread["ratios"], "banking": bank["banking"], "flags": flags,
                      "risk_register": reg["register"], "decision_authority": pol["decision_authority"]}
        (self.root / "output" / "facts" / f"{app_id}_facts.json").write_text(
            json.dumps(facts_pack, indent=2, default=str))

        # ---- draft + verify, one redraft allowed ----
        result, draft = None, None
        for attempt in (1, 2):
            draft = cp.run_step("memo_agent", app_id, memo.render, app, extracted, spread["ratios"],
                                bank["banking"], pol, reg["register"], cp.run_id, self.root, self.benchmarks,
                                reads=["read:facts", "read:policy_flags", "read:risk_register"],
                                writes=["write:memo_draft"])
            result = cp.run_step("verifier_agent", app_id, verifier.verify, draft["memo"], allowed,
                                 [f["code"] for f in flags], draft.get("facts"),
                                 reads=["read:facts", "read:policy_flags", "read:memo_draft"],
                                 writes=["write:verification"])
            row["verifier_attempts"] = attempt
            if result["status"] == "PASS":
                break
        row.update(verifier_status=result["status"], llm_mode=draft["model"])
        stamp = (f"\n## Verification stamp\n\n- Verifier: {result['status']} "
                 f"(attempt {row['verifier_attempts']})\n")
        if result["issues"]:
            stamp += "".join(f"- {i['check']}: {i['detail']}\n" for i in result["issues"])
        text = draft["memo"] + stamp
        memo_path = self.root / "output" / "memos" / f"{app_id}_memo.md"
        memo_path.write_text(text)
        version = records.save_memo(self.conn, app_id, text, result["status"], "memo_agent",
                                    versions.stamp(self.root, draft["model"]))
        if result["status"] == "PASS":
            cp.to_human_review(app_id, memo_path.relative_to(self.root), "PASS", len(flags),
                               pol["decision_authority"])
            row.update(status="READY_FOR_HUMAN_REVIEW", reason=f"memo v{version}")
        else:
            cp.to_manual_queue(app_id, "verifier failed twice; draft kept for reference only")
            row.update(status="MANUAL_QUEUE", reason="verifier failed")
        return flags

    def _finish(self, row, flags, t0):
        row["n_flags"] = len(flags)
        row["n_high"] = sum(1 for f in flags if f["severity"] == "HIGH")
        row["flag_codes"] = ";".join(f["code"] for f in flags)
        row["pipeline_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        _append(self.root / "output" / "run_summary.csv", row)
        for f in flags:
            _append(self.root / "output" / "flags.csv", {
                "run_id": row["run_id"], "app_id": row["app_id"], "code": f["code"], "severity": f["severity"],
                "metric": f["metric"], "observed": f["observed"], "operator": f["operator"],
                "threshold": f["threshold"], "type": f.get("type", "")})
        records.save_flags(self.conn, row["app_id"], flags)
        extra = {}
        if row["borrower"]:
            extra = {"borrower": row["borrower"], "sector": row["sector"], "amount_lakh": row["amount_lakh"]}
        records.set_status(self.conn, row["app_id"], row["status"], row["reason"], **extra)
        self.cp.trace(row["app_id"], "orchestrator", "finished", {"status": row["status"]})
        return row

    def run_all(self, targets):
        rows = [self.process(t) for t in targets]
        cfg = self.cp.kill_cfg()
        mon = monitor.check_run(self.root, self.cp.run_id, cfg.get("verifier_fail_alert_threshold", 0.2))
        return rows, mon
