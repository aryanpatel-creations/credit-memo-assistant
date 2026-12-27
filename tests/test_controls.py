"""
Control tests: prove the safety controls work, not just the happy path.
Run:  python -m pytest -q tests/        (or: python tests/test_controls.py)

Each test copies config + one synthetic application into a temporary folder,
so the real output/ folder is never touched.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import llm  # noqa: E402
from control_plane import ControlPlane, PermissionDenied  # noqa: E402
from orchestrator import Orchestrator  # noqa: E402


def sandbox(app_ids=("APP-001",)):
    tmp = Path(tempfile.mkdtemp(prefix="cm_test_"))
    shutil.copytree(ROOT / "config", tmp / "config")
    for a in app_ids:
        shutil.copytree(ROOT / "data" / "applications" / a, tmp / "data" / "applications" / a)
    return tmp


def set_switch(tmp, **kw):
    p = tmp / "config" / "kill_switch.yaml"
    cfg = yaml.safe_load(p.read_text())
    cfg.update(kw)
    p.write_text(yaml.safe_dump(cfg))


def run(tmp, app="APP-001"):
    o = Orchestrator(tmp)
    return o.process(tmp / "data" / "applications" / app), o


def test_kill_switch_sends_everything_to_manual():
    tmp = sandbox()
    set_switch(tmp, agentic_processing="off")
    row, _ = run(tmp)
    assert row["status"] == "MANUAL_QUEUE" and row["reason"] == "kill switch"
    assert not any((tmp / "output" / "memos").glob("*.md")), "no memo may be drafted when the switch is off"


def test_suspended_memo_agent_falls_back_but_keeps_facts():
    tmp = sandbox()
    set_switch(tmp, suspended_agents=["memo_agent"])
    row, _ = run(tmp)
    assert row["status"] == "MANUAL_QUEUE"
    assert (tmp / "output" / "facts" / "APP-001_facts.json").exists()
    assert not any((tmp / "output" / "memos").glob("*.md"))


def test_no_agent_can_record_a_credit_decision():
    tmp = sandbox()
    cp = ControlPlane(tmp)
    for agent in cp.registry["agents"]:
        try:
            cp.authorize(agent, "write:credit_decision", "APP-001")
            assert False, f"{agent} was allowed to decide"
        except PermissionDenied:
            pass
    events = [json.loads(l) for l in open(cp.trace_path)]
    assert sum(e["event"] == "permission_denied" for e in events) == len(cp.registry["agents"])


def test_agent_cannot_act_outside_its_permissions():
    tmp = sandbox()
    cp = ControlPlane(tmp)
    try:
        cp.authorize("memo_agent", "read:application_file", "APP-001")   # memo agent sees facts only
        assert False
    except PermissionDenied:
        pass
    try:
        cp.authorize("rogue_agent", "read:facts", "APP-001")
        assert False
    except PermissionDenied:
        pass


def test_unreadable_pdf_falls_back_to_manual():
    tmp = sandbox()
    (tmp / "data" / "applications" / "APP-001" / "financials.pdf").write_bytes(b"%PDF-1.4 not really a pdf")
    row, _ = run(tmp)
    assert row["status"] == "MANUAL_QUEUE" and row["reason"].startswith("error")


def test_missing_document_returns_file_to_rm():
    tmp = sandbox(("APP-007",))
    row, _ = run(tmp, "APP-007")
    assert row["status"] == "RETURNED_TO_RM" and "kyc_declaration.txt" in row["reason"]


def _with_narrative(text):
    original = llm.draft_narrative

    def fake(facts):
        return {"business_summary": text, "financial_commentary": "Fine.", "risk_commentary": "Fine."}, "fake"
    llm.draft_narrative = fake
    return original


def test_verifier_blocks_invented_number():
    tmp = sandbox()
    original = _with_narrative("Revenue grew strongly to INR 1,234.56 lakh last year.")
    try:
        row, _ = run(tmp)
    finally:
        llm.draft_narrative = original
    assert row["verifier_status"] == "FAIL" and row["status"] == "MANUAL_QUEUE"
    assert row["verifier_attempts"] == 2, "one redraft is allowed before fallback"


def test_verifier_blocks_decision_language():
    tmp = sandbox()
    original = _with_narrative("We consider that the loan should be approved.")
    try:
        row, _ = run(tmp)
    finally:
        llm.draft_narrative = original
    assert row["verifier_status"] == "FAIL"


def test_trace_can_rebuild_the_run():
    tmp = sandbox()
    row, o = run(tmp)
    events = [json.loads(l) for l in open(o.cp.trace_path)]
    ends = [e["agent"] for e in events if e["event"] == "step_end"]
    for agent in ["intake_agent", "spreading_agent", "banking_agent", "policy_agent",
                  "risk_agent", "memo_agent", "verifier_agent"]:
        assert agent in ends, f"{agent} missing from trace"
    assert events[-1]["event"] == "finished"


ALL_TESTS = [v for k, v in dict(globals()).items() if k.startswith("test_")]

if __name__ == "__main__":
    ok = 0
    for t in ALL_TESTS:
        try:
            t()
            ok += 1
            print("PASS", t.__name__)
        except AssertionError as e:
            print("FAIL", t.__name__, e)
    print(f"{ok}/{len(ALL_TESTS)} control tests passed")
