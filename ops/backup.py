"""
backup.py - backup, restore and a timed disaster-recovery drill.

  python ops/backup.py backup                     # var/backups/cm-backup-<time>.zip
  python ops/backup.py restore <zip> <folder>     # restore into an EMPTY folder
  python ops/backup.py drill                      # backup -> restore elsewhere -> verify -> report

What is in a backup: the database (copied with SQLite's online backup, safe while
the app runs), the ENCRYPTED documents, config/, and a SHA-256 manifest.
What is NOT: the encryption key (var/secret.key). Keep the key in a different,
secure place: a backup that contains its own key is a data leak waiting to happen.
"""
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def backup(root=ROOT):
    root = Path(root)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = root / "var" / "backups" / f"cm-backup-{stamp}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp())
    src = sqlite3.connect(root / "var" / "cm.db")
    dst = sqlite3.connect(work / "cm.db")
    src.backup(dst)
    dst.close()
    src.close()
    files = {"var/cm.db": work / "cm.db"}
    for p in (root / "var" / "docs").rglob("*.enc"):
        files[p.relative_to(root).as_posix()] = p
    for p in (root / "config").rglob("*"):
        if p.is_file():
            files[p.relative_to(root).as_posix()] = p
    manifest = {name: _sha(p) for name, p in files.items()}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, p in files.items():
            z.write(p, name)
        z.writestr("MANIFEST.json", json.dumps({"created": stamp, "files": manifest}, indent=1))
    shutil.rmtree(work, ignore_errors=True)
    return out, len(files)


def restore(zip_path, target):
    target = Path(target)
    if target.exists() and any(target.iterdir()):
        raise SystemExit("restore target must be empty")
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        manifest = json.loads(z.read("MANIFEST.json"))["files"]
        for name in manifest:
            if ".." in Path(name).parts or Path(name).is_absolute():
                raise SystemExit(f"unsafe path in backup: {name}")
        z.extractall(target, members=list(manifest))
    bad = [n for n, h in manifest.items() if _sha(target / n) != h]
    if bad:
        raise SystemExit(f"checksum mismatch after restore: {bad[:5]}")
    return len(manifest)


def verify(root, key_from=None):
    """Audit chain intact, row counts readable, and one document decrypts."""
    from store import audit, docstore
    from store.db import connect
    if key_from:
        shutil.copy(Path(key_from) / "var" / "secret.key", Path(root) / "var" / "secret.key")
    conn = connect(root)
    ok, n, bad = audit.verify(conn)
    apps = conn.execute("SELECT COUNT(*) n FROM applications").fetchone()["n"]
    memos = conn.execute("SELECT COUNT(*) n FROM memos").fetchone()["n"]
    sample = conn.execute("SELECT app_id FROM applications WHERE purged_at IS NULL LIMIT 1").fetchone()
    decrypt_ok = True
    if sample and docstore.names(root, sample["app_id"]):
        try:
            docstore.read(root, sample["app_id"], docstore.names(root, sample["app_id"])[0])
        except Exception:
            decrypt_ok = False
    return {"audit_chain_ok": ok, "audit_events": n, "applications": apps, "memos": memos,
            "document_decrypts": decrypt_ok}


def drill(root=ROOT):
    t0 = time.perf_counter()
    z, nfiles = backup(root)
    t1 = time.perf_counter()
    target = Path(tempfile.mkdtemp(prefix="cm_restore_")) / "restored"
    restore(z, target)
    t2 = time.perf_counter()
    no_key = verify(target)          # without the key, documents must NOT decrypt
    with_key = verify(target, key_from=root)
    t3 = time.perf_counter()
    checks = {
        "checksums match after restore": True,
        "audit chain intact after restore": with_key["audit_chain_ok"],
        "same number of applications": with_key["applications"] == verify(root)["applications"],
        "documents unreadable without the separately-kept key": not no_key["document_decrypts"],
        "documents readable once the key is supplied": with_key["document_decrypts"],
    }
    L = ["# Backup and recovery drill", "",
         f"Backup file: {z.name} ({nfiles} files, {z.stat().st_size / 1024:.0f} KB)", "",
         "| Step | Time |", "|---|---|",
         f"| Backup | {t1 - t0:.2f} s |", f"| Restore to a new location | {t2 - t1:.2f} s |",
         f"| Verify | {t3 - t2:.2f} s |", f"| Total (recovery time in this drill) | {t3 - t0:.2f} s |", "",
         "| Check | Result |", "|---|---|"] + [f"| {k} | {'PASS' if v else 'FAIL'} |" for k, v in checks.items()]
    L += ["", f"Restored: {with_key['applications']} applications, {with_key['memos']} memos, "
          f"{with_key['audit_events']} audit events.",
          "Run this drill on a schedule (for example monthly) and keep the reports: regulators ask for tested recovery."]
    (Path(root) / "output").mkdir(exist_ok=True)
    (Path(root) / "output" / "dr_drill_report.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))
    return checks


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "drill":
        drill()
    elif a[0] == "backup":
        print(backup()[0])
    elif a[0] == "restore":
        print(restore(a[1], a[2]), "files restored")
