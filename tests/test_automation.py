"""
Automation tests: the inbox watcher (the trigger) behaves safely.
Run:  python -m pytest -q tests/        (or: python tests/test_automation.py)

Each test builds a fresh sandbox with its own inbox and outbox, so your real
folders are never touched.
"""
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import make_inbox_samples  # noqa: E402
import watch_inbox  # noqa: E402

SAMPLES = ROOT / "inbox_samples"
if not (SAMPLES / "expected_outcomes.json").exists():   # first run on a fresh copy
    make_inbox_samples.main()


def sandbox(files):
    if not (SAMPLES / "expected_outcomes.json").exists():
        make_inbox_samples.main()
    tmp = Path(tempfile.mkdtemp(prefix="cm_auto_"))
    shutil.copytree(ROOT / "config", tmp / "config")
    (tmp / "data" / "applications").mkdir(parents=True)
    os.environ["INBOX_DIR"] = str(tmp / "inbox")
    os.environ["OUTBOX_DIR"] = str(tmp / "outbox")
    inbox, _ = watch_inbox.settings(tmp)
    for f in files:
        shutil.copy(SAMPLES / f, inbox / f)
    return tmp


def run(tmp):
    return {r["file"]: r for r in watch_inbox.scan(tmp, stable_seconds=0.01, verbose=False)}


def test_all_sample_files_reach_the_expected_outcome():
    expected = json.loads((SAMPLES / "expected_outcomes.json").read_text())
    tmp = sandbox(expected.keys())
    res = run(tmp)
    for f, exp in expected.items():
        assert res[f]["status"] == exp["status"], f"{f}: {res[f]['status']} != {exp['status']}"
        if "flags" in exp:
            assert res[f]["flags"] == exp["flags"], f"{f}: flags {res[f]['flags']}"
        if "reason_contains" in exp:
            assert exp["reason_contains"] in res[f]["reason"], f"{f}: reason {res[f]['reason']}"


def test_zip_slip_writes_nothing_outside():
    tmp = sandbox(["APP-104_unsafe.zip"])
    run(tmp)
    assert not list(tmp.rglob("outside.txt")), "a file escaped the extraction folder"
    assert not (tmp / "data" / "applications" / "APP-104").exists()


def test_every_file_leaves_the_inbox_and_gets_a_notification():
    tmp = sandbox(["APP-101.zip", "notes.txt"])
    run(tmp)
    inbox = tmp / "inbox"
    assert not [p for p in inbox.iterdir() if p.is_file()], "files left behind in the inbox"
    notes = list((tmp / "outbox" / "notifications").glob("*.json"))
    assert len(notes) == 2
    assert not list((tmp / "outbox" / "notifications").glob("*.tmp")), "half-written notification left"


def test_ready_memo_is_copied_for_the_reviewer():
    tmp = sandbox(["APP-101.zip"])
    res = run(tmp)["APP-101.zip"]
    assert res["memo_file"] == "APP-101_memo.md"
    assert (tmp / "outbox" / "memos" / "APP-101_memo.md").exists()


def test_kill_switch_still_applies_to_automated_intake():
    tmp = sandbox(["APP-101.zip"])
    p = tmp / "config" / "kill_switch.yaml"
    cfg = yaml.safe_load(p.read_text())
    cfg["agentic_processing"] = "off"
    p.write_text(yaml.safe_dump(cfg))
    res = run(tmp)["APP-101.zip"]
    assert res["status"] == "MANUAL_QUEUE" and res["memo_file"] is None


def test_file_still_copying_is_left_for_next_scan():
    tmp = sandbox([])
    f = tmp / "inbox" / "big.zip"
    f.write_bytes(b"")                       # zero bytes = still arriving
    assert run(tmp) == {}
    assert f.exists(), "an incomplete file must not be moved or processed"


def test_zip_bomb_style_limits():
    tmp = sandbox([])
    z = tmp / "inbox" / "too_many.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for i in range(watch_inbox.MAX_FILES + 1):
            zf.writestr(f"f{i}.txt", "x")
    res = run(tmp)["too_many.zip"]
    assert res["status"] == "REJECTED_AT_INTAKE" and "too many files" in res["reason"]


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
    print(f"{ok}/{len(ALL_TESTS)} automation tests passed")
