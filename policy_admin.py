"""
policy_admin.py - lending-policy changes under maker-checker control.

A policy change is PROPOSED by one admin and must be APPROVED by a different
admin before it becomes config/policy.yaml. Every version is kept with its hash,
author, approver and time, and every memo records which version it used.
"""
import hashlib
import shutil
from pathlib import Path

import yaml

from store import audit
from store.db import now, tx

REQUIRED_RULE_KEYS = {"code", "metric", "operator", "threshold", "severity"}


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def validate(text):
    try:
        p = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ValueError(f"not valid YAML: {e}")
    if not isinstance(p, dict) or not isinstance(p.get("rules"), list) or not p["rules"]:
        raise ValueError("policy must contain a non-empty 'rules' list")
    for r in p["rules"]:
        missing = REQUIRED_RULE_KEYS - set(r)
        if missing:
            raise ValueError(f"rule {r.get('code', '?')} is missing {sorted(missing)}")
        if r["operator"] not in (">=", "<=", ">", "<"):
            raise ValueError(f"rule {r['code']}: operator must be one of >=, <=, >, <")
        if not isinstance(r["threshold"], (int, float)):
            raise ValueError(f"rule {r['code']}: threshold must be a number")
        if r["severity"] not in ("HIGH", "MEDIUM", "LOW"):
            raise ValueError(f"rule {r['code']}: severity must be HIGH, MEDIUM or LOW")
    for k in ("required_documents", "human_authority", "data_quality_checks"):
        if k not in p:
            raise ValueError(f"policy must contain '{k}'")
    return p


def register_current(conn, root):
    """Record the policy file in use as the ACTIVE version if nothing is registered yet."""
    if conn.execute("SELECT COUNT(*) n FROM policy_versions").fetchone()["n"]:
        return
    text = (Path(root) / "config" / "policy.yaml").read_text()
    v = str(yaml.safe_load(text).get("version", "0.1"))
    with tx(conn):
        conn.execute("INSERT INTO policy_versions (version, yaml, sha256, proposed_by, proposed_at, approved_by, "
                     "approved_at, status, note) VALUES (?,?,?,?,?,?,?,?,?)",
                     (v, text, _sha(text), "initial", now(), "initial", now(), "ACTIVE", "file in use at first start"))


def _next_version(conn):
    vs = [r["version"] for r in conn.execute("SELECT version FROM policy_versions")]
    nums = []
    for v in vs:
        try:
            nums.append(float(v))
        except ValueError:
            pass
    return f"{(max(nums) if nums else 0) + 0.1:.1f}"


def propose(conn, root, text, actor, note=""):
    p = validate(text)
    register_current(conn, root)
    version = _next_version(conn)
    p["version"] = version
    text = yaml.safe_dump(p, sort_keys=False, allow_unicode=True)
    with tx(conn):
        conn.execute("INSERT INTO policy_versions (version, yaml, sha256, proposed_by, proposed_at, status, note) "
                     "VALUES (?,?,?,?,?,?,?)", (version, text, _sha(text), actor, now(), "PROPOSED", note))
    audit.append(conn, actor, "policy_proposed", None, {"version": version, "note": note})
    return version


def approve(conn, root, version, actor):
    row = conn.execute("SELECT * FROM policy_versions WHERE version=?", (version,)).fetchone()
    if not row or row["status"] != "PROPOSED":
        raise ValueError("only a PROPOSED version can be approved")
    if row["proposed_by"] == actor:
        raise PermissionError("maker-checker: the approver must be a different person from the proposer")
    cfg = Path(root) / "config"
    hist = cfg / "policy_history"
    hist.mkdir(exist_ok=True)
    current = cfg / "policy.yaml"
    if current.exists():
        shutil.copy(current, hist / f"policy_before_{version}_{now().replace(':', '')}.yaml")
    current.write_text(row["yaml"])
    with tx(conn):
        conn.execute("UPDATE policy_versions SET status='SUPERSEDED' WHERE status='ACTIVE'")
        conn.execute("UPDATE policy_versions SET status='ACTIVE', approved_by=?, approved_at=? WHERE version=?",
                     (actor, now(), version))
    audit.append(conn, actor, "policy_approved", None, {"version": version, "sha256": row["sha256"]})


def reject(conn, version, actor, reason):
    with tx(conn):
        conn.execute("UPDATE policy_versions SET status='REJECTED', approved_by=?, approved_at=?, note=? "
                     "WHERE version=? AND status='PROPOSED'", (actor, now(), reason, version))
    audit.append(conn, actor, "policy_rejected", None, {"version": version, "reason": reason})
