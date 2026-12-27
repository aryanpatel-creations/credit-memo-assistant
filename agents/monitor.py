"""Monitor agent: AI watching AI. Reads the run summary and the trace file,
computes health metrics and raises alerts. It can RECOMMEND suspending an
agent; a human flips the kill switch."""
import csv
import json
from pathlib import Path


def check_run(root, run_id, fail_threshold):
    root = Path(root)
    rows = []
    p = root / "output" / "run_summary.csv"
    if p.exists():
        with open(p) as f:
            rows = [r for r in csv.DictReader(f) if r["run_id"] == run_id]
    trace = root / "traces" / f"run_{run_id}.jsonl"
    events = []
    if trace.exists():
        with open(trace, encoding="utf-8") as fh:
            events = [json.loads(line) for line in fh]
    drafted = [r for r in rows if r["verifier_status"] in ("PASS", "FAIL")]
    fails = [r for r in drafted if r["verifier_status"] == "FAIL"]
    m = {
        "run_id": run_id,
        "applications": len(rows),
        "ready_for_human_review": sum(r["status"] == "READY_FOR_HUMAN_REVIEW" for r in rows),
        "returned_to_rm": sum(r["status"] == "RETURNED_TO_RM" for r in rows),
        "fallback_to_manual": sum(r["status"] == "MANUAL_QUEUE" for r in rows),
        "verifier_first_pass_rate": (sum(r["verifier_attempts"] == "1" and r["verifier_status"] == "PASS"
                                         for r in drafted) / len(drafted)) if drafted else None,
        "verifier_fail_rate": (len(fails) / len(drafted)) if drafted else None,
        "permission_denials": sum(e["event"] == "permission_denied" for e in events),
        "step_errors": sum(e["event"] == "step_error" for e in events),
        "avg_pipeline_ms": (sum(float(r["pipeline_ms"]) for r in rows) / len(rows)) if rows else None,
    }
    # quality signals from the database: uncertain extraction, and how often people overrule the draft
    try:
        from store.db import connect
        conn = connect(root)
        ids = [r["app_id"] for r in rows]
        if ids:
            q = ",".join("?" * len(ids))
            low = conn.execute(f"SELECT COUNT(DISTINCT app_id) n FROM flags WHERE code='DQ_LOW_CONFIDENCE_EXTRACTION' "  # nosec B608
                               f"AND app_id IN ({q})", ids).fetchone()["n"]
            m["low_confidence_rate"] = low / len(ids)
        d = conn.execute("SELECT COUNT(*) n, SUM(CASE WHEN draft_quality='Not usable' OR wrong_number_or_flag=1 "
                         "OR missed_risk=1 THEN 1 ELSE 0 END) bad FROM decisions").fetchone()
        m["human_reviews_total"] = d["n"]
        m["override_rate_all_time"] = (d["bad"] or 0) / d["n"] if d["n"] else None
    except Exception as e:                      # monitoring must never break processing
        m["db_metrics_error"] = repr(e)[:120]
    cfgp = root / "config" / "kill_switch.yaml"
    thr = {}
    if cfgp.exists():
        import yaml
        thr = (yaml.safe_load(cfgp.read_text()) or {}).get("monitoring", {}) or {}
    alerts = []
    if m.get("low_confidence_rate") is not None and m["low_confidence_rate"] > thr.get("low_confidence_alert_rate", 0.3):
        alerts.append(f"{m['low_confidence_rate']:.0%} of files had low-confidence extraction: check document "
                      "quality or new layouts before trusting throughput numbers.")
    if m.get("override_rate_all_time") is not None and m["human_reviews_total"] >= thr.get("override_min_reviews", 10) \
            and m["override_rate_all_time"] > thr.get("override_alert_rate", 0.2):
        alerts.append(f"Reviewers found problems in {m['override_rate_all_time']:.0%} of drafts: review the agents "
                      "before scaling up.")
    if m["verifier_fail_rate"] is not None and m["verifier_fail_rate"] > fail_threshold:
        alerts.append(f"Verifier fail rate {m['verifier_fail_rate']:.0%} is above {fail_threshold:.0%}: "
                      "recommend a human suspends memo_agent (config/kill_switch.yaml) and reviews prompts.")
    if m["permission_denials"]:
        alerts.append(f"{m['permission_denials']} permission denial(s) in this run: review the trace.")
    if m["step_errors"]:
        alerts.append(f"{m['step_errors']} step error(s): affected files went to the manual queue.")
    m["alerts"] = alerts
    (root / "output" / f"monitor_{run_id}.json").write_text(json.dumps(m, indent=2))
    if alerts:
        try:
            from store.db import connect, now
            c = connect(root)
            for a in alerts:
                c.execute("INSERT INTO alerts (ts, kind, message, run_id) VALUES (?,?,?,?)", (now(), "monitor", a, run_id))
        except Exception:
            pass
    return m
