"""
worker.py - takes jobs from the queue and runs the agents.

  python worker.py           # keep working (Ctrl+C to stop)
  python worker.py --once    # drain the queue, then exit (Task Scheduler / tests)

Several workers can run at the same time: claim() hands each job to one worker only.
"""
import os
import socket
import sys
import time
from pathlib import Path

from agents import monitor
from orchestrator import Orchestrator
from store import audit, jobs
from store.db import connect

ROOT = Path(__file__).parent


def drain(root=ROOT, max_jobs=None, worker=None, verbose=True):
    root = Path(root)
    worker = worker or f"{socket.gethostname()}-{os.getpid()}"
    conn = connect(root)
    recovered = jobs.recover_stale(conn)
    if recovered:
        audit.append(conn, worker, "jobs_recovered", None, {"count": recovered})
    orch, rows, n = None, [], 0
    while max_jobs is None or n < max_jobs:
        job = jobs.claim(conn, worker)
        if not job:
            break
        n += 1
        orch = orch or Orchestrator(root)
        try:
            row = orch.process(job["app_id"])
            jobs.complete(conn, job["id"])
            rows.append(row)
            if verbose:
                print(f"  {row['app_id']}: {row['status']} {row['flag_codes'] or ''}")
        except Exception as e:                       # infrastructure failure: retry with backoff
            status = jobs.fail(conn, job["id"], repr(e))
            audit.append(conn, worker, "job_failed", job["app_id"], {"error": repr(e)[:300], "now": status})
            if verbose:
                print(f"  {job['app_id']}: job failed ({status}) {e!r}")
    if orch:
        cfg = orch.cp.kill_cfg()
        monitor.check_run(root, orch.cp.run_id, cfg.get("verifier_fail_alert_threshold", 0.2))
    return rows


def main(argv):
    if "--once" in argv:
        drain(ROOT)
        return
    poll = float(os.environ.get("POLL_SECONDS", "10"))
    print(f"Worker running, polling every {poll:.0f}s. Ctrl+C to stop.")
    try:
        while True:
            drain(ROOT)
            time.sleep(poll)
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main(sys.argv[1:])
