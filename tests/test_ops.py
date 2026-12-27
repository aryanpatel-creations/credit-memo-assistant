"""
Operations tests: concurrent workers, backup/restore drill, CI quality gate.
Run:  python -m pytest -q tests/
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import intake_service  # noqa: E402
import worker  # noqa: E402
from ops import backup, load_test  # noqa: E402
from store.db import connect  # noqa: E402


def test_two_workers_process_each_file_exactly_once():
    checks = load_test.main(n=20, workers=2, write_report=False)
    assert all(checks.values()), checks


def test_backup_restore_drill():
    tmp = Path(tempfile.mkdtemp(prefix="cm_ops_"))
    shutil.copytree(ROOT / "config", tmp / "config")
    conn = connect(tmp)
    for a in ("APP-001", "APP-002"):
        intake_service.register_folder(tmp, conn, ROOT / "data" / "applications" / a, "test")
    worker.drain(tmp, verbose=False)
    checks = backup.drill(tmp)
    assert all(checks.values()), checks
    with __import__("zipfile").ZipFile(sorted((tmp / "var" / "backups").glob("*.zip"))[-1]) as z:
        assert not any("secret.key" in n for n in z.namelist()), "the key must never be inside the backup"


def test_ci_gate_blocks_a_regression():
    import ci_gate
    good = {"flag_recall": 1.0, "flag_precision": 1.0, "verifier_catch_rate": 1.0, "verifier_false_alarm_rate": 0.0,
            "routing_accuracy": 1.0, "control_tests_passed": "9/9", "automation_tests_passed": "7/7"}
    assert ci_gate.check(good, {"route": 9, "n": 9, "flags": 9, "fields_ok": 1, "fields": 1}) == []
    bad = dict(good, flag_recall=0.9)
    assert ci_gate.check(bad, {"route": 9, "n": 9, "flags": 9, "fields_ok": 1, "fields": 1})


ALL_TESTS = [v for k, v in dict(globals()).items() if k.startswith("test_")]
