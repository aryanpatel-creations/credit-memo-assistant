"""
public_benchmark.py - do our checks point at the same weaknesses a professional rating analyst found?

Input: data/public_benchmark.json - Key Financial Indicators and weakness headings
from public Crisil Ratings rationales (8 small and mid-sized borrowers, one in default).

For each borrower we run the checks that CAN be computed from published indicators,
and compare them with the themes in the analyst's weakness headings:

  our check                                 analyst theme (keywords in the weakness headings)
  interest coverage below policy minimum -> debt servicing ("debt servicing", "debt protection")
  gearing above 1.0x (teaching threshold) -> leverage ("leverag", "levered")
  PAT margin below 1% (teaching threshold) -> profitability ("margin", "raw material", "accrual")
  revenue below INR 100 crore (teaching)  -> scale ("scale")
  liquidity descriptor Stretched or Poor  -> reported alongside (from the rationale itself)

Working-capital weaknesses cannot be tested: published indicators do not include
receivable or inventory days. That limitation is reported, not hidden.

IMPORTANT: 8 cases, Crisil-adjusted figures, our thresholds are teaching values, and a
rating is an opinion. This shows how to benchmark against professional judgement,
not that the system "agrees with Crisil" in general.
Writes output/public_benchmark_report.md
"""
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).parent

THEMES = {
    "debt_servicing": ["debt servicing", "debt protection"],
    "leverage": ["leverag", "levered"],
    "profitability": ["margin", "raw material", "accrual"],
    "scale": ["scale"],
    "working_capital": ["working capital"],
}


def analyst_themes(weaknesses):
    t = set()
    for w in weaknesses:
        lw = w.lower()
        for theme, keys in THEMES.items():
            if any(k in lw for k in keys):
                t.add(theme)
    return t


def our_signals(c, min_icr):
    s = set()
    if c["interest_coverage"] < min_icr:
        s.add("debt_servicing")
    if c["gearing"] > 1.0:
        s.add("leverage")
    if c["pat_margin_pct"] < 1.0:
        s.add("profitability")
    if c["operating_income"] < 100:
        s.add("scale")
    return s


def main():
    data = json.loads((ROOT / "data" / "public_benchmark.json").read_text())
    policy = yaml.safe_load((ROOT / "config" / "policy.yaml").read_text())
    min_icr = next(r["threshold"] for r in policy["rules"] if r["metric"] == "interest_coverage")
    testable = ["debt_servicing", "leverage", "profitability", "scale"]
    agree = {t: {"both": 0, "only_us": 0, "only_analyst": 0, "neither": 0} for t in testable}
    rows = []
    for c in data["cases"]:
        a, o = analyst_themes(c["weaknesses"]), our_signals(c, min_icr)
        for t in testable:
            key = "both" if (t in a and t in o) else "only_us" if t in o else "only_analyst" if t in a else "neither"
            agree[t][key] += 1
        rows.append(f"| {c['company']} | {c['rating']} | {c['interest_coverage']:.2f}x | {c['gearing']:.2f}x | "
                     f"{c['pat_margin_pct']:.2f}% | {c['operating_income']:,.0f} | {c['liquidity']} | "
                     f"{', '.join(sorted(o)) or '-'} | {', '.join(sorted(a)) or '-'} |")
    L = ["# Public benchmark: our checks vs. rating analysts' weaknesses", "",
         f"{len(data['cases'])} borrowers from public Crisil Ratings rationales (accessed {data['accessed']}). "
         "Figures are Crisil-adjusted (INR crore). Our thresholds for gearing, margin and scale are teaching values.",
         "", "| Borrower | Rating | Interest cover | Gearing | PAT margin | Revenue (cr) | Liquidity | Our signals | Analyst themes |",
         "|---|---|---:|---:|---:|---:|---|---|---|"] + rows + [
         "", "## Agreement by theme", "", "| Theme | Both | Only our check | Only the analyst | Neither |", "|---|---:|---:|---:|---:|"]
    for t in testable:
        g = agree[t]
        L.append(f"| {t} | {g['both']} | {g['only_us']} | {g['only_analyst']} | {g['neither']} |")
    wc = sum(1 for c in data["cases"] if "working_capital" in analyst_themes(c["weaknesses"]))
    L += ["", f"Working-capital weaknesses named by the analyst in {wc} of {len(data['cases'])} cases cannot be "
          "tested from published indicators (no receivable or inventory days). In the full system they come from "
          "the balance sheet and bank statement.",
          "", "How to read this: 'only the analyst' cells are where human judgement saw something our simple "
          "numeric checks did not (for example volatility of raw-material prices). That is the reason the system "
          "drafts and a person decides.", "", "Sources: the 'url' field of each case in data/public_benchmark.json."]
    (ROOT / "output").mkdir(exist_ok=True)
    (ROOT / "output" / "public_benchmark_report.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))
    return agree


if __name__ == "__main__":
    main()
