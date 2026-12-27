"""
make_synthetic_applications.py
------------------------------
Creates 12 SYNTHETIC MSME loan application files plus an answer key.

Nothing here is real: company names, people, numbers and IDs are invented.
Every file is stamped SYNTHETIC. Some cases carry PLANTED faults so that we
can measure whether the agents catch them (see data/answer_key.json).

Run:  python make_synthetic_applications.py
"""
import csv
import json
import random
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).parent
DATA = ROOT / "data" / "applications"
FY_LATEST, FY_PREV = "FY2025-26", "FY2024-25"
FY_END_YEAR = 2026
RATE = 0.10          # illustrative interest rate on the proposed loan
EXISTING_RATE = 0.105  # illustrative rate on existing term loans
GROWTH = 0.10        # projected revenue growth per year (synthetic)
TAX_RATE = 0.25
TENOR_M = 60

# ---------------------------------------------------------------------------
# Case design. Each case = base company + the faults we plant on purpose.
# R = revenue (INR lakh) in the latest year, A = proposed loan (INR lakh).
# ---------------------------------------------------------------------------
CASES = [
    dict(id="APP-001", name="Aravali Precision Components Pvt Ltd", const="Private Limited", sector="Auto components",
         R=1000, A=100, inc=2015, faults=[], outward_returns=2,
         note="Clean file. Has 2 OUTWARD cheque returns (buyers' cheques bounced) that must NOT be counted as the borrower's bounces."),
    dict(id="APP-002", name="Narmada Agro Foods LLP", const="LLP", sector="Food processing",
         R=2400, A=250, inc=2012, faults=[], inward_bounces=2,
         note="Clean file. Exactly 2 inward bounces = on the limit, so it must PASS (rule is <= 2)."),
    dict(id="APP-003", name="Sahyadri Packaging Industries Pvt Ltd", const="Private Limited", sector="Packaging",
         R=1200, A=240, inc=2014, faults=["DSCR_BELOW_MIN"],
         note="Loan too large for cash accruals: DSCR below 1.25."),
    dict(id="APP-004", name="Coromandel Textile Traders", const="Partnership", sector="Textile trading",
         R=1500, A=150, inc=2013, faults=["GST_REVENUE_MISMATCH"], gst_factor=0.75,
         note="GST turnover is 25% below the revenue in the financials."),
    dict(id="APP-005", name="Vindhya Steel Fabricators Pvt Ltd", const="Private Limited", sector="Fabrication",
         R=900, A=80, inc=2011, faults=["CHEQUE_BOUNCES_ABOVE_MAX"], inward_bounces=4,
         note="4 inward cheque returns for insufficient funds."),
    dict(id="APP-006", name="Konkan Marine Exports Pvt Ltd", const="Private Limited", sector="Seafood export",
         R=1500, A=60, inc=2010, faults=["CURRENT_RATIO_BELOW_BENCHMARK", "LEVERAGE_ABOVE_MAX"], bs="leveraged",
         note="Thin net worth and heavy borrowing: high TOL/TNW and low current ratio."),
    dict(id="APP-007", name="Shivalik Pharma Distributors", const="Proprietorship", sector="Pharma distribution",
         R=700, A=60, inc=2016, faults=["MISSING_DOCUMENT"], drop_doc="kyc_declaration.txt",
         note="KYC declaration missing: the file must go back to the RM, no memo drafted."),
    dict(id="APP-008", name="Malwa Plastics Pvt Ltd", const="Private Limited", sector="Plastic moulding",
         R=1100, A=110, inc=2013, faults=["DQ_EBITDA_ARITHMETIC"], ebitda_error=10.0,
         note="EBITDA printed in the P&L is 10 lakh higher than revenue minus operating expenses."),
    dict(id="APP-009", name="Thar Solar Installations Pvt Ltd", const="Private Limited", sector="Solar EPC",
         R=1300, A=120, inc=2017, faults=["COLLATERAL_COVER_BELOW_MIN"], coll_factor=0.9,
         note="Declared collateral is worth only 0.9x the loan."),
    dict(id="APP-010", name="Nilgiri Cloud Kitchens Pvt Ltd", const="Private Limited", sector="Food services",
         R=800, A=24, inc=2024, faults=["VINTAGE_BELOW_MIN", "INTEREST_COVER_BELOW_MIN"], pl="high_interest",
         note="Young business (2 years) with heavy interest cost."),
    dict(id="APP-011", name="Ganga Logistics Pvt Ltd", const="Private Limited", sector="Road logistics",
         R=6000, A=600, inc=2008, faults=["EXPOSURE_ABOVE_LIMIT"],
         note="Healthy borrower, but the ask is above the product limit of 500 lakh."),
    dict(id="APP-013", name="Saurashtra Ceramics Pvt Ltd", const="Private Limited", sector="Ceramic tiles",
         R=1000, A=180, inc=2009, faults=["DSCR_BELOW_MIN"], growth=-0.05,
         note="Shrinking business: projections show revenue falling 5% a year, so repayment capacity weakens."),
    dict(id="APP-012", name="Deccan Electricals", const="Partnership", sector="Electrical contracting",
         R=900, A=200, inc=2012, faults=["DSCR_BELOW_MIN", "GST_REVENUE_MISMATCH"], gst_factor=1.25,
         note="Two faults: DSCR too low and GST turnover 25% ABOVE reported revenue (possible under-reporting)."),
]


def r2(x):
    return round(x + 1e-9, 2)


def build_financials(c):
    R = c["R"]
    p = dict(rev=1.0, opex=0.86, dep=0.02, intr=0.025)
    if c.get("pl") == "high_interest":
        p["intr"] = 0.08
    y2 = {}
    y2["revenue"] = r2(R)
    y2["opex"] = r2(R * p["opex"])
    y2["ebitda"] = r2(y2["revenue"] - y2["opex"])
    y2["depreciation"] = r2(R * p["dep"])
    y2["interest"] = r2(R * p["intr"])
    y2["pbt"] = r2(y2["ebitda"] - y2["depreciation"] - y2["interest"])
    y2["tax"] = r2(max(y2["pbt"], 0) * 0.25)
    y2["pat"] = r2(y2["pbt"] - y2["tax"])

    bs = dict(tnw=0.35, term_debt=0.15, wc_bank=0.12, ocl=0.13,
              fixed=0.30, inventory=0.18, receivables=0.17, cash=0.05, oca=0.05)
    if c.get("bs") == "leveraged":
        bs.update(tnw=0.12, term_debt=0.25, wc_bank=0.20, ocl=0.18)
    if c.get("pl") == "high_interest":
        bs.update(tnw=0.45, term_debt=0.05)
    for k, v in bs.items():
        y2[k] = r2(R * v)
    y2["total_liabilities"] = r2(y2["tnw"] + y2["term_debt"] + y2["wc_bank"] + y2["ocl"])
    y2["total_assets"] = r2(y2["fixed"] + y2["inventory"] + y2["receivables"] + y2["cash"] + y2["oca"])

    # previous year: P&L 12% smaller, balance sheet 8% smaller (kept internally consistent)
    y1 = {}
    for k in ["revenue", "opex", "depreciation", "interest"]:
        y1[k] = r2(y2[k] / 1.12)
    y1["ebitda"] = r2(y1["revenue"] - y1["opex"])
    y1["pbt"] = r2(y1["ebitda"] - y1["depreciation"] - y1["interest"])
    y1["tax"] = r2(max(y1["pbt"], 0) * 0.25)
    y1["pat"] = r2(y1["pbt"] - y1["tax"])
    for k in ["tnw", "term_debt", "wc_bank", "ocl", "fixed", "inventory", "receivables", "cash", "oca"]:
        y1[k] = r2(y2[k] * 0.92)
    y1["total_liabilities"] = r2(y1["tnw"] + y1["term_debt"] + y1["wc_bank"] + y1["ocl"])
    y1["total_assets"] = r2(y1["fixed"] + y1["inventory"] + y1["receivables"] + y1["cash"] + y1["oca"])
    # balance-sheet rounding: force the two totals to tally exactly
    y1["total_assets"] = y1["total_liabilities"] = max(y1["total_assets"], y1["total_liabilities"])
    y1["oca"] = r2(y1["total_assets"] - y1["fixed"] - y1["inventory"] - y1["receivables"] - y1["cash"])
    y1["ocl"] = r2(y1["total_liabilities"] - y1["tnw"] - y1["term_debt"] - y1["wc_bank"])

    printed_y2 = dict(y2)
    if c.get("ebitda_error"):
        printed_y2["ebitda"] = r2(y2["ebitda"] + c["ebitda_error"])   # the planted error
    return y1, y2, printed_y2


def make_projections(y2, growth=GROWTH):
    """CMA-style projections for the loan tenor: revenue grows, margin and depreciation held."""
    margin = (y2["revenue"] - y2["opex"]) / y2["revenue"]
    out = []
    for t in range(1, TENOR_M // 12 + 1):
        rev = r2(y2["revenue"] * (1 + growth) ** t)
        out.append({"year": f"FY{2025 + t}-{str(2026 + t)[2:]}", "revenue": rev, "ebitda": r2(rev * margin),
                    "depreciation": y2["depreciation"], "tax_rate_pct": TAX_RATE * 100})
    return out


def truth_projected_dscr(app, y2):
    """Independent re-implementation of the projected DSCR schedule for the answer key."""
    A = app["loan_request"]["amount_lakh"]
    n = app["loan_request"]["tenor_months"] // 12
    r = app["loan_request"]["indicative_rate_pct"] / 100
    ex = app["existing_term_loans"][0]
    o0, pe, re_ = ex["outstanding_lakh"], ex["annual_principal_lakh"], ex["interest_rate_pct"] / 100
    other = max(y2["interest"] - o0 * re_, 0.0)
    vals = []
    for t, p in enumerate(app["projections"], start=1):
        ob_e = max(o0 - pe * (t - 1), 0.0)
        prin_e, int_e = min(pe, ob_e), ob_e * re_
        ob_p = A - (A / n) * (t - 1)
        prin_p, int_p = A / n, ob_p * r
        pbt = p["ebitda"] - p["depreciation"] - int_e - int_p - other
        pat = pbt - max(pbt, 0.0) * p["tax_rate_pct"] / 100
        vals.append((pat + p["depreciation"] + int_e + int_p) / (int_e + int_p + prin_e + prin_p))
    return sum(vals) / len(vals), min(vals)


def truth_metrics(c, y1, y2, app, bank_rows, gst_rows):
    """Independent re-implementation of the metric formulas, used for the answer key."""
    A = c["A"]
    existing_principal = sum(l["annual_principal_lakh"] for l in app["existing_term_loans"])
    ebitda_true = y2["revenue"] - y2["opex"]
    cl = y2["wc_bank"] + y2["ocl"]
    ca = y2["inventory"] + y2["receivables"] + y2["cash"] + y2["oca"]
    num = y2["pat"] + y2["depreciation"] + y2["interest"]
    den = y2["interest"] + existing_principal + A / (TENOR_M / 12) + A * RATE
    inward = sum(1 for r in bank_rows if r["narration"].startswith("IW CHQ RTN"))
    credits = sum(float(r["credit"] or 0) for r in bank_rows if not r["narration"].startswith(("IW CHQ RTN", "OW CHQ RTN")))
    gst = sum(float(g["taxable_turnover_inr"]) for g in gst_rows) / 1e5
    return {
        "revenue_growth": r2((y2["revenue"] / y1["revenue"] - 1) * 100) / 100,
        "ebitda_margin": ebitda_true / y2["revenue"],
        "pat_margin": y2["pat"] / y2["revenue"],
        "current_ratio": ca / cl,
        "tol_tnw": (y2["term_debt"] + y2["wc_bank"] + y2["ocl"]) / y2["tnw"],
        "debt_equity": (y2["term_debt"] + y2["wc_bank"]) / y2["tnw"],
        "interest_coverage": ebitda_true / y2["interest"],
        "dscr": num / den,
        "collateral_coverage": app["collateral"]["declared_market_value_lakh"] / A,
        "inward_bounces_12m": inward,
        "gst_turnover_lakh": gst,
        "gst_revenue_variance": abs(gst - y2["revenue"]) / y2["revenue"],
        "bank_credits_lakh": credits / 1e5,
        "vintage_years": FY_END_YEAR - c["inc"],
        "proposed_amount_lakh": A,
        "dscr_proj_avg": truth_projected_dscr(app, y2)[0],
        "dscr_proj_min": truth_projected_dscr(app, y2)[1],
    }


def make_bank_statement(c, rng):
    """12 months of a synthetic operating account, amounts in INR (rupees)."""
    R = c["R"]
    monthly_credit = R * 0.95 * 1e5 / 12
    rows, bal = [], R * 0.10 * 1e5
    months = [(2025, m) for m in range(4, 13)] + [(2026, m) for m in range(1, 4)]
    bounce_months = set(rng.sample(range(12), c.get("inward_bounces", 0)))
    outward_months = set(rng.sample(range(12), c.get("outward_returns", 0)))
    for i, (y, m) in enumerate(months):
        parts = [rng.uniform(0.6, 1.4) for _ in range(8)]
        s = sum(parts)
        credits = [round(monthly_credit * p / s, 2) for p in parts]
        credits[-1] = round(monthly_credit - sum(credits[:-1]), 2)
        debit_total = monthly_credit * rng.uniform(0.97, 1.01)
        dparts = [rng.uniform(0.5, 1.5) for _ in range(9)]
        ds = sum(dparts)
        debits = [round(debit_total * p / ds, 2) for p in dparts]
        events = [("NEFT CR SALES RECEIPT CUST%03d" % rng.randint(1, 60), 0.0, a) for a in credits]
        labels = ["RTGS DR SUPPLIER PAYMENT", "NEFT DR SUPPLIER PAYMENT", "SALARY PAYOUT", "GST PAYMENT",
                  "TERM LOAN EMI", "ELECTRICITY BILL", "NEFT DR SUPPLIER PAYMENT", "RENT", "FREIGHT CHARGES"]
        events += [(labels[j], d, 0.0) for j, d in enumerate(debits)]
        rng.shuffle(events)
        if i in bounce_months:
            events.insert(rng.randint(0, len(events)), ("IW CHQ RTN - FUNDS INSUFFICIENT - CHQ %06d" % rng.randint(1000, 9999), 590.0, 0.0))
        if i in outward_months:
            events.insert(rng.randint(0, len(events)), ("OW CHQ RTN - DRAWER FUNDS INSUFFICIENT - DEP CHQ %06d" % rng.randint(1000, 9999), 0.0, 0.0))
        for d_idx, (narr, dr, cr) in enumerate(events):
            day = min(28, 1 + d_idx * 27 // max(1, len(events) - 1))
            bal = round(bal + cr - dr, 2)
            rows.append({"date": f"{y}-{m:02d}-{day:02d}", "narration": narr,
                         "debit": f"{dr:.2f}" if dr else "", "credit": f"{cr:.2f}" if cr else "",
                         "balance": f"{bal:.2f}"})
    return rows


def make_gst(c, rng, revenue_lakh):
    target = revenue_lakh * c.get("gst_factor", 1.02) * 1e5
    parts = [rng.uniform(0.85, 1.15) for _ in range(12)]
    s = sum(parts)
    vals = [round(target * p / s, 2) for p in parts]
    vals[-1] = round(target - sum(vals[:-1]), 2)
    months = [f"2025-{m:02d}" for m in range(4, 13)] + [f"2026-{m:02d}" for m in range(1, 4)]
    return [{"return_period": mth, "form": "GSTR-3B", "gstin": f"SYNTH-GSTIN-{c['id'][-3:]}",
             "taxable_turnover_inr": f"{v:.2f}"} for mth, v in zip(months, vals)]


LABELS = [
    ("Statement of Profit and Loss (INR lakh)", None),
    ("Revenue from operations", "revenue"),
    ("Operating expenses (excluding depreciation)", "opex"),
    ("EBITDA", "ebitda"),
    ("Depreciation and amortisation", "depreciation"),
    ("Finance costs", "interest"),
    ("Profit before tax", "pbt"),
    ("Tax expense", "tax"),
    ("Profit after tax", "pat"),
    ("Balance Sheet (INR lakh)", None),
    ("Tangible net worth", "tnw"),
    ("Long-term borrowings", "term_debt"),
    ("Short-term bank borrowings (working capital)", "wc_bank"),
    ("Other current liabilities", "ocl"),
    ("Total liabilities and net worth", "total_liabilities"),
    ("Net fixed assets", "fixed"),
    ("Inventories", "inventory"),
    ("Trade receivables", "receivables"),
    ("Cash and bank balances", "cash"),
    ("Other current assets", "oca"),
    ("Total assets", "total_assets"),
]


def write_financials_pdf(path, c, y1, printed_y2):
    ss = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm)
    story = [Paragraph("<b>SYNTHETIC DATA - NOT A REAL COMPANY - FOR TRAINING ONLY</b>", ss["Normal"]),
             Spacer(1, 4),
             Paragraph(f"<b>{c['name']} (SYNTHETIC)</b> - Audited financial statements (summary)", ss["Heading3"]),
             Spacer(1, 4)]
    data = [["Particulars", FY_PREV, FY_LATEST]]
    for label, key in LABELS:
        if key is None:
            data.append([label, "", ""])
        else:
            data.append([label, f"{y1[key]:,.2f}", f"{printed_y2[key]:,.2f}"])
    t = Table(data, colWidths=[100 * mm, 35 * mm, 35 * mm])
    style = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold"), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
             ("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("FONTSIZE", (0, 0), (-1, -1), 9)]
    for i, (label, key) in enumerate(LABELS, start=1):
        if key is None:
            style += [("FONT", (0, i), (-1, i), "Helvetica-Bold"), ("BACKGROUND", (0, i), (-1, i), colors.whitesmoke)]
    t.setStyle(TableStyle(style))
    story += [t, Spacer(1, 6), Paragraph("Figures in INR lakh. Generated for a student project. "
                                         "Not audited. Not a real entity.", ss["Italic"])]
    doc.build(story)


def write_case(c, folder, rng):
    """Write one synthetic loan file into `folder` and return its answer-key entry."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*"):
        old.unlink()
    y1, y2, printed_y2 = build_financials(c)
    existing_principal = r2(y2["term_debt"] / 5)
    app = {
        "synthetic": True,
        "app_id": c["id"],
        "borrower_name": c["name"] + " (SYNTHETIC)",
        "constitution": c["const"],
        "sector": c["sector"],
        "incorporation_year": c["inc"],
        "latest_financial_year": FY_LATEST,
        "loan_request": {"facility_type": "Term loan", "amount_lakh": c["A"], "tenor_months": TENOR_M,
                         "indicative_rate_pct": RATE * 100, "purpose": "Purchase of plant and machinery"},
        "collateral": {"type": "Equitable mortgage of factory land and building (declared)",
                       "declared_market_value_lakh": r2(c["A"] * c.get("coll_factor", 1.5))},
        "existing_term_loans": [{"lender": "Bank X (fictional)", "outstanding_lakh": y2["term_debt"],
                                 "annual_principal_lakh": existing_principal,
                                 "interest_rate_pct": EXISTING_RATE * 100}],
        "projections": make_projections(y2, c.get("growth", GROWTH)),
        "pan": f"SYNCZ{int(c['id'][-3:]):04d}Q",
        "gstin": f"27SYNCZ{int(c['id'][-3:]):04d}Q1Z5",
        "consent": {"consent_ref": f"CNS-{c['id']}", "purpose": "Credit assessment of this loan application",
                    "scope": ["financial statements", "bank statement", "GST returns", "KYC declaration"],
                    "given_at": "2026-04-15T10:00:00+05:30", "expires_at": "2027-04-14T23:59:59+05:30"},
        "promoters": [{"name": "Promoter One (fictional)", "pan": f"SYNPZ{int(c['id'][-3:]):04d}Q",
                       "experience_years": max(2, FY_END_YEAR - c["inc"] + 5)}],
        "relationship_manager": "RM (fictional)",
    }
    (folder / "application.json").write_text(json.dumps(app, indent=2))
    write_financials_pdf(folder / "financials.pdf", c, y1, printed_y2)
    bank_rows = make_bank_statement(c, rng)
    with open(folder / "bank_statement.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "narration", "debit", "credit", "balance"])
        w.writeheader()
        w.writerows(bank_rows)
    gst_rows = make_gst(c, rng, y2["revenue"])
    with open(folder / "gst_summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(gst_rows[0].keys()))
        w.writeheader()
        w.writerows(gst_rows)
    if c.get("drop_doc") != "kyc_declaration.txt":
        (folder / "kyc_declaration.txt").write_text(
            "SYNTHETIC. KYC for the borrower and promoters marked complete by branch officer (fictional).\n")
    m = truth_metrics(c, y1, y2, app, bank_rows, gst_rows)
    expected = list(c["faults"])
    if "MISSING_DOCUMENT" not in expected:      # projected-DSCR rules follow from the planted numbers
        if m["dscr_proj_avg"] < 1.25:
            expected.append("DSCR_PROJ_AVG_BELOW_MIN")
        if m["dscr_proj_min"] < 1.10:
            expected.append("DSCR_PROJ_MIN_BELOW_FLOOR")
    return {
        "borrower_name": app["borrower_name"],
        "planted_faults": c["faults"],
        "expected_flags": expected,
        "expected_status": "RETURNED_TO_RM" if "MISSING_DOCUMENT" in c["faults"] else "READY_FOR_HUMAN_REVIEW",
        "note": c["note"],
        # what the PDF SAYS (including any planted printing error) - used to score extraction
        "truth_extracted_latest_fy": {k: printed_y2[k] for k in [lk for _, lk in LABELS if lk]},
        "truth_metrics": {k: round(v, 4) for k, v in m.items()},
    }


def main(seed=2026):
    rng = random.Random(seed)
    DATA.mkdir(parents=True, exist_ok=True)
    key = {"generated_with_seed": seed, "synthetic": True, "cases": {}}
    for c in CASES:
        key["cases"][c["id"]] = write_case(c, DATA / c["id"], rng)
    (ROOT / "data" / "answer_key.json").write_text(json.dumps(key, indent=2))
    print(f"Created {len(CASES)} synthetic applications in {DATA}")


if __name__ == "__main__":
    main()
