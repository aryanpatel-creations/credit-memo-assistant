"""
jobs.py - a job queue inside the database.

Why a queue: files can arrive faster than they are processed, a step can fail
for a temporary reason, and two workers must never process the same file.
  * enqueue()  - adds a job once (an idempotency key stops duplicates)
  * claim()    - a worker atomically takes the oldest waiting job
  * complete() / fail() - failures are retried with growing waits (backoff);
                 after max_attempts the job goes to DEAD (a "dead-letter" list
                 that a person must look at)
  * recover_stale() - jobs stuck RUNNING (worker crashed) go back to the queue
"""
from datetime import datetime, timedelta, timezone

from .db import now, tx

BACKOFF_SECONDS = 30


def _ts(dt):
    return dt.isoformat(timespec="seconds")


def enqueue(conn, app_id, kind="process", key=None, max_attempts=3):
    key = key or f"{kind}:{app_id}"
    with tx(conn):
        row = conn.execute("SELECT id FROM jobs WHERE idempotency_key=?", (key,)).fetchone()
        if row:
            return row["id"], False
        cur = conn.execute(
            "INSERT INTO jobs (app_id, kind, status, attempts, max_attempts, run_after, idempotency_key, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (app_id, kind, "QUEUED", 0, max_attempts, now(), key, now(), now()))
        return cur.lastrowid, True


def claim(conn, worker="worker-1"):
    with tx(conn):
        row = conn.execute(
            "SELECT * FROM jobs WHERE status IN ('QUEUED','RETRY') AND run_after<=? ORDER BY id LIMIT 1",
            (now(),)).fetchone()
        if not row:
            return None
        conn.execute("UPDATE jobs SET status='RUNNING', worker=?, updated_at=? WHERE id=?", (worker, now(), row["id"]))
        return dict(row) | {"status": "RUNNING", "worker": worker}


def complete(conn, job_id):
    with tx(conn):
        conn.execute("UPDATE jobs SET status='DONE', updated_at=? WHERE id=?", (now(), job_id))


def fail(conn, job_id, error):
    with tx(conn):
        j = conn.execute("SELECT attempts, max_attempts FROM jobs WHERE id=?", (job_id,)).fetchone()
        attempts = j["attempts"] + 1
        if attempts >= j["max_attempts"]:
            status, run_after = "DEAD", now()
        else:
            status = "RETRY"
            run_after = _ts(datetime.now(timezone.utc) + timedelta(seconds=BACKOFF_SECONDS * 2 ** (attempts - 1)))
        conn.execute("UPDATE jobs SET status=?, attempts=?, last_error=?, run_after=?, updated_at=? WHERE id=?",
                     (status, attempts, str(error)[:500], run_after, now(), job_id))
        return status


def recover_stale(conn, older_than_minutes=30):
    cutoff = _ts(datetime.now(timezone.utc) - timedelta(minutes=older_than_minutes))
    with tx(conn):
        cur = conn.execute("UPDATE jobs SET status='RETRY', updated_at=? WHERE status='RUNNING' AND updated_at<?",
                           (now(), cutoff))
        return cur.rowcount


def counts(conn):
    return {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
