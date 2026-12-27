"""
Web app and security tests (Flask test client - no browser needed).
Run:  python -m pytest -q tests/
"""
import io
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import intake_service  # noqa: E402
import privacy  # noqa: E402
import review_service  # noqa: E402
import security  # noqa: E402
import worker  # noqa: E402
from store import audit  # noqa: E402
from store.db import connect  # noqa: E402
from webapp import create_app  # noqa: E402

PW = "correct-horse-battery"
USERS = [("rm1", "rm"), ("analyst1", "analyst"), ("officer1", "officer"), ("admin1", "admin"), ("admin2", "admin"),
         ("auditor1", "auditor")]


def setup(apps=("APP-001", "APP-003")):
    tmp = Path(tempfile.mkdtemp(prefix="cm_web_"))
    shutil.copytree(ROOT / "config", tmp / "config")
    conn = connect(tmp)
    for a in apps:
        intake_service.register_folder(tmp, conn, ROOT / "data" / "applications" / a, "test", "pytest")
    worker.drain(tmp, verbose=False)
    security.ensure_tables(conn)
    for u, r in USERS:
        security.create_user(conn, u, PW, r)
    app = create_app(tmp, testing=True)
    return tmp, conn, app


def client(app, user=None):
    c = app.test_client()
    with c.session_transaction() as s:
        s["csrf"] = "tok"
    if user:
        r = c.post("/login", data={"username": user, "password": PW, "csrf": "tok"})
        assert r.status_code == 302, f"login failed for {user}"
        with c.session_transaction() as s:
            s["csrf"] = "tok"
    return c


def test_login_required_and_security_headers():
    tmp, conn, app = setup(("APP-001",))
    r = client(app).get("/")
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    r = client(app).get("/login")
    for h in ["Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options"]:
        assert h in r.headers


def test_lockout_after_five_failures():
    tmp, conn, app = setup(("APP-001",))
    c = client(app)
    for _ in range(5):
        c.post("/login", data={"username": "analyst1", "password": "wrong-password", "csrf": "tok"})
    r = c.post("/login", data={"username": "analyst1", "password": PW, "csrf": "tok"})
    assert r.status_code == 200 and b"locked" in r.data


def test_form_without_csrf_token_is_refused():
    tmp, conn, app = setup(("APP-001",))
    c = client(app, "officer1")
    r = c.post("/app/APP-001/decide", data={"decision": "Do not proceed"})
    assert r.status_code == 400


def test_roles_are_enforced():
    tmp, conn, app = setup(("APP-001",))
    assert client(app, "analyst1").post("/app/APP-001/decide", data={"csrf": "tok"}).status_code == 403
    assert client(app, "officer1").post("/app/APP-001/submit", data={"csrf": "tok"}).status_code == 403
    assert client(app, "auditor1").get("/admin").status_code == 403
    assert client(app, "rm1").get("/app/APP-001/doc/application.json").status_code == 403
    assert client(app, "auditor1").get("/audit").status_code == 200


def test_full_maker_checker_flow_and_self_approval_block():
    tmp, conn, app = setup(("APP-001",))
    a = client(app, "analyst1")
    r = a.post("/app/APP-001/submit", data={"csrf": "tok", "quality": "Usable as drafted", "corrections": "0",
                                            "wrong": "no", "missed": "no", "comments": "ok"})
    assert conn.execute("SELECT status FROM applications WHERE app_id='APP-001'").fetchone()["status"] == "SUBMITTED_TO_OFFICER"
    try:
        review_service.decide(conn, "APP-001", "analyst1", "Do not proceed", "", "")
        assert False, "maker must not be able to check"
    except PermissionError:
        pass
    o = client(app, "officer1")
    o.post("/app/APP-001/decide", data={"csrf": "tok", "decision": "Recommend to committee",
                                        "conditions": "Quarterly stock statements", "comments": ""})
    d = conn.execute("SELECT * FROM decisions WHERE app_id='APP-001'").fetchone()
    assert d["maker"] == "analyst1" and d["checker"] == "officer1" and d["decision"] == "Recommend to committee"
    assert any(e["event"] == "human_decision" for e in audit.for_app(conn, "APP-001"))
    r = o.get("/app/APP-001/explanation")
    assert r.status_code == 200 and b"Factors" in r.data


def test_analyst_edit_with_invented_number_blocks_submission():
    tmp, conn, app = setup(("APP-001",))
    a = client(app, "analyst1")
    text = conn.execute("SELECT text FROM memos WHERE app_id='APP-001'").fetchone()["text"]
    bad = text.replace("## Financial commentary\n", "## Financial commentary\nRevenue will reach INR 9,999.99 lakh next year.\n")
    a.post("/app/APP-001/edit", data={"csrf": "tok", "text": bad})
    m = conn.execute("SELECT * FROM memos WHERE app_id='APP-001' ORDER BY version DESC").fetchone()
    assert m["version"] == 2 and m["verifier_status"] == "FAIL" and m["author"] == "analyst1"
    a.post("/app/APP-001/submit", data={"csrf": "tok", "quality": "x", "corrections": "1", "wrong": "no", "missed": "no"})
    assert conn.execute("SELECT status FROM applications WHERE app_id='APP-001'").fetchone()["status"] == "READY_FOR_HUMAN_REVIEW"


def test_identifiers_are_masked_on_screen_and_in_exports():
    tmp, conn, app = setup(("APP-001",))
    pages = [client(app, "officer1").get("/app/APP-001").data, client(app, "auditor1").get("/audit").data]
    for p in pages:
        assert b"SYNCZ0001Q" not in p
    st, path = privacy.request(conn, tmp, "APP-001", "access", "admin1")
    exported = (tmp / path).read_text()
    assert "SYNCZ0001Q" not in exported and "consent" in exported.lower()


def test_web_upload_runs_the_same_intake_checks():
    tmp, conn, app = setup(("APP-001",))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in (ROOT / "data" / "applications" / "APP-002").iterdir():
            z.write(f, f.name)
    buf.seek(0)
    rm = client(app, "rm1")
    rm.post("/upload", data={"csrf": "tok", "file": (buf, "APP-002.zip")}, content_type="multipart/form-data")
    assert conn.execute("SELECT status FROM applications WHERE app_id='APP-002'").fetchone()["status"] == "READY_FOR_HUMAN_REVIEW"
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../evil.txt", "x")
    bad.seek(0)
    r = rm.post("/upload", data={"csrf": "tok", "file": (bad, "evil.zip")}, content_type="multipart/form-data",
                follow_redirects=True)
    assert b"Rejected" in r.data


def test_kill_switch_from_admin_is_audited():
    tmp, conn, app = setup(("APP-001",))
    client(app, "admin1").post("/admin", data={"csrf": "tok", "action": "killswitch", "state": "off",
                                               "reason": "drill"})
    assert yaml.safe_load((tmp / "config" / "kill_switch.yaml").read_text())["agentic_processing"] == "off"
    ev = conn.execute("SELECT * FROM audit_events WHERE event='kill_switch_changed'").fetchone()
    assert ev and json.loads(ev["detail"])["reason"] == "drill"


def test_policy_change_needs_a_second_admin():
    tmp, conn, app = setup(("APP-001",))
    text = (tmp / "config" / "policy.yaml").read_text().replace("threshold: 500", "threshold: 400")
    client(app, "admin1").post("/admin", data={"csrf": "tok", "action": "propose_policy", "yaml": text, "note": "lower limit"})
    v = conn.execute("SELECT version FROM policy_versions WHERE status='PROPOSED'").fetchone()["version"]
    client(app, "admin1").post("/admin", data={"csrf": "tok", "action": "approve_policy", "version": v})
    assert conn.execute("SELECT status FROM policy_versions WHERE version=?", (v,)).fetchone()["status"] == "PROPOSED"
    client(app, "admin2").post("/admin", data={"csrf": "tok", "action": "approve_policy", "version": v})
    assert conn.execute("SELECT status FROM policy_versions WHERE version=?", (v,)).fetchone()["status"] == "ACTIVE"
    assert "threshold: 400" in (tmp / "config" / "policy.yaml").read_text()
    bad = client(app, "admin1").post("/admin", data={"csrf": "tok", "action": "propose_policy",
                                                     "yaml": "rules: []", "note": "x"}, follow_redirects=True)
    assert b"non-empty" in bad.data


def test_erasure_respects_legal_obligation():
    tmp, conn, app = setup(("APP-001", "APP-003"))
    review_service.submit(conn, "APP-001", "analyst1", "ok", 0, False, False, "")
    review_service.decide(conn, "APP-001", "officer1", "Do not proceed", "", "")
    st, _ = privacy.request(conn, tmp, "APP-001", "erasure", "admin1")
    assert st == "RETAINED_LEGAL_OBLIGATION"
    st, _ = privacy.request(conn, tmp, "APP-003", "erasure", "admin1")
    assert st == "COMPLETED" and not (tmp / "var" / "docs" / "APP-003").exists()
    assert conn.execute("SELECT borrower FROM applications WHERE app_id='APP-003'").fetchone()["borrower"] == "[erased]"


def test_audit_page_reports_tampering():
    tmp, conn, app = setup(("APP-001",))
    conn.execute("UPDATE audit_events SET actor='someone-else' WHERE seq=3")
    r = client(app, "auditor1").get("/audit")
    assert b"CHAIN BROKEN" in r.data




def test_web_review_records_minutes_for_the_time_study():
    tmp, conn, app = setup(("APP-001",))
    a = client(app, "analyst1")
    a.get("/app/APP-001")
    a.post("/app/APP-001/submit", data={"csrf": "tok", "quality": "Usable as drafted", "corrections": "0",
                                        "wrong": "no", "missed": "no"})
    o = client(app, "officer1")
    o.get("/app/APP-001")
    o.post("/app/APP-001/decide", data={"csrf": "tok", "decision": "Seek more information"})
    d = conn.execute("SELECT * FROM decisions WHERE app_id='APP-001'").fetchone()
    assert d["analyst_minutes"] is not None and d["officer_minutes"] is not None
    assert conn.execute("SELECT status FROM applications WHERE app_id='APP-001'").fetchone()["status"] == "INFO_REQUESTED"




def test_principal_factors_are_consistent_with_the_flags():
    tmp, conn, app = setup(("APP-012", "APP-001"))
    import review_service
    f12 = review_service.principal_factors(tmp, "APP-012")
    assert any("projected year" in x for x in f12["negative"])
    assert not any("projected cash flows" in x.lower() for x in f12["positive"])
    assert not any("Other:" in x for x in f12["negative"])
    f01 = review_service.principal_factors(tmp, "APP-001")
    assert f01["negative"] == [] and len(f01["positive"]) >= 3


ALL_TESTS = [v for k, v in dict(globals()).items() if k.startswith("test_")]
