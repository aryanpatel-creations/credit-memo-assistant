"""Risk agent: groups flags into risk areas and suggests what the credit officer
might ask or consider. Suggestions only - the officer decides what applies.
Text here deliberately contains no numbers (the verifier checks every number)."""

LIBRARY = {
    "DSCR_BELOW_MIN": ("Repayment capacity",
                       "Are there projections showing higher cash accruals once the new machinery runs?",
                       "Longer tenor, lower amount, moratorium, or additional promoter contribution."),
    "DSCR_PROJ_AVG_BELOW_MIN": ("Repayment capacity",
                                "What growth and margin assumptions sit behind the projections, and what has the business achieved so far?",
                                "Longer tenor, step-up repayment schedule, or a lower loan amount."),
    "DSCR_PROJ_MIN_BELOW_FLOOR": ("Repayment capacity",
                                  "How will the instalments be met in the weakest projected year?",
                                  "Moratorium or step-up repayments matched to the ramp-up; debt service reserve account."),
    "CURRENT_RATIO_BELOW_BENCHMARK": ("Liquidity",
                                      "Why are current liabilities high relative to current assets?",
                                      "Promoter infusion into working capital; review of creditor terms."),
    "LEVERAGE_ABOVE_MAX": ("Leverage",
                           "What is the plan to raise net worth or reduce borrowings?",
                           "Equity or unsecured promoter loans subordinated to the bank."),
    "INTEREST_COVER_BELOW_MIN": ("Repayment capacity",
                                 "Why is the finance cost so high relative to operating profit?",
                                 "Refinancing high-cost debt; covenant on minimum interest cover."),
    "COLLATERAL_COVER_BELOW_MIN": ("Security",
                                   "Is there other property or a guarantee that can be offered?",
                                   "Additional collateral, personal guarantee, or a credit guarantee scheme if eligible."),
    "CHEQUE_BOUNCES_ABOVE_MAX": ("Conduct of account",
                                "What caused the cheque returns, and have the payees been paid since?",
                                "Escrow of receivables; closer monitoring of the account."),
    "GST_REVENUE_MISMATCH": ("Information quality",
                             "Why does GST turnover differ from revenue in the financial statements?",
                             "Reconciliation certified by the auditor before any further step."),
    "VINTAGE_BELOW_MIN": ("Business track record",
                          "What experience do the promoters bring from earlier businesses?",
                          "Lower initial exposure with review after a period of conduct."),
    "EXPOSURE_ABOVE_LIMIT": ("Product fit",
                             "Should this request go to a different product or a higher authority?",
                             "Route to the appropriate product or committee as per delegation."),
    "DQ_EBITDA_ARITHMETIC": ("Information quality",
                             "Which figure is correct? Ask for the auditor-signed statements.",
                             "Re-run the analysis once corrected statements are received."),
    "DQ_PBT_ARITHMETIC": ("Information quality", "Which figure is correct?", "Obtain corrected statements."),
    "DQ_PAT_ARITHMETIC": ("Information quality", "Which figure is correct?", "Obtain corrected statements."),
    "DQ_BALANCE_SHEET_TALLY": ("Information quality", "Why does the balance sheet not tally?",
                               "Obtain corrected statements."),
}


LIBRARY.update({
    "DQ_LOW_CONFIDENCE_EXTRACTION": ("Information quality",
                                     "Do the listed figures match the signed statements?",
                                     "Officer checks each listed figure against the source before relying on it."),
    "DQ_UNITS_UNCLEAR": ("Information quality", "In what units are the statements presented?",
                         "Obtain statements with units stated; re-run the analysis."),
    "DQ_SUSPICIOUS_TEXT": ("Information quality / security", "Who prepared the application text and why does it contain instructions?",
                           "Treat the file with caution; confirm details directly with the borrower."),
    "DQ_LIABILITY_LINES_INCOMPLETE": ("Information quality", "Which liability lines are not in the spread?",
                                      "Analyst completes the spread by hand from the balance sheet."),
    "DQ_ASSET_LINES_INCOMPLETE": ("Information quality", "Which asset lines are not in the spread?",
                                  "Analyst completes the spread by hand from the balance sheet."),
})


def build_register(flags):
    rows = []
    for f in flags:
        code = f["code"][:-3] if f["code"].endswith("_PY") else f["code"]
        if code.endswith("_NOT_COMPUTED"):
            area, question, mitigant = ("Information gap", "Please provide the information needed to compute this measure.",
                                        "Officer to obtain the missing data before deciding.")
        else:
            area, question, mitigant = LIBRARY.get(code, ("Other", "Review manually.", "Officer to assess."))
        rows.append({"code": f["code"], "severity": f["severity"], "risk_area": area,
                     "question_for_borrower": question, "mitigant_to_consider": mitigant})
    return {"register": rows, "_summary": {"risks": len(rows)}}
