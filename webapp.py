"""
webapp.py - the screens people use (Flask, free and open source).

  python manage_users.py demo      # first time: creates one user per role, prints passwords ONCE
  python webapp.py                 # then open http://127.0.0.1:5000

Security built in: hashed passwords, login lockout, 30-minute session timeout,
role checks on every page, CSRF token on every form, security headers, masked
identifiers, upload checks (same as email intake), and every action in the
tamper-evident audit log. For a pilot on one machine; a bank would put it behind
the bank's single sign-on and HTTPS.
"""
import os
import secrets
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

import markdown
import yaml
from flask import (Flask, Response, abort, flash, g, redirect, render_template, request, session, url_for)
from markupsafe import Markup, escape

import intake_service
import policy_admin
import privacy
import review_service
import security
import worker
from store import audit, docstore, jobs
from store.db import connect, latest_memo, now, tx

ROOT = Path(__file__).parent


def _secret(root):
    env = os.environ.get("CM_SECRET_KEY")
    if env:
        return env
    p = Path(root) / "var" / "flask_secret"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_text(secrets.token_hex(32))
    return p.read_text().strip()


def create_app(root=ROOT, testing=False):
    root = Path(root)
    app = Flask(__name__, template_folder=str(ROOT / "web" / "templates"))
    app.config.update(SECRET_KEY=_secret(root), SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=os.environ.get("CM_SECURE_COOKIES") == "1",
                      MAX_CONTENT_LENGTH=10 * 1024 * 1024, TESTING=testing, CM_ROOT=root)
    idle = timedelta(minutes=int(os.environ.get("CM_SESSION_MINUTES", "30")))

    def db():
        if "conn" not in g:
            g.conn = connect(root)
            security.ensure_tables(g.conn)
        return g.conn

    @app.teardown_appcontext
    def _close(exc):
        c = g.pop("conn", None)
        if c is not None:
            c.close()

    @app.template_filter("mask")
    def _mask(v):
        return security.mask(v)

    @app.template_filter("md")
    def _md(text):
        lines = [ln[2:] if ln.startswith("> ") else ln for ln in security.mask(text or "").splitlines()]
        return Markup(markdown.markdown(str(escape("\n".join(lines))), extensions=["tables"]))  # nosec B704 - text HTML-escaped before markdown

    @app.before_request
    def _session():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        u = session.get("user")
        if u:
            last = datetime.fromisoformat(session.get("seen", now()))
            if datetime.now(timezone.utc) - last > idle:
                session.clear()
                flash("Session timed out. Please log in again.")
                return redirect(url_for("login"))
            session["seen"] = now()
        if request.method == "POST":
            if not secrets.compare_digest(request.form.get("csrf", ""), session.get("csrf", "")):
                abort(400, "missing or invalid form token")

    @app.after_request
    def _headers(resp):
        resp.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    def role_required(*roles):
        def deco(fn):
            @wraps(fn)
            def inner(*a, **kw):
                u = session.get("user")
                if not u:
                    return redirect(url_for("login", next=request.path))
                if roles and u["role"] not in roles:
                    audit.append(db(), u["username"], "access_denied", kw.get("app_id"), {"path": request.path})
                    abort(403)
                return fn(*a, **kw)
            return inner
        return deco

    def me():
        return session["user"]["username"]

    def minutes_since_open(app_id, status):
        t = session.get("opened", {}).get(f"{app_id}:{status}")
        if not t:
            return None
        return round((datetime.now(timezone.utc) - datetime.fromisoformat(t)).total_seconds() / 60, 2)

    # ------------------------------------------------------------ auth
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            name = request.form.get("username", "").strip()
            u = security.authenticate(db(), name, request.form.get("password", ""))
            if u == "locked":
                audit.append(db(), name, "login_locked", None, {})
                flash("Account locked after repeated failures. Try again in 15 minutes.")
            elif u:
                session.clear()
                session["csrf"] = secrets.token_hex(16)
                session["user"] = {"username": u["username"], "role": u["role"]}
                session["seen"] = now()
                audit.append(db(), u["username"], "login", None, {"role": u["role"]})
                return redirect(request.args.get("next") or url_for("dashboard"))
            else:
                audit.append(db(), name, "login_failed", None, {})
                flash("Wrong username or password.")
        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    def logout():
        if session.get("user"):
            audit.append(db(), me(), "logout", None, {})
        session.clear()
        return redirect(url_for("login"))

    # ------------------------------------------------------------ work
    @app.route("/")
    @role_required()
    def dashboard():
        c = db()
        counts = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) n FROM applications GROUP BY status")}
        role = session["user"]["role"]
        mine = {"analyst": ("READY_FOR_HUMAN_REVIEW", "INFO_REQUESTED"), "officer": ("SUBMITTED_TO_OFFICER",),
                "rm": ("RETURNED_TO_RM",)}.get(role, ())
        q = []
        if mine:
            # only "?" placeholders are built here; values are passed separately
            q = c.execute(f"SELECT * FROM applications WHERE status IN ({','.join('?' * len(mine))}) ORDER BY updated_at",  # nosec B608
                          mine).fetchall()
        ks = yaml.safe_load((root / "config" / "kill_switch.yaml").read_text())
        return render_template("dashboard.html", counts=counts, queue=q, ks=ks, jobs=jobs.counts(c))

    @app.route("/applications")
    @role_required()
    def applications():
        rows = db().execute("SELECT a.*, (SELECT COUNT(*) FROM flags f WHERE f.app_id=a.app_id) nflags "
                            "FROM applications a ORDER BY a.app_id").fetchall()
        return render_template("applications.html", rows=rows)

    @app.route("/app/<app_id>")
    @role_required()
    def app_detail(app_id):
        c = db()
        a = c.execute("SELECT * FROM applications WHERE app_id=?", (app_id,)).fetchone() or abort(404)
        audit.append(c, me(), "viewed", app_id, {})
        opened = session.get("opened", {})          # time study: when this person first opened the file
        opened.setdefault(f"{app_id}:{a['status']}", now())
        session["opened"] = opened
        return render_template(
            "app_detail.html", a=a, memo=latest_memo(c, app_id),
            memos=c.execute("SELECT version, author, verifier_status, created_at, model FROM memos WHERE app_id=? "
                            "ORDER BY version DESC", (app_id,)).fetchall(),
            flags=c.execute("SELECT * FROM flags WHERE app_id=?", (app_id,)).fetchall(),
            fields=c.execute("SELECT * FROM extracted_fields WHERE app_id=? AND confidence < 0.95 ORDER BY field",
                             (app_id,)).fetchall(),
            decisions=c.execute("SELECT * FROM decisions WHERE app_id=? ORDER BY id", (app_id,)).fetchall(),
            events=audit.for_app(c, app_id)[-40:], docs=docstore.names(root, app_id),
            decisions_list=list(review_service.DECISIONS))

    @app.route("/app/<app_id>/edit", methods=["POST"])
    @role_required("analyst")
    def app_edit(app_id):
        try:
            v, res = review_service.save_edit(db(), root, app_id, request.form["text"], me())
            flash(f"Saved as version {v}. Verifier: {res['status']}" +
                  ("" if res["status"] == "PASS" else " - " + "; ".join(i["detail"] for i in res["issues"][:5])))
        except review_service.WorkflowError as e:
            flash(str(e))
        return redirect(url_for("app_detail", app_id=app_id))

    @app.route("/app/<app_id>/submit", methods=["POST"])
    @role_required("analyst")
    def app_submit(app_id):
        f = request.form
        try:
            st = db().execute("SELECT status FROM applications WHERE app_id=?", (app_id,)).fetchone()
            mins = minutes_since_open(app_id, st["status"]) if st else None
            review_service.submit(db(), app_id, me(), f.get("quality", ""), int(f.get("corrections") or 0),
                                  f.get("wrong") == "yes", f.get("missed") == "yes", f.get("comments", ""), mins)
            flash("Submitted to the credit officer.")
        except (review_service.WorkflowError, ValueError) as e:
            flash(str(e))
        return redirect(url_for("app_detail", app_id=app_id))

    @app.route("/app/<app_id>/decide", methods=["POST"])
    @role_required("officer")
    def app_decide(app_id):
        f = request.form
        try:
            review_service.decide(db(), app_id, me(), f.get("decision"), f.get("conditions", ""), f.get("comments", ""),
                                  minutes_since_open(app_id, "SUBMITTED_TO_OFFICER"))
            flash(f"Decision recorded: {f.get('decision')}")
        except (review_service.WorkflowError, PermissionError) as e:
            flash(str(e))
        return redirect(url_for("app_detail", app_id=app_id))

    @app.route("/app/<app_id>/explanation")
    @role_required("officer", "analyst")
    def explanation(app_id):
        a = db().execute("SELECT * FROM applications WHERE app_id=?", (app_id,)).fetchone() or abort(404)
        d = db().execute("SELECT * FROM decisions WHERE app_id=? ORDER BY id DESC LIMIT 1", (app_id,)).fetchone()
        return render_template("explanation.html", a=a, d=d, f=review_service.principal_factors(root, app_id))

    @app.route("/app/<app_id>/doc/<name>")
    @role_required("analyst", "officer")
    def document(app_id, name):
        if name not in docstore.names(root, app_id):
            abort(404)
        audit.append(db(), me(), "document_viewed", app_id, {"file": name})
        mime = {".pdf": "application/pdf", ".csv": "text/csv", ".json": "application/json"}.get(Path(name).suffix, "text/plain")
        return Response(docstore.read(root, app_id, name), mimetype=mime,
                        headers={"Content-Disposition": f'attachment; filename="{app_id}_{name}"'})

    @app.route("/upload", methods=["GET", "POST"])
    @role_required("rm", "analyst")
    def upload():
        if request.method == "POST":
            f = request.files.get("file")
            if not f or not f.filename:
                flash("Choose a .zip file.")
                return redirect(url_for("upload"))
            tmp = Path(tempfile.mkdtemp()) / Path(f.filename).name
            f.save(tmp)
            try:
                app_id = intake_service.accept_zip(root, db(), tmp, "web_upload", me())
                flash(f"{app_id} received and queued.")
                if app.config["TESTING"]:
                    worker.drain(root, verbose=False)
                else:
                    threading.Thread(target=worker.drain, args=(root,), kwargs={"verbose": False}, daemon=True).start()
            except intake_service.Rejected as e:
                flash(f"Rejected: {e}")
            finally:
                tmp.unlink(missing_ok=True)
            return redirect(url_for("upload"))
        return render_template("upload.html")

    # ------------------------------------------------------------ admin
    @app.route("/admin", methods=["GET", "POST"])
    @role_required("admin")
    def admin():
        c = db()
        ks_path = root / "config" / "kill_switch.yaml"
        if request.method == "POST":
            act = request.form.get("action")
            try:
                if act == "killswitch":
                    ks = yaml.safe_load(ks_path.read_text())
                    ks["agentic_processing"] = request.form.get("state", "on")
                    ks["suspended_agents"] = request.form.getlist("suspend")
                    ks_path.write_text(yaml.safe_dump(ks, sort_keys=False))
                    audit.append(c, me(), "kill_switch_changed", None,
                                 {"state": ks["agentic_processing"], "suspended": ks["suspended_agents"],
                                  "reason": request.form.get("reason", "")})
                    flash("Kill switch settings saved.")
                elif act == "retry_job":
                    with tx(c):
                        c.execute("UPDATE jobs SET status='RETRY', attempts=0, run_after=? WHERE id=? AND status='DEAD'",
                                  (now(), int(request.form["job_id"])))
                    audit.append(c, me(), "job_retried", None, {"job": request.form["job_id"]})
                elif act == "create_user":
                    security.create_user(c, request.form["username"].strip(), request.form["password"], request.form["role"])
                    audit.append(c, me(), "user_created", None, {"user": request.form["username"], "role": request.form["role"]})
                    flash("User created.")
                elif act == "deactivate":
                    with tx(c):
                        c.execute("UPDATE users SET active=0 WHERE username=?", (request.form["username"],))
                    audit.append(c, me(), "user_deactivated", None, {"user": request.form["username"]})
                elif act == "propose_policy":
                    v = policy_admin.propose(c, root, request.form["yaml"], me(), request.form.get("note", ""))
                    flash(f"Policy version {v} proposed. A different admin must approve it.")
                elif act == "approve_policy":
                    policy_admin.approve(c, root, request.form["version"], me())
                    flash("Policy approved and now active.")
                elif act == "reject_policy":
                    policy_admin.reject(c, request.form["version"], me(), request.form.get("reason", ""))
            except (ValueError, PermissionError) as e:
                flash(str(e))
            return redirect(url_for("admin"))
        policy_admin.register_current(c, root)
        mon = sorted((root / "output").glob("monitor_*.json"))
        import json as _json
        return render_template("admin.html", ks=yaml.safe_load(ks_path.read_text()),
                               agents=list(yaml.safe_load((root / "config" / "agents_registry.yaml").read_text())["agents"]),
                               jobs=jobs.counts(c), dead=c.execute("SELECT * FROM jobs WHERE status='DEAD'").fetchall(),
                               users=c.execute("SELECT username, role, active, created_at FROM users").fetchall(),
                               roles=security.ROLES, policies=c.execute("SELECT version, sha256, proposed_by, proposed_at, approved_by, status, note FROM policy_versions ORDER BY proposed_at DESC").fetchall(),
                               policy_text=(root / "config" / "policy.yaml").read_text(),
                               monitor=_json.loads(mon[-1].read_text()) if mon else None)

    @app.route("/privacy", methods=["GET", "POST"])
    @role_required("admin")
    def privacy_page():
        c = db()
        if request.method == "POST":
            act = request.form.get("action")
            if act == "request":
                st, detail = privacy.request(c, root, request.form["app_id"].strip(), request.form["kind"], me(),
                                             request.form.get("note", ""))
                flash(f"{request.form['kind']} request: {st}. {detail}")
            elif act == "incident":
                privacy.log_incident(c, me(), request.form["title"], request.form["severity"],
                                     request.form.get("personal") == "yes", request.form.get("note", ""))
                flash("Incident logged. Follow the bank's breach procedure and DPDP Rules notification timelines.")
            elif act == "retention":
                ids = privacy.retention_run(c, root, me(), dry_run=request.form.get("dry") == "yes")
                flash(f"Retention {'(dry run) would purge' if request.form.get('dry') == 'yes' else 'purged'}: {', '.join(ids) or 'nothing due'}")
            return redirect(url_for("privacy_page"))
        return render_template("privacy.html",
                               consents=c.execute("SELECT * FROM consents ORDER BY id DESC LIMIT 100").fetchall(),
                               requests=c.execute("SELECT * FROM data_requests ORDER BY id DESC").fetchall(),
                               incidents=c.execute("SELECT * FROM incidents ORDER BY id DESC").fetchall(),
                               cfg=privacy.config(root))

    @app.route("/audit")
    @role_required("auditor", "admin")
    def audit_page():
        c = db()
        ok, n, bad = audit.verify(c)
        app_id = request.args.get("app_id", "").strip()
        if app_id:
            rows = c.execute("SELECT * FROM audit_events WHERE app_id=? ORDER BY seq DESC LIMIT 200", (app_id,)).fetchall()
        else:
            rows = c.execute("SELECT * FROM audit_events ORDER BY seq DESC LIMIT 200").fetchall()
        audit.append(c, me(), "audit_chain_verified", None, {"ok": ok, "events": n})
        return render_template("audit.html", ok=ok, n=n, bad=bad, rows=rows, app_id=app_id)

    return app


if __name__ == "__main__":
    host = os.environ.get("CM_HOST", "127.0.0.1")       # local only by default
    create_app(ROOT).run(host=host, port=int(os.environ.get("CM_PORT", "5000")), debug=False)
