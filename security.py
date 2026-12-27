"""
security.py - passwords, login lockout, roles, masking of personal identifiers.

Passwords are stored only as salted scrypt hashes (werkzeug, ships with Flask).
Five failed logins in 15 minutes lock the account for 15 minutes.
Identifiers (PAN, GSTIN, Aadhaar, account numbers, phone, e-mail) are masked
before anything is shown on screen or written to a log.
"""
import re
from datetime import datetime, timedelta, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from store.db import now, tx

ROLES = {
    "rm": "Relationship manager: uploads files, receives returned files",
    "analyst": "Credit analyst (MAKER): checks and edits the draft, submits to the officer",
    "officer": "Credit officer (CHECKER): records the credit decision",
    "admin": "Administrator: kill switch, jobs, users, policy versions, privacy requests",
    "auditor": "Auditor / model risk: read-only, verifies the audit chain",
}
LOCK_AFTER, LOCK_MINUTES = 5, 15

_PATTERNS = [
    (re.compile(r"\b(\d{2})([A-Z]{5})(\d{4})([A-Z])([0-9A-Z])Z([0-9A-Z])\b"), lambda m: f"{m.group(1)}XXXXX{m.group(3)[-2:]}XX{m.group(5)}Z{m.group(6)}"),  # GSTIN
    (re.compile(r"\b([A-Z]{3})([A-Z]{2})(\d{4})([A-Z])\b"), lambda m: f"XXXXX{m.group(3)[-2:]}XX"),          # PAN
    (re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"), lambda m: "XXXX XXXX " + m.group(0)[-4:]),                     # Aadhaar-like
    (re.compile(r"\b\d{9,18}\b"), lambda m: "X" * (len(m.group(0)) - 4) + m.group(0)[-4:]),                  # account no.
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), lambda m: m.group(0)[0] + "***@" + m.group(0).split("@")[1]),  # e-mail
    (re.compile(r"(?<!\d)(\+91[\s-]?)?[6-9]\d{9}(?!\d)"), lambda m: "XXXXXX" + m.group(0)[-4:]),             # mobile
]


def mask(text):
    if text is None:
        return text
    s = str(text)
    for pat, rep in _PATTERNS:
        s = pat.sub(rep, s)
    return s


def mask_obj(obj):
    if isinstance(obj, dict):
        return {k: mask_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [mask_obj(v) for v in obj]
    return mask(obj) if isinstance(obj, str) else obj


# ---------------- users ----------------
def ensure_tables(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS login_attempts (username TEXT, ts TEXT, ok INTEGER)")


def create_user(conn, username, password, role):
    if role not in ROLES:
        raise ValueError(f"unknown role {role}")
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    with tx(conn):
        conn.execute("INSERT INTO users (username, pw_hash, role, active, created_at) VALUES (?,?,?,1,?)",
                     (username, generate_password_hash(password), role, now()))


def set_password(conn, username, password):
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    with tx(conn):
        conn.execute("UPDATE users SET pw_hash=? WHERE username=?", (generate_password_hash(password), username))


def is_locked(conn, username):
    ensure_tables(conn)
    since = (datetime.now(timezone.utc) - timedelta(minutes=LOCK_MINUTES)).isoformat(timespec="seconds")
    rows = conn.execute("SELECT ok FROM login_attempts WHERE username=? AND ts>=? ORDER BY ts DESC",
                        (username, since)).fetchall()
    fails = 0
    for r in rows:                      # consecutive failures since the last success
        if r["ok"]:
            break
        fails += 1
    return fails >= LOCK_AFTER


def authenticate(conn, username, password):
    """Returns the user row, or None. Records every attempt."""
    ensure_tables(conn)
    if is_locked(conn, username):
        return "locked"
    u = conn.execute("SELECT * FROM users WHERE username=? AND active=1", (username,)).fetchone()
    ok = bool(u and check_password_hash(u["pw_hash"], password))
    with tx(conn):
        conn.execute("INSERT INTO login_attempts (username, ts, ok) VALUES (?,?,?)", (username, now(), int(ok)))
    return u if ok else None
