"""Memo agent: assembles the credit memo DRAFT.

Design rule that makes this safe enough to test: CODE writes every number and
table; the LLM writes only three short narrative paragraphs, from a facts pack.
The verifier agent then checks every number in the finished memo against the
facts. The memo never contains a credit decision - that section is left blank
for the credit officer.
"""
import re
from datetime import datetime, timezone

import llm

PCT_METRICS = {"gst_revenue_variance", "revenue_growth", "ebitda_margin", "pat_margin"}
COUNT_METRICS = {"inward_bounces_12m", "vintage_years"}
LAKH_METRICS = {"proposed_amount_lakh"}


def f2(x):
    return f"{x:,.2f}"


def show(metric, v):
    if v is None:
        return "n/a"
    if metric in PCT_METRICS:
        return f"{v * 100:,.2f}%"
    if metric in COUNT_METRICS:
        return f"{int(round(v))}"
    if metric in LAKH_METRICS:
        return f"INR {f2(v)} lakh"
    if isinstance(v, (int, float)) and metric not in {"EBITDA", "Profit before tax", "Profit after tax", "Total assets"}:
        return f"{v:,.2f}x"
    return f2(v)


def allowed_numbers(app, extracted, ratios, banking, policy, policy_result=None, benchmarks=None):
    """Every number the memo may legitimately contain, from the documents,
    the computations, the application and the policy file."""
    vals = []
    vals.append(extracted["prev"]["revenue"] - extracted["prev"]["opex"])
    vals += list(extracted["prev"].values()) + list(extracted["latest"].values())
    for d in (ratios, banking):
        for v in d.values():
            if isinstance(v, (int, float)):
                vals += [v, v * 100, abs(v), abs(v * 100)]   # "a decrease of 5.00%" is written without the sign
    lr = app["loan_request"]
    vals += [lr["amount_lakh"], lr["tenor_months"], lr["indicative_rate_pct"],
             app["collateral"]["declared_market_value_lakh"], app["incorporation_year"]]
    for l in app["existing_term_loans"]:
        vals += [l["outstanding_lakh"], l["annual_principal_lakh"], l.get("interest_rate_pct", 0)]
    for row in ratios.get("projection_schedule", []):
        vals += [row["revenue"], row["ebitda"], row["pat"], row["debt_service"], row["dscr"]]
    for b in (benchmarks or {}).get("items", []):
        vals += [b["value"]]
    for r in policy["rules"]:
        vals += [r["threshold"], r["threshold"] * 100]
        vals += [float(t) for t in re.findall(r"\d+(?:\.\d+)?", r.get("note", ""))]
    for f in (policy_result or {}).get("flags", []):
        if f.get("type") == "data_quality":
            vals += [x for x in (f["observed"], f["threshold"]) if isinstance(x, (int, float))]
    return sorted({round(float(v), 2) for v in vals})


def build_facts(app, extracted, ratios, banking, policy_result):
    lr = app["loan_request"]
    return {
        "borrower_name": app["borrower_name"], "constitution": app["constitution"], "sector": app["sector"],
        "fy": extracted["fy_latest"], "fy_prev": extracted["fy_prev"],
        "facility_type": lr["facility_type"], "purpose": lr["purpose"],
        "amount_txt": f2(lr["amount_lakh"]), "tenor_months_txt": str(lr["tenor_months"]),
        "vintage_years_txt": str(banking["vintage_years"]),
        "revenue_txt": f2(extracted["latest"]["revenue"]),
        "revenue_growth_txt": f2(ratios["revenue_growth"] * 100),
        "ebitda_margin_txt": f2(ratios["ebitda_margin"] * 100),
        "pat_margin_txt": f2(ratios["pat_margin"] * 100),
        "dscr_txt": f2(ratios["dscr"]), "current_ratio_txt": f2(ratios["current_ratio"]),
        "dscr_proj_avg_txt": f2(ratios["dscr_proj_avg"]) if ratios.get("dscr_proj_avg") is not None else "",
        "tol_tnw_txt": f2(ratios["tol_tnw"]), "interest_coverage_txt": f2(ratios["interest_coverage"]),
        "collateral_coverage_txt": f2(ratios["collateral_coverage"]),
        "inward_bounces_txt": str(banking["inward_bounces_12m"]),
        "gst_variance_pct_txt": f2(banking["gst_revenue_variance"] * 100),
        "flag_codes": [f["code"] for f in policy_result["flags"]],
        "decision_authority": policy_result["decision_authority"],
    }


def render(app, extracted, ratios, banking, policy_result, risk_register, run_id, root=None, benchmarks=None):
    facts = build_facts(app, extracted, ratios, banking, policy_result)
    narrative, model_used = llm.draft_narrative(facts)
    y1, y2, lr = extracted["prev"], extracted["latest"], app["loan_request"]
    fy1, fy2 = extracted["fy_prev"], extracted["fy_latest"]
    L = []
    L.append(f"# Credit memo - DRAFT for credit officer review\n")
    L.append("> **SYNTHETIC DATA. Draft prepared by an AI-assisted system. It carries no credit decision. "
             "Only the credit officer and the credit committee decide.**\n")
    L.append(f"| Application | Borrower | Constitution | Sector |\n|---|---|---|---|\n"
             f"| {app['app_id']} | {app['borrower_name']} | {app['constitution']} | {app['sector']} |\n")
    L.append("## Borrower and request\n")
    L.append(narrative["business_summary"] + "\n")
    L.append("| Item | Detail |\n|---|---|")
    L.append(f"| Facility | {lr['facility_type']} |")
    L.append(f"| Amount requested | INR {f2(lr['amount_lakh'])} lakh |")
    L.append(f"| Tenor | {lr['tenor_months']} months |")
    L.append(f"| Indicative rate (illustrative) | {f2(lr['indicative_rate_pct'])}% |")
    import gateway
    L.append(f"| Purpose | {gateway.sanitize_free_text(lr['purpose'])[0]} |")
    L.append(f"| Collateral offered | {gateway.sanitize_free_text(app['collateral']['type'])[0]} |")
    L.append(f"| Declared collateral value | INR {f2(app['collateral']['declared_market_value_lakh'])} lakh |")
    L.append(f"| Incorporated | {app['incorporation_year']} |\n")

    L.append("## Financial summary (INR lakh)\n")
    L.append(f"| Item | {fy1} | {fy2} |\n|---|---:|---:|")
    for label, key in [("Revenue from operations", "revenue"), ("EBITDA (as printed)", "ebitda"),
                       ("Depreciation", "depreciation"), ("Finance costs", "interest"),
                       ("Profit after tax", "pat"), ("Tangible net worth", "tnw"),
                       ("Long-term borrowings", "term_debt"), ("Short-term bank borrowings", "wc_bank"),
                       ("Other current liabilities", "ocl")]:
        L.append(f"| {label} | {f2(y1[key])} | {f2(y2[key])} |")
    L.append(f"| EBITDA (re-added: revenue minus operating expenses) | {f2(y1['revenue'] - y1['opex'])} | {f2(ratios['ebitda'])} |\n")

    L.append("## Source and extraction quality\n")
    src = {"text": "PDF text layer", "ocr": "OCR of a scanned document"}.get(extracted.get("text_source"), "PDF")
    L.append(f"Statements read from: {src}. Units: {extracted.get('units', 'lakh')} "
             f"({'stated in the document' if extracted.get('units_detected', True) else 'NOT stated - assumed lakh'}).\n")
    conf = extracted.get("confidence", {})
    check = [k for k in conf if conf[k] < 0.95 or extracted.get("method", {}).get(k) not in ("exact",)]
    if check:
        L.append("| Field | Label found in document | How it was matched | Confidence |\n|---|---|---|---|")
        for k in sorted(check):
            level = "High" if conf[k] >= 0.95 else ("Medium" if conf[k] >= 0.90 else "LOW - verify")
            L.append(f"| {k} | {extracted.get('labels', {}).get(k, '')} | {extracted.get('method', {}).get(k, '')} | {level} |")
        L.append("")
    else:
        L.append("All figures matched standard labels exactly.\n")
    L.append("## Key ratios (latest year)\n")
    rules = {r["metric"]: r for r in policy_result["flags"] + policy_result["passed"]}
    L.append("| Metric | Value | Policy threshold | Result |\n|---|---:|---:|---|")
    rows = [("Revenue growth", "revenue_growth", ratios["revenue_growth"]),
            ("EBITDA margin", "ebitda_margin", ratios["ebitda_margin"]),
            ("PAT margin", "pat_margin", ratios["pat_margin"]),
            ("Current ratio", "current_ratio", ratios["current_ratio"]),
            ("TOL / TNW", "tol_tnw", ratios["tol_tnw"]),
            ("Debt / equity", "debt_equity", ratios["debt_equity"]),
            ("Interest coverage", "interest_coverage", ratios["interest_coverage"]),
            ("DSCR screening (latest year, incl. proposed loan)", "dscr", ratios["dscr"]),
            ("DSCR projected - average over tenor", "dscr_proj_avg", ratios.get("dscr_proj_avg")),
            ("DSCR projected - weakest year", "dscr_proj_min", ratios.get("dscr_proj_min")),
            ("Collateral coverage", "collateral_coverage", ratios["collateral_coverage"])]
    for label, metric, v in rows:
        r = rules.get(metric)
        thr = f"{r['operator']} {show(metric, r['threshold'])}" if r else "-"
        res = "-" if not r else ("Deviation" if r in policy_result["flags"] else "Within policy")
        L.append(f"| {label} | {show(metric, v)} | {thr} | {res} |")
    L.append("")

    if benchmarks and benchmarks.get("items"):
        L.append("## Industry reference (information only, not policy)\n")
        L.append("| Reference | Value | This borrower |\n|---|---:|---:|")
        for b in benchmarks["items"]:
            mine = ratios.get(b["metric"])
            L.append(f"| {b['name']} | {f2(b['value'])}x | {f2(mine) + 'x' if mine is not None else 'n/a'} |")
        L.append(f"\n{benchmarks.get('source_note', '')} Sources listed in config/benchmarks.yaml.\n")
    sched = ratios.get("projection_schedule") or []
    if sched:
        L.append("## Projected repayment capacity (borrower's projections, INR lakh)\n")
        L.append("| Year | Revenue | EBITDA | PAT | Term debt service | DSCR |\n|---|---:|---:|---:|---:|---:|")
        for r in sched:
            L.append(f"| {r['year']} | {f2(r['revenue'])} | {f2(r['ebitda'])} | {f2(r['pat'])} | "
                     f"{f2(r['debt_service'])} | {f2(r['dscr'])}x |")
        L.append("\nThese projections come from the borrower. The officer should test the growth and margin "
                 "assumptions before relying on them.\n")
    else:
        L.append("## Projected repayment capacity\n\nNo projections in the file: projected DSCR not computed.\n")
    L.append("## Banking and GST behaviour (last twelve months)\n")
    L.append("| Metric | Value |\n|---|---:|")
    L.append(f"| Business credits into the account | INR {f2(banking['bank_credits_lakh'])} lakh |")
    L.append(f"| Average month-end balance | INR {f2(banking['avg_month_end_balance_lakh'])} lakh |")
    L.append(f"| Lowest month-end balance | INR {f2(banking['min_month_end_balance_lakh'])} lakh |")
    L.append(f"| Inward cheque returns (borrower's cheques) | {banking['inward_bounces_12m']} |")
    L.append(f"| Outward cheque returns (buyers' cheques, not counted) | {banking['outward_returns_12m']} |")
    L.append(f"| GST taxable turnover | INR {f2(banking['gst_turnover_lakh'])} lakh |")
    L.append(f"| GST turnover minus reported revenue | INR {f2(banking['gst_minus_revenue_lakh'])} lakh |")
    L.append(f"| Gap between GST turnover and reported revenue | {f2(banking['gst_revenue_variance'] * 100)}% |")
    L.append(f"| Bank credits as share of reported revenue | {f2(banking['bank_credits_to_revenue'] * 100)}% |\n")

    L.append("## Financial commentary\n")
    L.append(narrative["financial_commentary"] + "\n")

    L.append("## Policy and data-quality check\n")
    if policy_result["flags"]:
        L.append("| Code | Severity | Observed | Required | Note |\n|---|---|---:|---:|---|")
        for f in policy_result["flags"]:
            if f.get("type") == "data_quality":
                obs = f["observed"] if isinstance(f["observed"], str) else f2(f["observed"])
                req = f["threshold"] if isinstance(f["threshold"], str) else f2(f["threshold"])
            else:
                obs = show(f["metric"], f["observed"])
                req = f"{f['operator']} {show(f['metric'], f['threshold'])}"
            L.append(f"| {f['code']} | {f['severity']} | {obs} | {req} | {f['message']} |")
    else:
        L.append("No deviation found by the automated checks. The credit officer should still review the whole file.")
    L.append("")
    L.append("## Risk commentary\n")
    L.append(narrative["risk_commentary"] + "\n")
    if risk_register:
        L.append("| Code | Risk area | Question for the borrower | Mitigant to consider |\n|---|---|---|---|")
        for r in risk_register:
            L.append(f"| {r['code']} | {r['risk_area']} | {r['question_for_borrower']} | {r['mitigant_to_consider']} |")
        L.append("")
    L.append("## Recommendation\n")
    L.append("**To be completed by the credit officer.** The system does not make or suggest a credit decision.\n")
    L.append(f"Decision authority under the illustrative policy: **{policy_result['decision_authority']}**.\n")
    L.append("Officer decision: ____________________   Conditions / covenants: ____________________\n")
    L.append("## Audit trail\n")
    if root is not None:
        from store import versions
        st = versions.stamp(root, model_used)
        L.append(f"- Versions: code {st['code_version']}, policy {st['policy_version']}, "
                 f"prompt {st['prompt_version']}")
    gw = getattr(llm, "LAST_CALL", {}) or {}
    if gw.get("findings"):
        L.append("- Gateway: " + "; ".join(gw["findings"]))
    if gw.get("payload_sha256"):
        L.append(f"- Narrative input: {len(gw.get('fields_sent', []))} allow-listed fields, "
                 f"sha256 {gw['payload_sha256'][:16]}")
    L.append(f"- Run ID: {run_id}\n- Narrative model: {model_used}\n"
             f"- Drafted at (UTC): {datetime.now(timezone.utc).isoformat(timespec='seconds')}\n"
             f"- Sources: application.json, financials.pdf, bank_statement.csv, gst_summary.csv, config/policy.yaml\n")
    return {"memo": "\n".join(L), "facts": facts, "model": model_used, "_summary": {"model": model_used}}
