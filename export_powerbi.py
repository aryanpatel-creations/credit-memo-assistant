"""
export_powerbi.py - collects every output into one workbook for Power BI:
output/powerbi_dataset.xlsx with tables Applications, Flags, Steps, Events,
Reviews (if any), IntakeLog (if the watcher ran) and Monitor. In Power BI: Get data -> Excel workbook.
"""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
OUT = ROOT / "output"


def main():
    sheets = {}
    sheets["Applications"] = pd.read_csv(OUT / "run_summary.csv")
    if (OUT / "flags.csv").exists():
        sheets["Flags"] = pd.read_csv(OUT / "flags.csv")
    events = []
    for t in sorted((ROOT / "traces").glob("run_*.jsonl")):
        for line in open(t):
            e = json.loads(line)
            e["detail"] = json.dumps(e.get("detail", {}))
            events.append(e)
    ev = pd.DataFrame(events)
    sheets["Events"] = ev
    if not ev.empty:
        sheets["Steps"] = ev[ev["event"] == "step_end"][["run_id", "app_id", "agent", "risk_tier", "duration_ms", "ts"]]
    if (OUT / "intake_log.csv").exists():
        sheets["IntakeLog"] = pd.read_csv(OUT / "intake_log.csv")
    if (OUT / "reviews.csv").exists():
        sheets["Reviews"] = pd.read_csv(OUT / "reviews.csv")
    # tables from the database (v3): human decisions, low-confidence figures, alerts, job states
    from store.db import connect
    conn = connect(ROOT)
    for name, q in [("Decisions", "SELECT app_id, memo_version, maker, checker, decision, draft_quality, corrections, "
                                  "wrong_number_or_flag, missed_risk, created_at FROM decisions"),
                    ("LowConfidence", "SELECT app_id, fy, field, confidence, method FROM extracted_fields "
                                      "WHERE confidence < 0.9"),
                    ("Alerts", "SELECT ts, kind, message, run_id FROM alerts"),
                    ("ApplicationsDB", "SELECT app_id, sector, amount_lakh, source, received_at, status, updated_at "
                                       "FROM applications")]:
        df = pd.read_sql_query(q, conn)
        if not df.empty:
            sheets[name] = df
    mons = [json.loads(p.read_text()) for p in sorted(OUT.glob("monitor_*.json"))]
    if mons:
        sheets["Monitor"] = pd.DataFrame([{k: (v if k != "alerts" else " | ".join(v)) for k, v in m.items()} for m in mons])
    path = OUT / "powerbi_dataset.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
    print("Wrote", path, {k: len(v) for k, v in sheets.items()})


if __name__ == "__main__":
    main()
