"""
review_service.py - the human steps: analyst (maker) edits and submits, officer (checker) decides.

Rules enforced here, not only in the screens:
  * an edited memo is re-verified: every number must still trace to the facts
  * only a memo that passes verification can be submitted
  * the officer who decides must be a different person from the analyst who submitted
  * every step is written to the audit chain
"""
import json
from pathlib import Path

import yaml

from agents import memo as memo_agent, verifier
from store import audit, records, versions
from store.db import latest_memo, now, tx

DECISIONS = {
    "Recommend to committee": "DECIDED",
    "Do not proceed": "DECIDED",
    "Seek more information": "INFO_REQUESTED",
    "Return to RM": "RETURNED_TO_RM",
}


class WorkflowError(Exception):
    pass


def _facts(root, app_id):
    p = Path(root) / "output" / "facts" / f"{app_id}_facts.json"
    if not p.exists():
        raise WorkflowError("no facts pack for this application (was it processed?)")
    return json.loads(p.read_text())


def verify_text(root, app_id, text):
    f = _facts(root, app_id)
    root = Path(root)
    policy = yaml.safe_load((root / "config" / "policy.yaml").read_text())
    bp = root / "config" / "benchmarks.yaml"
    bench = yaml.safe_load(bp.read_text()) if bp.exists() else None
    allowed = memo_agent.allowed_numbers(f["application"], f["extracted"], f["ratios"], f["banking"], policy,
                                         {"flags": f["flags"]}, bench)
    body = text.split("\n## Verification stamp")[0]
    return verifier.verify(body, allowed, [x["code"] for x in f["flags"]], f)


def save_edit(conn, root, app_id, text, user):
    app = conn.execute("SELECT status FROM applications WHERE app_id=?", (app_id,)).fetchone()
    if not app or app["status"] not in ("READY_FOR_HUMAN_REVIEW", "INFO_REQUESTED"):
        raise WorkflowError("this application is not with the analyst")
    result = verify_text(root, app_id, text)
    body = text.split("\n## Verification stamp")[0].rstrip() + "\n"
    stamp = (f"\n## Verification stamp\n\n- Verifier: {result['status']} (analyst edit by {user})\n" +
             "".join(f"- {i['check']}: {i['detail']}\n" for i in result["issues"]))
    v = records.save_memo(conn, app_id, body + stamp, result["status"], user, versions.stamp(root, "human-edit"))
    audit.append(conn, user, "memo_edited", app_id, {"version": v, "verifier": result["status"],
                                                     "issues": len(result["issues"])})
    return v, result


def submit(conn, app_id, user, quality, corrections, wrong, missed, comments, minutes=None):
    app = conn.execute("SELECT status FROM applications WHERE app_id=?", (app_id,)).fetchone()
    if not app or app["status"] not in ("READY_FOR_HUMAN_REVIEW", "INFO_REQUESTED"):
        raise WorkflowError("this application is not with the analyst")
    m = latest_memo(conn, app_id)
    if not m or m["verifier_status"] != "PASS":
        raise WorkflowError("the latest memo version has not passed verification; fix it before submitting")
    with tx(conn):
        conn.execute("INSERT INTO decisions (app_id, memo_version, maker, draft_quality, corrections, "
                     "wrong_number_or_flag, missed_risk, comments, created_at, analyst_minutes) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (app_id, m["version"], user, quality, int(corrections), int(bool(wrong)), int(bool(missed)),
                      comments, now(), minutes))
    records.set_status(conn, app_id, "SUBMITTED_TO_OFFICER", f"memo v{m['version']} by {user}")
    audit.append(conn, user, "submitted_to_officer", app_id, {"memo_version": m["version"]})


def decide(conn, app_id, user, decision, conditions, comments, minutes=None):
    if decision not in DECISIONS:
        raise WorkflowError("unknown decision")
    app = conn.execute("SELECT status FROM applications WHERE app_id=?", (app_id,)).fetchone()
    if not app or app["status"] != "SUBMITTED_TO_OFFICER":
        raise WorkflowError("this application is not waiting for an officer")
    d = conn.execute("SELECT * FROM decisions WHERE app_id=? AND checker IS NULL ORDER BY id DESC LIMIT 1",
                     (app_id,)).fetchone()
    if d is None:
        raise WorkflowError("no submission found")
    if d["maker"] == user:
        raise PermissionError("maker-checker: the officer must be a different person from the analyst who submitted")
    with tx(conn):
        conn.execute("UPDATE decisions SET checker=?, decision=?, conditions=?, comments=COALESCE(comments,'') || ?, "
                     "officer_minutes=?, decided_at=? WHERE id=?",
                     (user, decision, conditions, f" | officer: {comments}" if comments else "", minutes, now(), d["id"]))
    records.set_status(conn, app_id, DECISIONS[decision], decision)
    audit.append(conn, f"HUMAN:{user}", "human_decision", app_id, {"decision": decision, "memo_version": d["memo_version"]})


# Plain-language reasons an officer can adapt when explaining the outcome to the borrower.
PLAIN = {
    "DSCR_BELOW_MIN": "Current cash accruals are not enough to cover all loan repayments with the margin the policy needs.",
    "DSCR_PROJ_AVG_BELOW_MIN": "Projected cash flows over the loan period do not cover repayments with the margin the policy needs.",
    "DSCR_PROJ_MIN_BELOW_FLOOR": "In at least one projected year, cash flows would not comfortably cover the instalments due.",
    "CURRENT_RATIO_BELOW_BENCHMARK": "Short-term liabilities are high compared with short-term assets.",
    "LEVERAGE_ABOVE_MAX": "The business already relies heavily on borrowed funds compared with the owners' funds.",
    "INTEREST_COVER_BELOW_MIN": "Operating profit leaves a thin cushion over interest costs.",
    "COLLATERAL_COVER_BELOW_MIN": "The security offered is low compared with the loan amount.",
    "CHEQUE_BOUNCES_ABOVE_MAX": "Several cheques issued by the business were returned unpaid in the last year.",
    "GST_REVENUE_MISMATCH": "Turnover in GST returns does not match the revenue in the financial statements.",
    "VINTAGE_BELOW_MIN": "The business has a shorter operating history than the policy needs.",
    "EXPOSURE_ABOVE_LIMIT": "The amount requested is above the limit for this loan product.",
}


def principal_factors(root, app_id):
    """Plain-language main factors behind the outcome, for telling the customer (RBI RAAI guidance para 150).
    Data-quality flags are internal (about our reading of documents), so they are not borrower reasons."""
    from agents.risk import LIBRARY
    import yaml
    f = _facts(root, app_id)
    pos, neg, internal = [], [], []
    flagged_metrics = set()
    for fl in f["flags"]:
        code = fl["code"][:-3] if fl["code"].endswith("_PY") else fl["code"]
        flagged_metrics.add(fl.get("metric"))
        if code.startswith("DQ_") or code.endswith("_NOT_COMPUTED"):
            internal.append(code)
            continue
        area = LIBRARY.get(code, ("Other",))[0]
        neg.append(f"{area}: {PLAIN.get(code, fl.get('message') or code)}")
    rules = {r["metric"]: r for r in yaml.safe_load(open(Path(root) / "config" / "policy.yaml"))["rules"]}
    r = f["ratios"]
    checks = [(["interest_coverage"], "Operating profit covers interest costs with the margin the policy needs"),
              (["current_ratio"], "Short-term assets cover short-term liabilities"),
              (["dscr", "dscr_proj_avg", "dscr_proj_min"], "Current and projected cash flows cover loan repayments"),
              (["tol_tnw"], "Borrowing is within the policy limit compared with the owners' funds"),
              (["collateral_coverage"], "The security offered covers the loan with the margin the policy needs")]
    for metrics, text in checks:
        ok = all(m in rules and isinstance(r.get(m), (int, float)) and m not in flagged_metrics and
                 (r[m] >= rules[m]["threshold"] if rules[m]["operator"] == ">=" else r[m] <= rules[m]["threshold"])
                 for m in metrics)
        if ok:
            pos.append(text)
    return {"negative": neg, "positive": pos, "internal": internal}
