"""
intake_service.py - the ONE way a loan file enters the system.

Used by the folder watcher (email automation), the web upload page and the
batch loader, so every entry route gets the same checks:
  * safe zip (no path tricks, size / count / type limits)
  * application ID present and well-formed, not already received
  * consent record captured (DPDP: purpose and scope of data use)
  * documents encrypted into the document store
  * application registered in the database and a processing job queued
  * every step written to the tamper-evident audit log
"""
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from store import audit, docstore, jobs
from store.db import get_application, now, tx, upsert_application

APP_ID = re.compile(r"^APP-\d{3,6}$")
ALLOWED_EXT = {".json", ".pdf", ".csv", ".txt"}
MAX_FILES = 20
MAX_UNZIPPED_BYTES = 25 * 1024 * 1024


class Rejected(Exception):
    pass


def safe_extract(zip_path, dest):
    """Unpack only if every entry is a plain, allowed file. Blocks 'zip slip' and zip bombs."""
    try:
        zf = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile:
        raise Rejected("not a valid zip file")
    with zf:
        files = [i for i in zf.infolist() if not i.is_dir()]
        if not files:
            raise Rejected("zip is empty")
        if len(files) > MAX_FILES:
            raise Rejected(f"too many files in zip ({len(files)} > {MAX_FILES})")
        if sum(i.file_size for i in files) > MAX_UNZIPPED_BYTES:
            raise Rejected("zip too large when unpacked")
        tops = set()
        for i in files:
            p = PurePosixPath(i.filename.replace("\\", "/"))
            if p.is_absolute() or ".." in p.parts or re.match(r"^[A-Za-z]:", i.filename):
                raise Rejected(f"unsafe path inside zip: {i.filename}")
            if len(p.parts) > 2:
                raise Rejected(f"nested folders not allowed: {i.filename}")
            if p.suffix.lower() not in ALLOWED_EXT:
                raise Rejected(f"file type not allowed: {p.name}")
            tops.add(p.parts[0] if len(p.parts) == 2 else "")
        if len(tops) > 1:
            raise Rejected("zip must contain the files directly, or inside ONE folder")
        for i in files:
            name = PurePosixPath(i.filename.replace("\\", "/")).name
            with zf.open(i) as src, open(Path(dest) / name, "wb") as out:
                shutil.copyfileobj(src, out)


def read_application(folder):
    p = Path(folder) / "application.json"
    if not p.exists():
        raise Rejected("application.json missing, so the application cannot be identified")
    try:
        app = json.loads(p.read_text())
    except json.JSONDecodeError:
        raise Rejected("application.json is not valid JSON")
    if not APP_ID.match(str(app.get("app_id", ""))):
        raise Rejected(f"application ID '{app.get('app_id')}' is not in the form APP-123")
    return app


def register_folder(root, conn, src_folder, source, actor="system", enqueue=True):
    """Register an unpacked loan file. Returns the application ID."""
    app = read_application(src_folder)
    app_id = app["app_id"]
    if get_application(conn, app_id) or docstore.exists(root, app_id):
        raise Rejected(f"duplicate: {app_id} was already received")
    files = docstore.put_folder(root, app_id, src_folder)
    with tx(conn):
        upsert_application(conn, app_id, borrower=app.get("borrower_name"), sector=app.get("sector"),
                           amount_lakh=(app.get("loan_request") or {}).get("amount_lakh"), source=source,
                           received_at=now(), status="QUEUED", status_reason="")
        c = app.get("consent")
        if c:
            conn.execute("INSERT INTO consents (app_id, consent_ref, purpose, scope, given_at, expires_at, source) "
                         "VALUES (?,?,?,?,?,?,?)", (app_id, c.get("consent_ref"), c.get("purpose"),
                                                     ",".join(c.get("scope", [])), c.get("given_at"),
                                                     c.get("expires_at"), source))
    audit.append(conn, actor, "received", app_id, {"source": source, "files": files, "consent": bool(c)})
    if enqueue:
        jobs.enqueue(conn, app_id)
        audit.append(conn, actor, "job_queued", app_id, {})
    return app_id


def accept_zip(root, conn, zip_path, source, actor="system"):
    """Validate and register a zip. Raises Rejected with a reason a person can act on."""
    zip_path = Path(zip_path)
    if zip_path.suffix.lower() != ".zip":
        audit.append(conn, actor, "rejected_at_intake", None, {"file": zip_path.name, "reason": "not a zip"})
        raise Rejected("only .zip files are accepted")
    work = Path(tempfile.mkdtemp(prefix="intake_"))
    try:
        safe_extract(zip_path, work)
        return register_folder(root, conn, work, source, actor)
    except Rejected as e:
        audit.append(conn, actor, "rejected_at_intake", None, {"file": zip_path.name, "reason": str(e)})
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
