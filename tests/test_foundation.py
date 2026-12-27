"""
Foundation tests: database, audit chain, encrypted document store, job queue, versions.
Run:  python -m pytest -q tests/
"""
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import intake_service  # noqa: E402
import worker  # noqa: E402
from store import audit, docstore, jobs  # noqa: E402
from store.db import connect  # noqa: E402


def sandbox(app_ids=("APP-001",), queue=True):
    tmp = Path(tempfile.mkdtemp(prefix="cm_found_"))
    shutil.copytree(ROOT / "config", tmp / "config")
    conn = connect(tmp)
    for a in app_ids:
        intake_service.register_folder(tmp, conn, ROOT / "data" / "applications" / a, "test", "pytest", enqueue=queue)
    return tmp, conn


def test_audit_chain_detects_tampering():
    tmp, conn = sandbox()
    worker.drain(tmp, verbose=False)
    ok, n, bad = audit.verify(conn)
    assert ok and n > 10
    seq = conn.execute("SELECT seq FROM audit_events ORDER BY seq LIMIT 1 OFFSET 5").fetchone()["seq"]
    conn.execute("UPDATE audit_events SET detail='{\"edited\": true}' WHERE seq=?", (seq,))
    ok, n, bad = audit.verify(conn)
    assert not ok and bad == seq, "a silent edit must break the chain at that row"


def test_audit_chain_detects_deletion():
    tmp, conn = sandbox()
    worker.drain(tmp, verbose=False)
    seq = conn.execute("SELECT seq FROM audit_events ORDER BY seq LIMIT 1 OFFSET 3").fetchone()["seq"]
    conn.execute("DELETE FROM audit_events WHERE seq=?", (seq,))
    assert audit.verify(conn)[0] is False


def test_documents_are_encrypted_at_rest():
    tmp, conn = sandbox(queue=False)
    raw = (docstore.folder(tmp, "APP-001") / "application.json.enc").read_bytes()
    assert b"SYNTHETIC" not in raw and b"borrower_name" not in raw
    with docstore.materialize(tmp, "APP-001") as work:
        assert b"borrower_name" in (work / "application.json").read_bytes()
        temp_path = work
    assert not temp_path.exists(), "decrypted copy must be deleted after use"


def test_duplicate_application_is_rejected():
    tmp, conn = sandbox()
    try:
        intake_service.register_folder(tmp, conn, ROOT / "data" / "applications" / "APP-001", "test")
        assert False
    except intake_service.Rejected as e:
        assert "duplicate" in str(e)


def test_queue_is_idempotent_and_exclusive():
    tmp, conn = sandbox()
    jid, created = jobs.enqueue(conn, "APP-001")
    assert not created, "the same application must not be queued twice"
    a = jobs.claim(conn, "w1")
    b = jobs.claim(conn, "w2")
    assert a is not None and b is None, "one job, one worker"


def test_failed_job_retries_then_dead_letters():
    tmp, conn = sandbox()
    j = jobs.claim(conn, "w1")
    assert jobs.fail(conn, j["id"], "disk full") == "RETRY"
    row = conn.execute("SELECT run_after, updated_at FROM jobs WHERE id=?", (j["id"],)).fetchone()
    assert row["run_after"] > row["updated_at"], "retry must wait (backoff)"
    assert jobs.fail(conn, j["id"], "disk full") == "RETRY"
    assert jobs.fail(conn, j["id"], "disk full") == "DEAD"
    assert jobs.claim(conn, "w1") is None


def test_stale_running_job_is_recovered():
    tmp, conn = sandbox()
    j = jobs.claim(conn, "w1")
    conn.execute("UPDATE jobs SET updated_at='2000-01-01T00:00:00+00:00' WHERE id=?", (j["id"],))
    assert jobs.recover_stale(conn) == 1
    assert jobs.claim(conn, "w2") is not None


def test_memo_is_stamped_with_versions_and_status_saved():
    tmp, conn = sandbox()
    worker.drain(tmp, verbose=False)
    m = conn.execute("SELECT * FROM memos WHERE app_id='APP-001'").fetchone()
    assert m["code_version"] and m["policy_version"].startswith("0.2+") and m["prompt_version"].startswith("p-")
    assert len(m["sha256"]) == 64
    app = conn.execute("SELECT status FROM applications WHERE app_id='APP-001'").fetchone()
    assert app["status"] == "READY_FOR_HUMAN_REVIEW"
    assert conn.execute("SELECT COUNT(*) n FROM metrics WHERE app_id='APP-001'").fetchone()["n"] > 10


def test_worker_crash_on_one_job_does_not_stop_the_queue():
    tmp, conn = sandbox(("APP-001", "APP-002"))
    import orchestrator
    original = orchestrator.Orchestrator.process

    def flaky(self, target):
        if target == "APP-001":
            raise OSError("simulated disk error")
        return original(self, target)
    orchestrator.Orchestrator.process = flaky
    try:
        rows = worker.drain(tmp, verbose=False)
    finally:
        orchestrator.Orchestrator.process = original
    assert [r["app_id"] for r in rows] == ["APP-002"]
    st = {r["app_id"]: r["status"] for r in conn.execute("SELECT app_id, status FROM jobs")}
    assert st["APP-001"] == "RETRY" and st["APP-002"] == "DONE"


ALL_TESTS = [v for k, v in dict(globals()).items() if k.startswith("test_")]
