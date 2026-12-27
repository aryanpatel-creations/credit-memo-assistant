"""
audit.py - tamper-evident audit log.

Every event is stored with the hash of the event before it (a hash chain, the
same idea a blockchain uses, without the blockchain). If anyone edits or deletes
an old row, every hash after it stops matching and verify() reports the first
broken row. This gives the "reconstruct what happened" property regulators ask
for, and makes silent edits detectable.
"""
import hashlib
import json

from .db import now, tx

GENESIS = "0" * 64


def _digest(prev_hash, ts, actor, event, app_id, detail):
    payload = json.dumps({"ts": ts, "actor": actor, "event": event, "app_id": app_id, "detail": detail},
                         sort_keys=True, default=str)
    return hashlib.sha256((prev_hash + payload).encode()).hexdigest()


def append(conn, actor, event, app_id=None, detail=None):
    detail_json = json.dumps(detail or {}, sort_keys=True, default=str)
    ts = now()
    with tx(conn):
        row = conn.execute("SELECT hash FROM audit_events ORDER BY seq DESC LIMIT 1").fetchone()
        prev = row["hash"] if row else GENESIS
        h = _digest(prev, ts, actor, event, app_id, detail_json)
        conn.execute("INSERT INTO audit_events (ts, actor, event, app_id, detail, prev_hash, hash) "
                     "VALUES (?,?,?,?,?,?,?)", (ts, actor, event, app_id, detail_json, prev, h))
    return h


def verify(conn):
    """Returns (ok, events_checked, first_bad_seq or None)."""
    prev = GENESIS
    n = 0
    for r in conn.execute("SELECT * FROM audit_events ORDER BY seq"):
        n += 1
        if r["prev_hash"] != prev or _digest(prev, r["ts"], r["actor"], r["event"], r["app_id"], r["detail"]) != r["hash"]:
            return False, n, r["seq"]
        prev = r["hash"]
    return True, n, None


def for_app(conn, app_id):
    return conn.execute("SELECT * FROM audit_events WHERE app_id=? ORDER BY seq", (app_id,)).fetchall()
