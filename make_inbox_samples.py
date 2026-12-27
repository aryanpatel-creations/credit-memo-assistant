"""
make_inbox_samples.py - creates test "emails" for the automation layer.

Writes zip files to inbox_samples/. Copy them into your INBOX folder (or email
them to yourself so Power Automate saves them there) and watch what happens.

  APP-101.zip            clean file                       -> READY_FOR_HUMAN_REVIEW
  APP-102.zip            3 inward cheque returns          -> READY, flag CHEQUE_BOUNCES_ABOVE_MAX
  APP-103.zip            KYC declaration missing          -> RETURNED_TO_RM
  APP-101_resent.zip     same application sent twice      -> REJECTED_AT_INTAKE (duplicate)
  APP-104_unsafe.zip     contains ../ path (zip slip)     -> REJECTED_AT_INTAKE (unsafe path)
  notes.txt              not a zip                        -> REJECTED_AT_INTAKE

All SYNTHETIC. Run make_synthetic_applications.py first is NOT required.
"""
import json
import random
import shutil
import tempfile
import zipfile
from pathlib import Path

from make_synthetic_applications import write_case

ROOT = Path(__file__).parent
OUT = ROOT / "inbox_samples"

NEW = [
    dict(id="APP-101", name="Satpura Auto Parts Pvt Ltd", const="Private Limited", sector="Auto components",
         R=1100, A=110, inc=2014, faults=[], note="Clean file sent by email."),
    dict(id="APP-102", name="Kaveri Garments LLP", const="LLP", sector="Garments",
         R=950, A=90, inc=2013, faults=["CHEQUE_BOUNCES_ABOVE_MAX"], inward_bounces=3,
         note="3 inward cheque returns."),
    dict(id="APP-103", name="Ajanta Printing Works", const="Partnership", sector="Printing",
         R=600, A=50, inc=2015, faults=["MISSING_DOCUMENT"], drop_doc="kyc_declaration.txt",
         note="KYC declaration missing."),
]

EXPECTED = {
    "APP-101.zip": {"status": "READY_FOR_HUMAN_REVIEW", "flags": []},
    "APP-102.zip": {"status": "READY_FOR_HUMAN_REVIEW", "flags": ["CHEQUE_BOUNCES_ABOVE_MAX"]},
    "APP-103.zip": {"status": "RETURNED_TO_RM", "flags": ["MISSING_DOCUMENT"]},
    "APP-101_resent.zip": {"status": "REJECTED_AT_INTAKE", "reason_contains": "duplicate"},
    "APP-104_unsafe.zip": {"status": "REJECTED_AT_INTAKE", "reason_contains": "unsafe path"},
    "notes.txt": {"status": "REJECTED_AT_INTAKE", "reason_contains": "only .zip"},
}


def zip_folder(folder, zpath, inner=None):
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(Path(folder).iterdir()):
            z.write(f, f"{inner}/{f.name}" if inner else f.name)


def main(seed=7):
    rng = random.Random(seed)
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    tmp = Path(tempfile.mkdtemp())
    for c in NEW:
        write_case(c, tmp / c["id"], rng)
    zip_folder(tmp / "APP-101", OUT / "APP-101.zip")
    zip_folder(tmp / "APP-102", OUT / "APP-102.zip", inner="APP-102")   # files inside one folder: allowed
    zip_folder(tmp / "APP-103", OUT / "APP-103.zip")
    shutil.copy(OUT / "APP-101.zip", OUT / "APP-101_resent.zip")
    with zipfile.ZipFile(OUT / "APP-104_unsafe.zip", "w") as z:
        z.writestr("application.json", json.dumps({"app_id": "APP-104", "synthetic": True}))
        z.writestr("../outside.txt", "this file tries to escape the folder")
    (OUT / "notes.txt").write_text("Not a loan file.\n")
    (OUT / "expected_outcomes.json").write_text(json.dumps(EXPECTED, indent=2))
    shutil.rmtree(tmp)
    print(f"Wrote {len(EXPECTED)} test files to {OUT}")


if __name__ == "__main__":
    main()
