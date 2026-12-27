"""
watch_inbox.py - the automation trigger.

Watches an INBOX folder. When a loan file arrives as a .zip (for example saved
there by a Power Automate flow from an email attachment), it:
  1. waits until the file has finished copying,
  2. checks the zip is safe (no path tricks, size and file-type limits),
  3. rejects duplicates (same application ID already received),
  4. encrypts it into the document store and queues a job (intake_service.py),
  5. lets the worker run every agent (kill switch and permissions still apply),
  6. writes a notification JSON (and a copy of the memo) to the OUTBOX folder,
     which a second Power Automate flow turns into an email or Teams message,
  7. moves the zip to inbox/processed or inbox/rejected and logs everything
     in output/intake_log.csv.

  python watch_inbox.py           # keep watching (Ctrl+C to stop)
  python watch_inbox.py --once    # process what is there now and exit (for Task Scheduler / n8n)

Folders come from .env (defaults in brackets):
  INBOX_DIR   [./inbox]      e.g. C:\\Users\\you\\OneDrive - UPES\\CreditMemo\\inbox
  OUTBOX_DIR  [./outbox]     e.g. C:\\Users\\you\\OneDrive - UPES\\CreditMemo\\outbox
  POLL_SECONDS [30]   STABLE_SECONDS [3]
"""
import csv
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

ROOT = Path(__file__).parent


from intake_service import MAX_FILES, Rejected, accept_zip  # noqa: E402  (shared intake checks)


def now():
    return datetime.now(timezone.utc)


def settings(root=ROOT):
    root = Path(root)
    inbox = Path(os.environ.get("INBOX_DIR", root / "inbox"))
    outbox = Path(os.environ.get("OUTBOX_DIR", root / "outbox"))
    for d in [inbox, inbox / "processed", inbox / "rejected", outbox / "notifications", outbox / "memos"]:
        d.mkdir(parents=True, exist_ok=True)
    return inbox, outbox


def is_stable(path, wait):
    """A file still being copied (or synced by OneDrive) keeps changing size."""
    try:
        s1 = path.stat().st_size
        time.sleep(wait)
        s2 = path.stat().st_size
    except FileNotFoundError:
        return False
    return s1 == s2 and s1 > 0


def log(root, row):
    path = Path(root) / "output" / "intake_log.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if new:
            w.writeheader()
        w.writerow(row)


def notify(outbox, name, payload):
    """One JSON per event. Written in the system temp folder first (outside OneDrive),
    then moved in complete, so the sync client and the Power Automate trigger never
    see a half-written file or a temporary name."""
    target = outbox / "notifications" / f"{name}.json"
    fd, tmp = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(payload, indent=2))
    shutil.move(tmp, target)


def finish(root, outbox, zip_path, received, picked, stamp, app_id, row, rejected_reason, run_id):
    if rejected_reason is not None:
        outcome, reason = "REJECTED_AT_INTAKE", rejected_reason
    else:
        outcome, reason = row["status"], row["reason"]
    done = now()
    payload = {
        "app_id": app_id or None, "file": zip_path.name, "status": outcome, "reason": reason,
        "borrower": row["borrower"] if row else None,
        "flags": row["flag_codes"].split(";") if row and row["flag_codes"] else [],
        "verifier_status": row["verifier_status"] if row else None,
        "received_at": received.isoformat(timespec="seconds"), "ready_at": done.isoformat(timespec="seconds"),
        "minutes_received_to_ready": round((done - received).total_seconds() / 60, 2),
        "memo_file": None, "synthetic_data": True,
        "message": MESSAGES.get(outcome, "See reason."),
    }
    if outcome == "READY_FOR_HUMAN_REVIEW":
        memo = Path(root) / "output" / "memos" / f"{app_id}_memo.md"
        shutil.copy(memo, outbox / "memos" / memo.name)
        payload["memo_file"] = memo.name
    notify(outbox, f"{stamp}_{app_id or zip_path.stem}_{outcome}", payload)
    log(root, {"received_at": payload["received_at"], "picked_at": picked.isoformat(timespec="seconds"),
               "finished_at": payload["ready_at"], "file": zip_path.name, "app_id": app_id,
               "outcome": outcome, "reason": reason, "flags": ";".join(payload["flags"]),
               "minutes_received_to_ready": payload["minutes_received_to_ready"], "run_id": run_id})
    return payload


MESSAGES = {
    "READY_FOR_HUMAN_REVIEW": "Draft memo verified and waiting for the credit officer.",
    "RETURNED_TO_RM": "File incomplete. Returned to the relationship manager for documents.",
    "MANUAL_QUEUE": "Sent to the manual process (error, failed verification or kill switch).",
    "REJECTED_AT_INTAKE": "File not accepted. Nothing was processed.",
}


def scan(root=ROOT, stable_seconds=None, verbose=True):
    """1) accept every stable file in the inbox (checks + queue), 2) let the worker drain
    the queue, 3) write one notification per file."""
    import worker
    from store.db import connect
    root = Path(root)
    inbox, outbox = settings(root)
    wait = float(stable_seconds if stable_seconds is not None else os.environ.get("STABLE_SECONDS", "3"))
    candidates = sorted(p for p in inbox.iterdir() if p.is_file() and not p.name.startswith(("~", ".")))
    if not candidates:
        return []
    conn = connect(root)
    accepted = []                                    # (zip_path, received, picked, stamp, app_id, reject_reason)
    for p in candidates:
        if not is_stable(p, wait):
            if verbose:
                print(f"  waiting: {p.name} is still being copied")
            continue
        received = datetime.fromtimestamp(p.stat().st_mtime, timezone.utc)
        picked = now()
        stamp = picked.strftime("%Y%m%d-%H%M%S")
        try:
            app_id = accept_zip(root, conn, p, "inbox", "watch_inbox")
            moved = inbox / "processed" / f"{stamp}_{p.name}"
            reason = None
        except Rejected as e:
            app_id, reason = "", str(e)
            moved = inbox / "rejected" / f"{stamp}_{p.name}"
        shutil.move(str(p), str(moved))
        accepted.append((p, received, picked, stamp, app_id, reason))
    rows = {r["app_id"]: r for r in worker.drain(root, verbose=False)}
    run_id = next(iter(rows.values()))["run_id"] if rows else ""
    results = []
    for p, received, picked, stamp, app_id, reason in accepted:
        res = finish(root, outbox, p, received, picked, stamp, app_id, rows.get(app_id), reason, run_id)
        if verbose:
            print(f"  {p.name}: {res['status']}  {res['reason'] or ''}")
        results.append(res)
    return results


def main(argv):
    inbox, outbox = settings(ROOT)
    print(f"Inbox:  {inbox}\nOutbox: {outbox}")
    if "--once" in argv:
        scan(ROOT)
        return
    poll = float(os.environ.get("POLL_SECONDS", "30"))
    print(f"Watching every {poll:.0f}s. Ctrl+C to stop.")
    try:
        while True:
            scan(ROOT)
            time.sleep(poll)
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main(sys.argv[1:])
