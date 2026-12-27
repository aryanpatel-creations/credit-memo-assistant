"""
privacy.py - data-protection features for the DPDP Act, 2023 and DPDP Rules, 2025.

  * consent records       - captured at intake (purpose, scope, validity)
  * access request        - export everything held about an application (masked JSON)
  * erasure request       - delete documents and personal fields, UNLESS a legal
                            obligation requires the bank to keep them (e.g. a recorded
                            credit decision); the reason is written down either way
  * retention job         - deletes documents once the retention period ends
  * incident register     - personal-data breaches are logged and tracked

This is a design for a student pilot, not legal advice. A bank's DPO and legal team
decide retention periods and legal-hold rules (other laws, e.g. RBI record-keeping
and anti-money-laundering rules, can require longer retention).
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from security import mask_obj
from store import audit, docstore
from store.db import now, tx


def config(root):
    p = Path(root) / "config" / "privacy.yaml"
    return yaml.safe_load(p.read_text()) if p.exists() else {"document_retention_days": 365}


def access_export(conn, app_id, root=None):
    app = conn.execute("SELECT * FROM applications WHERE app_id=?", (app_id,)).fetchone()
    if not app:
        return None
    out = {
        "application": dict(app),
        "consents": [dict(r) for r in conn.execute("SELECT * FROM consents WHERE app_id=?", (app_id,))],
        "extracted_fields": [dict(r) for r in conn.execute("SELECT fy, field, value, confidence FROM extracted_fields WHERE app_id=?", (app_id,))],
        "metrics": {r["metric"]: r["value"] for r in conn.execute("SELECT * FROM metrics WHERE app_id=?", (app_id,))},
        "flags": [dict(r) for r in conn.execute("SELECT code, severity FROM flags WHERE app_id=?", (app_id,))],
        "decisions": [dict(r) for r in conn.execute("SELECT decision, conditions, created_at FROM decisions WHERE app_id=?", (app_id,))],
    }
    if root is not None:
        out["documents_held"] = docstore.names(root, app_id)
    return mask_obj(out)


def request(conn, root, app_id, kind, actor, note=""):
    """kind: 'access' or 'erasure'. Returns (status, detail)."""
    with tx(conn):
        cur = conn.execute("INSERT INTO data_requests (app_id, kind, requested_by, requested_at, status, note) "
                           "VALUES (?,?,?,?,?,?)", (app_id, kind, actor, now(), "OPEN", note))
        rid = cur.lastrowid
    if kind == "access":
        data = access_export(conn, app_id, root)
        out = Path(root) / "output" / "privacy" / f"access_{app_id}_{rid}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, indent=2, default=str))
        status, detail = "COMPLETED", str(out.relative_to(root))
    elif kind == "erasure":
        app = conn.execute("SELECT legal_hold FROM applications WHERE app_id=?", (app_id,)).fetchone()
        decided = conn.execute("SELECT COUNT(*) n FROM decisions WHERE app_id=?", (app_id,)).fetchone()["n"]
        if app and (app["legal_hold"] or decided):
            status = "RETAINED_LEGAL_OBLIGATION"
            detail = ("A credit decision or legal hold exists; records are kept as required by law. "
                      "Documents not needed for that purpose can be reviewed by the DPO.")
        else:
            erase(conn, root, app_id, actor, "erasure request")
            status, detail = "COMPLETED", "documents deleted; personal fields removed"
    else:
        raise ValueError(kind)
    with tx(conn):
        conn.execute("UPDATE data_requests SET status=?, completed_at=?, note=? WHERE id=?",
                     (status, now(), detail, rid))
    audit.append(conn, actor, f"privacy_{kind}", app_id, {"request_id": rid, "status": status})
    return status, detail


def erase(conn, root, app_id, actor, reason):
    docstore.purge(root, app_id)
    with tx(conn):
        conn.execute("UPDATE applications SET borrower='[erased]', purged_at=?, status_reason=? WHERE app_id=?",
                     (now(), f"erased: {reason}", app_id))
        conn.execute("DELETE FROM extracted_fields WHERE app_id=?", (app_id,))
        conn.execute("UPDATE memos SET text='[erased]' WHERE app_id=?", (app_id,))
    for p in [Path(root) / "output" / "memos" / f"{app_id}_memo.md", Path(root) / "output" / "facts" / f"{app_id}_facts.json"]:
        p.unlink(missing_ok=True)
    audit.append(conn, actor, "erased", app_id, {"reason": reason})


def retention_run(conn, root, actor="retention_job", dry_run=True):
    """Delete documents of applications received more than N days ago that are not under legal hold."""
    days = config(root).get("document_retention_days", 365)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    due = conn.execute("SELECT app_id FROM applications WHERE received_at < ? AND purged_at IS NULL "
                       "AND COALESCE(legal_hold,0)=0", (cutoff,)).fetchall()
    ids = [r["app_id"] for r in due]
    if not dry_run:
        for a in ids:
            docstore.purge(root, a)
            with tx(conn):
                conn.execute("UPDATE applications SET purged_at=? WHERE app_id=?", (now(), a))
            audit.append(conn, actor, "retention_purge", a, {"days": days})
    return ids


def log_incident(conn, actor, title, severity, personal_data, note=""):
    with tx(conn):
        cur = conn.execute("INSERT INTO incidents (opened_at, opened_by, title, severity, personal_data, status, note) "
                           "VALUES (?,?,?,?,?,?,?)", (now(), actor, title, severity, int(personal_data), "OPEN", note))
    audit.append(conn, actor, "incident_logged", None, {"id": cur.lastrowid, "personal_data": bool(personal_data)})
    return cur.lastrowid
