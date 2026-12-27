"""
db.py - one SQLite database for everything the system needs to remember.

SQLite is a real, file-based SQL database that ships with Python: free, no
server to install, fine for one machine and a pilot. A bank would move the same
tables to PostgreSQL or Oracle; every query here is plain SQL with '?' parameters
so the change is mostly a different connect() function.

Database file: var/cm.db (override with the CM_DB environment variable).
"""
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
    app_id TEXT PRIMARY KEY, borrower TEXT, sector TEXT, amount_lakh REAL,
    source TEXT, received_at TEXT, status TEXT, status_reason TEXT, updated_at TEXT,
    legal_hold INTEGER DEFAULT 0, purged_at TEXT
);
CREATE TABLE IF NOT EXISTS extracted_fields (
    app_id TEXT, fy TEXT, field TEXT, value REAL, confidence REAL, method TEXT, label_seen TEXT,
    PRIMARY KEY (app_id, fy, field)
);
CREATE TABLE IF NOT EXISTS metrics (
    app_id TEXT, metric TEXT, value REAL, PRIMARY KEY (app_id, metric)
);
CREATE TABLE IF NOT EXISTS flags (
    id INTEGER PRIMARY KEY AUTOINCREMENT, app_id TEXT, code TEXT, severity TEXT, metric TEXT,
    observed TEXT, operator TEXT, threshold TEXT, type TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS memos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, app_id TEXT, version INTEGER, text TEXT, sha256 TEXT,
    verifier_status TEXT, author TEXT, code_version TEXT, policy_version TEXT, prompt_version TEXT,
    model TEXT, created_at TEXT, UNIQUE (app_id, version)
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, app_id TEXT, memo_version INTEGER, maker TEXT,
    checker TEXT, decision TEXT, conditions TEXT, comments TEXT, draft_quality TEXT,
    corrections INTEGER, wrong_number_or_flag INTEGER, missed_risk INTEGER, created_at TEXT,
    analyst_minutes REAL, officer_minutes REAL, decided_at TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, app_id TEXT, kind TEXT, status TEXT, attempts INTEGER DEFAULT 0,
    max_attempts INTEGER DEFAULT 3, run_after TEXT, worker TEXT, last_error TEXT,
    idempotency_key TEXT UNIQUE, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, actor TEXT, event TEXT, app_id TEXT,
    detail TEXT, prev_hash TEXT, hash TEXT
);
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY, pw_hash TEXT, role TEXT, active INTEGER DEFAULT 1, created_at TEXT
);
CREATE TABLE IF NOT EXISTS consents (
    id INTEGER PRIMARY KEY AUTOINCREMENT, app_id TEXT, consent_ref TEXT, purpose TEXT, scope TEXT,
    given_at TEXT, expires_at TEXT, source TEXT
);
CREATE TABLE IF NOT EXISTS data_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT, app_id TEXT, kind TEXT, requested_by TEXT, requested_at TEXT,
    status TEXT, completed_at TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT, opened_at TEXT, opened_by TEXT, title TEXT, severity TEXT,
    personal_data INTEGER, status TEXT, closed_at TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS policy_versions (
    version TEXT PRIMARY KEY, yaml TEXT, sha256 TEXT, proposed_by TEXT, proposed_at TEXT,
    approved_by TEXT, approved_at TEXT, status TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, kind TEXT, message TEXT, run_id TEXT,
    acknowledged_by TEXT
);
CREATE INDEX IF NOT EXISTS ix_jobs_status ON jobs (status, run_after);
CREATE INDEX IF NOT EXISTS ix_audit_app ON audit_events (app_id);
CREATE INDEX IF NOT EXISTS ix_flags_app ON flags (app_id);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db_path(root):
    return Path(os.environ.get("CM_DB") or Path(root) / "var" / "cm.db")


def connect(root):
    path = db_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)   # autocommit; we open transactions explicitly
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def _migrate(conn):
    """Add columns introduced after a database was first created."""
    have = {r["name"] for r in conn.execute("PRAGMA table_info(decisions)")}
    for col, typ in [("analyst_minutes", "REAL"), ("officer_minutes", "REAL"), ("decided_at", "TEXT")]:
        if col not in have:
            conn.execute(f"ALTER TABLE decisions ADD COLUMN {col} {typ}")  # nosec B608 - fixed names


class tx:
    """Write transaction that locks the database at the start (BEGIN IMMEDIATE), so two
    workers can never interleave half-finished writes."""

    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        return False


# ---------------- small helpers used across the app ----------------
def upsert_application(conn, app_id, **fields):
    fields["updated_at"] = now()
    row = conn.execute("SELECT app_id FROM applications WHERE app_id=?", (app_id,)).fetchone()
    if row:
        sets = ", ".join(f"{k}=?" for k in fields)
        # column names come from code (keyword arguments), never from user input; values are bound
        conn.execute(f"UPDATE applications SET {sets} WHERE app_id=?", (*fields.values(), app_id))  # nosec B608
    else:
        fields["app_id"] = app_id
        cols = ", ".join(fields)
        conn.execute(f"INSERT INTO applications ({cols}) VALUES ({', '.join('?' * len(fields))})",  # nosec B608
                     tuple(fields.values()))


def get_application(conn, app_id):
    return conn.execute("SELECT * FROM applications WHERE app_id=?", (app_id,)).fetchone()


def latest_memo(conn, app_id):
    return conn.execute("SELECT * FROM memos WHERE app_id=? ORDER BY version DESC LIMIT 1", (app_id,)).fetchone()
