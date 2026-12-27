"""Spreading agent: turns extracted figures into ratios, and re-adds the
statements to catch arithmetic errors. Pure Python - an LLM never computes a ratio.

Ratio definitions used in this project (simplified for teaching; confirm
with the bank's credit policy before any real use):
  current_ratio       = current assets / current liabilities
                        (current liabilities = short-term bank borrowings + other current liabilities)
  tol_tnw             = (long-term borrowings + short-term bank borrowings + other current liabilities)
                        / tangible net worth
  debt_equity         = (long-term borrowings + short-term bank borrowings) / tangible net worth
  interest_coverage   = EBITDA / finance costs
  dscr (simplified)   = (PAT + depreciation + finance costs)
                        / (finance costs + existing annual principal
                           + proposed annual principal + proposed annual interest)
                        using the latest year as a proxy for the next year.
                        Banks normally compute DSCR on multi-year PROJECTIONS.
  collateral_coverage = declared collateral market value / proposed loan
"""


def data_quality(latest, tol, suffix="", year_label="latest year"):
    """Re-add the statements. Returns a list of data-quality flags."""
    flags = []
    ebitda_calc = latest["revenue"] - latest["opex"]
    checks = [
        ("DQ_EBITDA_ARITHMETIC", "EBITDA", latest["ebitda"], ebitda_calc,
         "Printed EBITDA does not equal revenue minus operating expenses"),
        ("DQ_PBT_ARITHMETIC", "Profit before tax", latest["pbt"],
         ebitda_calc - latest["depreciation"] - latest["interest"],
         "Printed PBT does not equal EBITDA minus depreciation minus finance costs"),
        ("DQ_PAT_ARITHMETIC", "Profit after tax", latest["pat"], latest["pbt"] - latest["tax"],
         "Printed PAT does not equal PBT minus tax"),
        ("DQ_BALANCE_SHEET_TALLY", "Total assets", latest["total_assets"], latest["total_liabilities"],
         "Total assets do not equal total liabilities and net worth"),
        # the lines we captured must add up to the printed totals; if not, some lines were not captured
        ("DQ_LIABILITY_LINES_INCOMPLETE", "Total liabilities", latest["total_liabilities"],
         latest["tnw"] + latest["term_debt"] + latest["wc_bank"] + latest["ocl"],
         "Captured liability lines do not add up to the printed total (a line may be missing from the spread)"),
        ("DQ_ASSET_LINES_INCOMPLETE", "Total assets", latest["total_assets"],
         latest["fixed"] + latest["inventory"] + latest["receivables"] + latest["cash"] + latest["oca"],
         "Captured asset lines do not add up to the printed total (a line may be missing from the spread)"),
    ]
    for code, item, printed, expected, msg in checks:
        if abs(printed - expected) > tol:
            flags.append({"code": code + suffix, "severity": "HIGH", "metric": item,
                          "observed": round(printed, 2), "threshold": round(expected, 2), "operator": "==",
                          "message": msg + f" in the {year_label} (printed {printed:,.2f} vs re-added {expected:,.2f}).",
                          "source": "financials.pdf", "type": "data_quality"})
    return flags, ebitda_calc


def projected_schedule(application, latest):
    """Year-by-year DSCR over the loan tenor, the way banks assess term loans (CMA projections).

    DSCR_t = (PAT_t + depreciation_t + interest on term loans_t)
             / (interest on term loans_t + principal repayments_t)
    Term-loan interest is charged on the opening balance (reducing balance). Working-capital
    interest (latest finance costs minus existing term-loan interest) is held flat.
    """
    proj = application.get("projections") or []
    if not proj:
        return []
    lr = application["loan_request"]
    A, n, r = float(lr["amount_lakh"]), lr["tenor_months"] // 12, lr["indicative_rate_pct"] / 100
    ex = (application.get("existing_term_loans") or [{}])[0]
    o0 = float(ex.get("outstanding_lakh", 0.0))
    pe = float(ex.get("annual_principal_lakh", 0.0))
    re_ = float(ex.get("interest_rate_pct", 0.0)) / 100
    other = max(latest["interest"] - o0 * re_, 0.0)
    out = []
    for t, p in enumerate(proj, start=1):
        ob_e = max(o0 - pe * (t - 1), 0.0)
        prin_e, int_e = min(pe, ob_e), ob_e * re_
        ob_p = max(A - (A / n) * (t - 1), 0.0)
        prin_p, int_p = min(A / n, ob_p), ob_p * r
        pbt = p["ebitda"] - p["depreciation"] - int_e - int_p - other
        pat = pbt - max(pbt, 0.0) * p["tax_rate_pct"] / 100
        service = int_e + int_p + prin_e + prin_p
        out.append({"year": p["year"], "revenue": p["revenue"], "ebitda": p["ebitda"], "pat": pat,
                    "debt_service": service,
                    "dscr": (pat + p["depreciation"] + int_e + int_p) / service if service else float("inf")})
    return out


def compute_ratios(extracted, application, tol=0.5):
    y1, y2 = extracted["prev"], extracted["latest"]
    # figures shown in crore with 2 decimals are rounded to 1 lakh: widen the tolerance accordingly
    tol = max(tol, 3 * extracted.get("rounding_step_lakh", 0.0))
    dq_flags, ebitda = data_quality(y2, tol)
    dq_flags += data_quality(y1, tol, "_PY", "previous year")[0]     # prior year re-added too
    loan = application["loan_request"]
    A = float(loan["amount_lakh"])
    proposed_principal = A / (loan["tenor_months"] / 12)
    proposed_interest = A * loan["indicative_rate_pct"] / 100
    existing_principal = sum(l["annual_principal_lakh"] for l in application["existing_term_loans"])
    ca = y2["inventory"] + y2["receivables"] + y2["cash"] + y2["oca"]
    cl = y2["wc_bank"] + y2["ocl"]
    ratios = {
        "revenue_growth": y2["revenue"] / y1["revenue"] - 1,
        "ebitda": ebitda,
        "ebitda_margin": ebitda / y2["revenue"],
        "pat_margin": y2["pat"] / y2["revenue"],
        "current_assets": ca,
        "current_liabilities": cl,
        "current_ratio": ca / cl,
        "tol_tnw": (y2["term_debt"] + y2["wc_bank"] + y2["ocl"]) / y2["tnw"],
        "debt_equity": (y2["term_debt"] + y2["wc_bank"]) / y2["tnw"],
        "interest_coverage": ebitda / y2["interest"],
        "cash_accruals_before_interest": y2["pat"] + y2["depreciation"] + y2["interest"],
        "debt_service": y2["interest"] + existing_principal + proposed_principal + proposed_interest,
        "existing_annual_principal": existing_principal,
        "proposed_annual_principal": proposed_principal,
        "proposed_annual_interest": proposed_interest,
    }
    ratios["dscr"] = ratios["cash_accruals_before_interest"] / ratios["debt_service"]
    sched = projected_schedule(application, y2)
    if sched:
        ratios["dscr_proj_avg"] = sum(r["dscr"] for r in sched) / len(sched)
        ratios["dscr_proj_min"] = min(r["dscr"] for r in sched)
    ratios["projection_schedule"] = sched
    ratios["collateral_coverage"] = application["collateral"]["declared_market_value_lakh"] / A
    ratios["proposed_amount_lakh"] = A
    return {"ratios": ratios, "dq_flags": dq_flags,
            "_summary": {"dscr": round(ratios["dscr"], 3), "dq_flags": [f["code"] for f in dq_flags]}}
