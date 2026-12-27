"""
review.py - TIME-STUDY recorder for the MANUAL baseline (command line).

In v3 the assisted review happens in the web app (which records analyst and officer
minutes automatically). Use this script to time memos prepared WITHOUT the assistant:
  python review.py --manual APP-003
Then: python export_time_study.py  -> output/reviews.csv with manual + assisted rows.

(Original description below.)
review.py - the credit officer's screen (command-line version).

The ONLY place a credit decision is recorded, and it is recorded by a named
human. Also used for the time study:

  python review.py                    # review memos waiting in the queue (AI-assisted mode)
  python review.py --manual APP-003   # time a MANUAL memo for the baseline (no AI draft)

Every review writes one row to output/reviews.csv. Minutes are measured from
when the file is opened to when the officer submits.
"""
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "output"
DECISIONS = ["Recommend to committee", "Seek more information", "Return to RM", "Do not proceed"]
QUALITY = ["Usable as drafted", "Usable after edits", "Not usable"]


def now():
    return datetime.now(timezone.utc)


def ask(prompt, options=None, cast=str):
    while True:
        if options:
            for i, o in enumerate(options, 1):
                print(f"   {i}. {o}")
        v = input(prompt + " ").strip()
        try:
            if options:
                return options[int(v) - 1]
            return cast(v)
        except (ValueError, IndexError):
            print("   Please try again.")


def done_ids():
    p = OUT / "reviews.csv"
    if not p.exists():
        return set()
    with open(p) as f:
        return {(r["app_id"], r["mode"]) for r in csv.DictReader(f)}


def write_review(row):
    p = OUT / ("reviews_manual.csv" if row.get("mode") == "manual" else "reviews.csv")
    new = not p.exists()
    with open(p, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if new:
            w.writeheader()
        w.writerow(row)
    # human decisions also go into the trace so the audit trail is complete
    traces = sorted((ROOT / "traces").glob("run_*.jsonl"))
    if traces:
        with open(traces[-1], "a") as f:
            f.write(json.dumps({"ts": row["ended_at"], "app_id": row["app_id"], "agent": "HUMAN:" + row["reviewer"],
                                "event": "human_decision", "detail": {"decision": row["human_decision"],
                                                                      "mode": row["mode"]}}) + "\n")


def review(app_id, mode, reviewer, memo_path=None):
    start = now()
    print("\n" + "=" * 70)
    if mode == "assisted":
        print(f"{app_id}: open and read the draft memo -> {memo_path}")
        print("Check the numbers against the documents in data/applications/" + app_id)
    else:
        print(f"{app_id}: MANUAL baseline. Prepare the memo yourself from templates/manual_memo_template.md")
        print("using only the documents in data/applications/" + app_id)
    input("Press Enter when you have FINISHED preparing / checking the memo...")
    quality = ask("Quality of the AI draft?", QUALITY) if mode == "assisted" else "n/a (manual)"
    corrections = ask("How many corrections did you make to the draft? (number)", cast=int) if mode == "assisted" else 0
    wrong = ask("Did you find a WRONG number or flag in the draft? (y/n)").lower().startswith("y") if mode == "assisted" else False
    wrong_note = ask("Describe it:") if wrong else ""
    missed = ask("Did you find a risk the system MISSED? (y/n)").lower().startswith("y")
    missed_note = ask("Describe it:") if missed else ""
    decision = ask("YOUR credit decision for this file?", DECISIONS)
    comments = ask("Comments (optional):")
    end = now()
    row = {"app_id": app_id, "mode": mode, "reviewer": reviewer,
           "started_at": start.isoformat(timespec="seconds"), "ended_at": end.isoformat(timespec="seconds"),
           "minutes": round((end - start).total_seconds() / 60, 2), "draft_quality": quality,
           "corrections": corrections, "wrong_number_or_flag": wrong, "wrong_note": wrong_note,
           "missed_risk": missed, "missed_note": missed_note, "human_decision": decision, "comments": comments}
    write_review(row)
    print(f"Saved. {row['minutes']} minutes recorded.")


def main(argv):
    reviewer = input("Your name (reviewer): ").strip() or "unknown"
    if "--manual" in argv:
        ids = [a for a in argv if not a.startswith("--")]
        for app_id in ids:
            review(app_id, "manual", reviewer)
        return
    q = OUT / "review_queue.csv"
    if not q.exists():
        print("No review queue yet. Run: python run_pipeline.py")
        return
    with open(q) as f:
        items = [r for r in csv.DictReader(f)]
    done = done_ids()
    items = [r for r in items if (r["app_id"], "assisted") not in done]
    if not items:
        print("Nothing waiting for review.")
        return
    for r in items:
        print(f"{r['app_id']}  flags={r['policy_flags']}  authority={r['decision_authority']}")
    for r in items:
        if ask(f"Review {r['app_id']} now? (y/n)").lower().startswith("y"):
            review(r["app_id"], "assisted", reviewer, ROOT / r["memo_path"])


if __name__ == "__main__":
    main(sys.argv[1:])
