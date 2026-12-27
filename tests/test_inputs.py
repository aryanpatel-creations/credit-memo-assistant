"""
Real-world input tests: units, years, labels, OCR repair, bank formats, projections, robustness set.
Run:  python -m pytest -q tests/
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents import bank_parsers, fin_extract, spreading  # noqa: E402


def test_units_are_detected_and_unclear_units_lower_confidence():
    assert fin_extract.detect_units("Balance Sheet (Rs. in crore)") == ("crore", True)
    assert fin_extract.detect_units("Profit and Loss (INR lakh)") == ("lakh", True)
    assert fin_extract.detect_units("(Amount in Rs.)") == ("rupee", True)
    assert fin_extract.detect_units("Balance Sheet")[1] is False


def test_year_columns_in_any_order_and_format():
    assert fin_extract.detect_years("Particulars FY2024-25 FY2025-26")[1] == [2025, 2026]
    assert fin_extract.detect_years("Particulars 31.03.2026 31.03.2025")[1] == [2026, 2025]
    assert fin_extract.detect_years("As at March 31, 2026 March 31, 2025")[1] == [2026, 2025]


def test_label_matching_levels():
    assert fin_extract.match_label("Finance costs")[2] == "exact"
    assert fin_extract.match_label("Interest & bank charges")[2] == "synonym"
    f, conf, method = fin_extract.match_label("Revenu from operatons")
    assert f == "revenue" and method == "fuzzy" and conf < 0.9, "typos must come out as low confidence"
    assert fin_extract.match_label("Other income")[0] is None


def test_ocr_number_repair_is_limited_to_number_tokens():
    line, changed = fin_extract.repair_ocr_numbers("Net profit after tax 1:07 0.95")
    assert line == "Net profit after tax 1.07 0.95" and changed
    line, changed = fin_extract.repair_ocr_numbers("Sundry debtors 2.55 2.35")
    assert line == "Sundry debtors 2.55 2.35" and not changed


def test_indian_amounts_and_dr_cr_suffix():
    assert bank_parsers.parse_amount("1,21,45,568.00 Cr") == (12145568.0, "CR")
    assert bank_parsers.parse_amount("") == (0.0, None)
    assert fin_extract.to_number("(1,234.50)") == -1234.5


def test_return_classification_across_bank_styles():
    inward = ["IW CHQ RTN - FUNDS INSUFFICIENT - CHQ 004521", "I/W CHQ RTN INSUFF FUNDS 004521",
              "ECS RTN - BOUNCE INSUFFICIENT BAL", "NACH RTN INSUFFICIENT FUNDS"]
    outward = ["OW CHQ RTN - DRAWER FUNDS INSUFFICIENT - DEP CHQ 1", "O/W RTN CHQ DEP 004521 DRAWER INSUFF",
               "CLG RET - DEPOSIT CHQ 1234 RETURNED", "OW CHQ RETURN DEPOSITED CHEQUE"]
    normal = ["NEFT CR SALES RECEIPT CUST032", "RTGS DR SUPPLIER PAYMENT", "TERM LOAN EMI", "SALARY PAYOUT"]
    assert all(bank_parsers.classify(n) == "inward_return" for n in inward)
    assert all(bank_parsers.classify(n) == "outward_return" for n in outward)
    assert all(bank_parsers.classify(n) is None for n in normal)


def test_projected_dscr_uses_reducing_balance():
    app = {"loan_request": {"amount_lakh": 100, "tenor_months": 60, "indicative_rate_pct": 10},
           "existing_term_loans": [{"outstanding_lakh": 0, "annual_principal_lakh": 0, "interest_rate_pct": 0}],
           "projections": [{"year": f"FY{2026 + t}-{27 + t}", "revenue": 500, "ebitda": 60, "depreciation": 10,
                            "tax_rate_pct": 0} for t in range(5)]}
    s = spreading.projected_schedule(app, {"interest": 0})
    assert [round(r["debt_service"], 2) for r in s] == [30.0, 28.0, 26.0, 24.0, 22.0]
    assert round(s[0]["dscr"], 4) == round(60 / 30, 4)          # PAT 40 + dep 10 + int 10 = 60


def test_robustness_set_end_to_end():
    """Messy layouts, units, scans and bank formats must reach the same conclusions as the golden set."""
    import make_messy_applications
    import evaluate_robustness
    import intake_service
    import worker
    from store.db import connect
    if not (ROOT / "data" / "robustness_key.json").exists():
        make_messy_applications.main()
    tmp = Path(tempfile.mkdtemp(prefix="cm_rob_"))
    for d in ["config", "data"]:
        shutil.copytree(ROOT / d, tmp / d)
    conn = connect(tmp)
    for p in sorted((tmp / "data" / "robustness").iterdir()):
        intake_service.register_folder(tmp, conn, p, "test")
    worker.drain(tmp, verbose=False)
    old = evaluate_robustness.ROOT, evaluate_robustness.OUT
    evaluate_robustness.ROOT, evaluate_robustness.OUT = tmp, tmp / "output"
    try:
        t = evaluate_robustness.main()
    finally:
        evaluate_robustness.ROOT, evaluate_robustness.OUT = old
    assert t["route"] == t["n"] and t["flags"] == t["n"] and t["fields_ok"] == t["fields"]


ALL_TESTS = [v for k, v in dict(globals()).items() if k.startswith("test_")]


def test_public_benchmark_runs_and_flags_the_defaulted_borrower():
    import public_benchmark
    import json
    agree = public_benchmark.main()
    data = json.loads((ROOT / "data" / "public_benchmark.json").read_text())
    sepc = next(c for c in data["cases"] if c["company"].startswith("SEPC"))
    assert "debt_servicing" in public_benchmark.our_signals(sepc, 2.0)
    assert sum(agree["debt_servicing"].values()) == len(data["cases"])


ALL_TESTS = [v for k, v in dict(globals()).items() if k.startswith("test_")]
