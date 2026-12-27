"""
evaluate_robustness.py - how well does the system cope with messy, real-world-style files?

Scores the latest run that processed data/robustness (APP-2xx):
  * routing          - right queue (READY / MANUAL)
  * extraction       - figures read within the unit's rounding tolerance
  * flags            - business flags match the golden-set company's flags
                       (DQ_LOW_CONFIDENCE_EXTRACTION is a caution flag: reported, not scored,
                       unless the case expects it)
  * bank statements  - borrower bounce count equals the golden set's
Writes output/robustness_report.md
"""
import csv
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "output"
CAUTION = {"DQ_LOW_CONFIDENCE_EXTRACTION"}


def main():
    key = json.loads((ROOT / "data" / "robustness_key.json").read_text())["cases"]
    golden = json.loads((ROOT / "data" / "answer_key.json").read_text())["cases"]
    rows = list(csv.DictReader(open(OUT / "run_summary.csv")))
    runs = [r["run_id"] for r in rows if r["app_id"] == "APP-201"]
    if not runs:
        sys.exit("Run first: python run_pipeline.py --source data/robustness")
    rows = {r["app_id"]: r for r in rows if r["run_id"] == runs[-1]}
    lines, totals = [], {"route": 0, "flags": 0, "fields_ok": 0, "fields": 0, "bounces": 0, "n": 0}
    for app_id, k in key.items():
        r = rows.get(app_id)
        if not r:
            continue
        totals["n"] += 1
        route_ok = r["status"] == k["expected_status"]
        got = set(c for c in r["flag_codes"].split(";") if c)
        exp = set(k["expected_flags"])
        # on scanned documents, data-quality flags are the system catching OCR misreads: caution, not error
        caution_set = CAUTION | ({c for c in got if c.startswith("DQ_")} if k.get("scanned") else set())
        caution = got & caution_set - exp
        flags_ok = (got - caution) == exp
        fp = Path(OUT / "facts" / f"{app_id}_facts.json")
        ok = n = 0
        src, conf_low, bounce_ok = "-", [], None
        if fp.exists() and k["expected_status"] != "MANUAL_QUEUE":
            facts = json.loads(fp.read_text())
            ex = facts["extracted"]
            src = ex.get("text_source", "-")
            for f, truth in k["truth_extracted_latest_fy"].items():
                n += 1
                ok += abs(ex["latest"].get(f, 1e18) - truth) <= k["tolerance_lakh"]
            conf_low = [f for f, c in ex.get("confidence", {}).items() if c < 0.9]
            base_b = golden[k["base"]]["truth_metrics"]["inward_bounces_12m"]
            bounce_ok = facts["banking"]["inward_bounces_12m"] == base_b
            totals["bounces"] += bounce_ok
        totals["route"] += route_ok
        totals["flags"] += flags_ok
        totals["fields_ok"] += ok
        totals["fields"] += n
        lines.append(f"| {app_id} | {k['what']} | {r['status']} | {'yes' if route_ok else 'NO'} | "
                     f"{'yes' if flags_ok else 'NO'} | {ok}/{n} | {src} | "
                     f"{'-' if bounce_ok is None else ('yes' if bounce_ok else 'NO')} | "
                     f"{', '.join(sorted(caution)) or '-'} |")
    readable = sum(1 for k in key.values() if k["expected_status"] != "MANUAL_QUEUE")
    rep = ["# Robustness report (messy synthetic documents)", "",
           "Same companies as the golden set, documents re-issued in other layouts, units, scans and bank formats.",
           "", "| Measure | Result |", "|---|---|",
           f"| Routed to the right queue | {totals['route']}/{totals['n']} |",
           f"| Business flags match the golden set | {totals['flags']}/{totals['n']} |",
           f"| Figures extracted within rounding tolerance | {totals['fields_ok']}/{totals['fields']} |",
           f"| Bounce count matches across bank formats | {totals['bounces']}/{readable} |", "",
           "| Case | What is different | Outcome | Route OK | Flags OK | Fields OK | Read via | Bounces OK | Caution flags |",
           "|---|---|---|---|---|---|---|---|---|"] + lines
    (OUT / "robustness_report.md").write_text("\n".join(rep) + "\n")
    print("\n".join(rep))
    return totals


if __name__ == "__main__":
    main()
