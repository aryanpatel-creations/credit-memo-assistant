"""
control_plane.py
----------------
The "rules of the road" every agent runs under:
  * Registry      - which agents exist, who owns them, their risk tier
  * Permissions   - an agent can only take actions listed for it
  * Kill switch   - stop everything, or suspend one agent
  * Trace store   - every step is written to a JSONL file so a run can be rebuilt
  * Queues        - human review queue and manual (fallback) queue

These map to the controls the RBI's December 2026 guidance asks for when
agents are used (bounded autonomy, ability to override/suspend, traceability,
fallback). See the project guide for the mapping table.
"""
import csv
import hashlib
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml

from store import audit
from store.db import connect

ROOT = Path(__file__).parent


class PermissionDenied(Exception):
    pass


class AgentSuspended(Exception):
    pass


class KillSwitchOn(Exception):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _hash(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:16]


class ControlPlane:
    def __init__(self, root=ROOT, run_id=None):
        self.root = Path(root)
        self.registry = yaml.safe_load((self.root / "config" / "agents_registry.yaml").read_text())
        self.kill_cfg_path = self.root / "config" / "kill_switch.yaml"
        self.run_id = run_id or datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        (self.root / "traces").mkdir(exist_ok=True)
        (self.root / "output").mkdir(exist_ok=True)
        self.trace_path = self.root / "traces" / f"run_{self.run_id}.jsonl"
        self.conn = connect(self.root)          # database: audit chain, applications, memos, jobs

    # ---------------- kill switch ----------------
    def kill_cfg(self):
        # Re-read on every check so an operator can flip it mid-run.
        return yaml.safe_load(self.kill_cfg_path.read_text())

    def check_running(self, agent_id):
        cfg = self.kill_cfg()
        if str(cfg.get("agentic_processing", "on")).lower() != "on":
            raise KillSwitchOn("Kill switch is ON: agentic processing stopped")
        if agent_id in (cfg.get("suspended_agents") or []):
            raise AgentSuspended(f"{agent_id} is suspended")

    # ---------------- permissions ----------------
    def authorize(self, agent_id, action, app_id=None):
        agents = self.registry["agents"]
        if agent_id not in agents:
            self.trace(app_id, agent_id, "permission_denied", {"action": action, "reason": "agent not in registry"})
            raise PermissionDenied(f"{agent_id} is not registered")
        if action in self.registry.get("human_only_actions", []):
            self.trace(app_id, agent_id, "permission_denied", {"action": action, "reason": "human-only action"})
            raise PermissionDenied(f"{action} is human-only; {agent_id} cannot do it")
        if action not in agents[agent_id]["allowed_actions"]:
            self.trace(app_id, agent_id, "permission_denied", {"action": action, "reason": "not in allowed_actions"})
            raise PermissionDenied(f"{agent_id} is not allowed to {action}")
        return True

    # ---------------- trace store ----------------
    def trace(self, app_id, agent_id, event, detail=None, duration_ms=None, inputs=None, outputs=None):
        rec = {
            "ts": _now(), "run_id": self.run_id, "app_id": app_id, "agent": agent_id, "event": event,
            "risk_tier": self.registry["agents"].get(agent_id, {}).get("risk_tier"),
            "duration_ms": duration_ms,
            "input_hash": _hash(inputs) if inputs is not None else None,
            "output_hash": _hash(outputs) if outputs is not None else None,
            "detail": detail or {},
        }
        with open(self.trace_path, "a") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        # the same event goes into the hash-chained audit log in the database
        audit.append(self.conn, agent_id, event, app_id,
                     {"run_id": self.run_id, "duration_ms": duration_ms, **(detail or {})})
        return rec

    def run_step(self, agent_id, app_id, fn, *args, reads=(), writes=(), **kwargs):
        """Run one agent step under all controls: kill switch, permissions, timing, trace."""
        self.check_running(agent_id)
        for a in list(reads) + list(writes):
            self.authorize(agent_id, a, app_id)
        t0 = time.perf_counter()
        self.trace(app_id, agent_id, "step_start", {"reads": list(reads), "writes": list(writes)})
        try:
            out = fn(*args, **kwargs)
        except Exception as e:
            ms = round((time.perf_counter() - t0) * 1000, 2)
            self.trace(app_id, agent_id, "step_error", {"error": repr(e)}, duration_ms=ms)
            raise
        ms = round((time.perf_counter() - t0) * 1000, 2)
        summary = out.get("_summary", {}) if isinstance(out, dict) else {}
        self.trace(app_id, agent_id, "step_end", summary, duration_ms=ms, inputs=args, outputs=out)
        return out

    # ---------------- queues ----------------
    def _append_csv(self, name, row):
        path = self.root / "output" / name
        new = not path.exists()
        with open(path, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(row.keys()))
            if new:
                w.writeheader()
            w.writerow(row)

    def to_human_review(self, app_id, memo_path, verifier_status, n_flags, authority):
        self._append_csv("review_queue.csv", {
            "run_id": self.run_id, "app_id": app_id, "queued_at": _now(), "memo_path": str(memo_path),
            "verifier_status": verifier_status, "policy_flags": n_flags, "decision_authority": authority,
            "status": "AWAITING_CREDIT_OFFICER"})
        self.trace(app_id, "orchestrator", "queued_for_human", {"authority": authority})

    def to_manual_queue(self, app_id, reason):
        """Fallback: the application goes down the old, fully manual path."""
        self._append_csv("manual_queue.csv", {
            "run_id": self.run_id, "app_id": app_id, "queued_at": _now(), "reason": reason,
            "next_step": "Analyst prepares memo manually using templates/manual_memo_template.md"})
        self.trace(app_id, "orchestrator", "fallback_to_manual", {"reason": reason})

    def to_rm(self, app_id, missing):
        self._append_csv("returned_to_rm.csv", {
            "run_id": self.run_id, "app_id": app_id, "queued_at": _now(), "missing_documents": ";".join(missing)})
        self.trace(app_id, "orchestrator", "returned_to_rm", {"missing": missing})
