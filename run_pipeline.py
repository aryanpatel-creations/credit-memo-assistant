"""
run_pipeline.py - load every application in data/applications and process it.

  python run_pipeline.py            # register new folders, queue them, process the queue
  python run_pipeline.py --fresh    # wipe output/, traces/ and var/ (database, documents) first
  python run_pipeline.py APP-003    # only these applications
  python run_pipeline.py --source data/robustness   # another folder of loan files

Each folder goes through the same intake checks as an emailed or uploaded file
(intake_service.register_folder), then the worker processes the queue.
"""
import shutil
import sys
from pathlib import Path

import intake_service
import worker
from store.db import connect, get_application

ROOT = Path(__file__).parent


def main(argv):
    fresh = "--fresh" in argv
    source = "data/applications"
    if "--source" in argv:
        source = argv[argv.index("--source") + 1]
        argv = [a for a in argv if a != source]
    ids = [a for a in argv if not a.startswith("--")]
    if fresh:
        for d in ["output", "traces", "var"]:
            shutil.rmtree(ROOT / d, ignore_errors=True)
        (ROOT / "output").mkdir()
        (ROOT / "traces").mkdir()
    conn = connect(ROOT)
    base = ROOT / source
    for p in sorted(x for x in base.iterdir() if x.is_dir() and (not ids or x.name in ids)):
        if get_application(conn, p.name):
            continue
        try:
            intake_service.register_folder(ROOT, conn, p, "batch", "run_pipeline")
        except intake_service.Rejected as e:
            print(f"  {p.name}: rejected - {e}")
    rows = worker.drain(ROOT, verbose=False)
    print(f"\nProcessed {len(rows)} application(s)")
    print(f"{'APP':<8} {'STATUS':<24} {'VERIFIER':<9} FLAGS")
    for r in rows:
        print(f"{r['app_id']:<8} {r['status']:<24} {r['verifier_status']:<9} {r['flag_codes'] or '-'}")
    print("\nNext: python manage_users.py demo (first time), then python webapp.py")


if __name__ == "__main__":
    main(sys.argv[1:])
