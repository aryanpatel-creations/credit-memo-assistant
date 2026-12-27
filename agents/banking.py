"""Banking-behaviour agent: reads the bank statement and GST summary.

Inward return  (IW CHQ RTN) = a cheque the BORROWER issued bounced  -> counts against the borrower.
Outward return (OW CHQ RTN) = a cheque the borrower DEPOSITED bounced (its buyer's problem)
                              -> recorded, but not counted as the borrower's bounce.
"""
from collections import defaultdict


def analyse(bank_rows, gst_rows, revenue_latest_lakh, incorporation_year, fy_end_year, bank_format="csv"):
    """bank_rows come from agents/bank_parsers.py in one standard form, whatever the source layout."""
    from agents.bank_parsers import classify
    kinds = [classify(r["narration"]) for r in bank_rows]
    inward = [r for r, k in zip(bank_rows, kinds) if k == "inward_return"]
    outward = [r for r, k in zip(bank_rows, kinds) if k == "outward_return"]
    business_credits = sum(r["credit"] for r, k in zip(bank_rows, kinds) if k is None)
    month_end = {}
    for r in sorted(bank_rows, key=lambda x: x["date"]):   # last row of a month = month-end
        month_end[r["date"][:7]] = r["balance"]
    gst_total_lakh = sum(float(g["taxable_turnover_inr"]) for g in gst_rows) / 1e5
    m = {
        "inward_bounces_12m": len(inward),
        "outward_returns_12m": len(outward),
        "bank_credits_lakh": business_credits / 1e5,
        "avg_month_end_balance_lakh": (sum(month_end.values()) / len(month_end)) / 1e5 if month_end else 0.0,
        "min_month_end_balance_lakh": min(month_end.values()) / 1e5 if month_end else 0.0,
        "months_covered": len(month_end),
        "gst_turnover_lakh": gst_total_lakh,
        "gst_months": len(gst_rows),
        "gst_revenue_variance": abs(gst_total_lakh - revenue_latest_lakh) / revenue_latest_lakh,
        "gst_minus_revenue_lakh": gst_total_lakh - revenue_latest_lakh,
        "bank_credits_to_revenue": (business_credits / 1e5) / revenue_latest_lakh,
        "vintage_years": fy_end_year - incorporation_year,
    }
    return {"banking": m, "bank_format": bank_format,
            "_summary": {"inward_bounces": len(inward), "gst_variance": round(m["gst_revenue_variance"], 4),
                         "format": bank_format}}
