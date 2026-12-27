"""
score_public_extraction.py - test extraction on REAL annual reports you download.

1. Put PDFs in public_data/annual_reports/ (they are NOT committed to GitHub: see .gitignore).
2. For each, type the true figures (in INR lakh) into public_data/annual_report_truth.csv
   from the balance sheet and P&L pages. Delete the EXAMPLE row.
3. python public_data/score_public_extraction.py

It prints, per company and field: what the system read, the true value, and the
confidence it gave. Expect lower accuracy than on synthetic files: full annual
reports have notes, standalone + consolidated statements and many similar labels.
Low confidence and "lines incomplete" flags on these files are the safety net working.
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
from agents import fin_extract  # noqa: E402


def main():
    truth = defaultdict(dict)
    for r in csv.DictReader(open(HERE / "annual_report_truth.csv")):
        if r["company"].startswith("EXAMPLE"):
            continue
        truth[r["pdf_file"]][r["field"]] = float(r["value_lakh"])
    if not truth:
        print("No rows in annual_report_truth.csv yet (only the EXAMPLE row).")
        return
    ok = n = 0
    for pdf, fields in truth.items():
        path = HERE / "annual_reports" / pdf
        print(f"\n== {pdf}")
        try:
            r = fin_extract.extract(path)
        except Exception as e:
            print(f"   could not extract: {e}  -> in the pipeline this file goes to the manual queue")
            n += len(fields)
            continue
        for f, true in fields.items():
            got = r["latest"].get(f)
            good = got is not None and abs(got - true) <= max(0.5, abs(true) * 0.001)
            ok += good
            n += 1
            print(f"   {f:<18} read={got!s:<14} true={true:<14} conf={r['confidence'].get(f, '-')!s:<6} "
                  f"{'OK' if good else 'MISMATCH'}  label='{r['labels'].get(f, '')}'")
    print(f"\nFields correct: {ok}/{n}")


if __name__ == "__main__":
    main()
