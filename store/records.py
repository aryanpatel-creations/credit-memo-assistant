"""records.py - writes each processing result into the database."""
import hashlib
import json

from .db import now, tx, upsert_application


def save_extraction(conn, app_id, extracted):
    conf = extracted.get("confidence", {})
    method = extracted.get("method", {})
    labels = extracted.get("labels", {})
    with tx(conn):
        conn.execute("DELETE FROM extracted_fields WHERE app_id=?", (app_id,))
        for fy_key in ("prev", "latest"):
            fy = extracted.get(f"fy_{fy_key}", fy_key)
            for field, value in extracted[fy_key].items():
                conn.execute("INSERT INTO extracted_fields (app_id, fy, field, value, confidence, method, label_seen) "
                             "VALUES (?,?,?,?,?,?,?)", (app_id, fy, field, value, conf.get(field, 1.0),
                                                       method.get(field, "exact"), labels.get(field, "")))


def save_metrics(conn, app_id, metrics):
    with tx(conn):
        conn.execute("DELETE FROM metrics WHERE app_id=?", (app_id,))
        for k, v in metrics.items():
            if isinstance(v, (int, float)):
                conn.execute("INSERT INTO metrics (app_id, metric, value) VALUES (?,?,?)", (app_id, k, float(v)))


def _txt(v):
    if isinstance(v, float):
        return f"{v:,.4f}".rstrip("0").rstrip(".")
    return v if isinstance(v, str) else json.dumps(v)


def save_flags(conn, app_id, flags):
    with tx(conn):
        conn.execute("DELETE FROM flags WHERE app_id=?", (app_id,))
        for f in flags:
            conn.execute("INSERT INTO flags (app_id, code, severity, metric, observed, operator, threshold, type, "
                         "created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                         (app_id, f["code"], f["severity"], str(f.get("metric")), _txt(f.get("observed")),
                          f.get("operator"), _txt(f.get("threshold")), f.get("type", ""), now()))


def save_memo(conn, app_id, text, verifier_status, author, stamp):
    with tx(conn):
        row = conn.execute("SELECT COALESCE(MAX(version),0) v FROM memos WHERE app_id=?", (app_id,)).fetchone()
        version = row["v"] + 1
        conn.execute("INSERT INTO memos (app_id, version, text, sha256, verifier_status, author, code_version, "
                     "policy_version, prompt_version, model, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (app_id, version, text, hashlib.sha256(text.encode()).hexdigest(), verifier_status, author,
                      stamp["code_version"], stamp["policy_version"], stamp["prompt_version"], stamp["model"], now()))
    return version


def set_status(conn, app_id, status, reason="", **extra):
    with tx(conn):
        upsert_application(conn, app_id, status=status, status_reason=reason, **extra)
