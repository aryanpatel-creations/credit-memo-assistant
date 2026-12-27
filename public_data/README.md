# Public data for testing

| Source | What it gives | How it is used |
|---|---|---|
| Credit rating rationales (Crisil, ICRA, CARE, India Ratings, Acuite) | Key financial indicators, bank facilities, analyst's strengths/weaknesses | `data/public_benchmark.json` + `python public_benchmark.py` |
| Annual reports of SME-listed companies (NSE Emerge, BSE SME) | Real audited statements in many layouts | Download into `annual_reports/`, enter true figures in `annual_report_truth.csv`, run `score_public_extraction.py` |
| RBI DBIE corporate statistics | Industry ratios | `config/benchmarks.yaml` (with sources) |
| ReBIT Account Aggregator specifications | Official data formats | Bank JSON adapter in `agents/bank_parsers.py` |

## Finding SME annual reports
1. NSE: Emerge platform page lists SME companies (download the list of NIFTY SME EMERGE stocks as CSV).
2. Pick 10 companies across sectors. On each company's website open "Investors" > "Annual Report".
3. Download the latest report PDF into `public_data/annual_reports/`.

## Rules
- Do not commit the PDFs to GitHub (copyright). `.gitignore` excludes `public_data/annual_reports/`.
- Store only the figures you test against, with the page number you took them from.
- Real customer data (bank statements, GST returns, KYC, bureau reports) is never public and must never be used.

## What to expect
Full annual reports are much harder than a bank's standard financial summary: many pages, notes,
standalone and consolidated statements, Ind AS line items split across several lines. Expect lower
accuracy, low-confidence flags and "lines incomplete" flags. That is the safety net doing its job.
In a bank the cleaner route for companies is XBRL financial data filed with the Ministry of Corporate
Affairs, or the bank's own spreading template filled by the borrower's CA.
