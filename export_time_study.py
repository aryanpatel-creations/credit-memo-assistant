"""
export_time_study.py - one file for the time study: manual baseline (review.py --manual) plus
assisted reviews done in the web app. Paste output/reviews.csv into the workbook's Time_Study sheet.
Assisted minutes = analyst minutes (opening the file to submitting it). Officer minutes are kept
separately because the manual baseline also ends with an officer review.
"""
import csv
from pathlib import Path

from store.db import connect

ROOT = Path(__file__).parent
COLS = ["app_id", "mode", "reviewer", "started_at", "ended_at", "minutes", "draft_quality", "corrections",
        "wrong_number_or_flag", "wrong_note", "missed_risk", "missed_note", "human_decision", "comments"]


def main():
    rows = []
    manual = ROOT / "output" / "reviews_manual.csv"
    legacy = ROOT / "output" / "reviews.csv"
    src = manual if manual.exists() else (legacy if legacy.exists() else None)
    if src:
        rows += [r for r in csv.DictReader(open(src)) if r.get("mode") == "manual"]
    conn = connect(ROOT)
    for d in conn.execute("SELECT * FROM decisions WHERE analyst_minutes IS NOT NULL"):
        rows.append({"app_id": d["app_id"], "mode": "assisted", "reviewer": d["maker"], "started_at": "",
                     "ended_at": d["created_at"], "minutes": d["analyst_minutes"], "draft_quality": d["draft_quality"],
                     "corrections": d["corrections"], "wrong_number_or_flag": bool(d["wrong_number_or_flag"]),
                     "wrong_note": "", "missed_risk": bool(d["missed_risk"]), "missed_note": "",
                     "human_decision": d["decision"] or "", "comments": d["comments"] or ""})
    out = ROOT / "output" / "reviews.csv"
    if src == legacy:
        legacy.rename(manual)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {out} ({sum(r['mode'] == 'manual' for r in rows)} manual, "
          f"{sum(r['mode'] == 'assisted' for r in rows)} assisted)")


if __name__ == "__main__":
    main()
