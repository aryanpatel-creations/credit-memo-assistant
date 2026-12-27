# CV entry, deck outline and interview answers - Credit Memo Assistant v3

## CV entry (use only numbers from YOUR run; [brackets] = fill after you measure)

**Credit Memo Assistant - multi-agent AI with production-grade controls for MSME lending** | Python, Flask, SQLite, Power Automate, Power BI, Tesseract OCR | [Month Year]
- Built an 8-agent system that turns an MSME loan file into a verified draft credit memo; analyst (maker) and a different officer (checker) review it in a role-based web app with encrypted storage and a tamper-evident audit log.
- Made it robust to real-world inputs: layout-tolerant extraction with per-figure confidence, OCR for scanned statements, three bank-statement formats including Account Aggregator JSON, projected DSCR; all 9 messy test cases handled correctly.
- Designed controls in line with RBI's Dec-2026 AI and model-risk guidance: kill switch, maker-checker policy changes, privacy gateway for AI, DPDP consent/erasure features; 56 automated tests incl. red-team and recovery drill; CI quality gate.
- Benchmarked checks against 8 public credit-rating rationales (incl. one default): agreed with analysts on debt-servicing and leverage, and documented where human judgement saw more.
- [Ran a time study with N reviewers: X vs Y minutes per memo.]  (only after you run it)

## 10-slide deck outline
1. Title: "AI drafts, people decide: a production-minded credit memo assistant"
2. Problem and evidence (DBS: memos up to 40% of RM time; SIDBI MSME credit gap)
3. Why agent projects fail (Gartner, Capgemini, Evident) -> my design answers
4. Architecture: intake -> queue -> agents -> verifier -> maker -> checker; kill switch and fallback
5. Real-world inputs: layouts, OCR, bank formats; robustness results
6. Trust: verifier, red-team results, privacy gateway, audit chain
7. Demo: web app (upload -> draft -> edit re-verified -> submit -> decide -> principal factors)
8. Governance: RBI mapping, model card, validation pack, DPIA, threat model
9. Evidence: golden set, robustness, public benchmark, load test, recovery drill (all labelled synthetic/public)
10. Road to production: SSO, key vault, PostgreSQL, loan-system integration, independent validation, pilot

## Interview questions and answers

**1. Is this production-ready?**
It's a pilot-ready reference build. The engineering practices are production-grade: queue with retries, encryption at rest, audit chain, maker-checker, CI quality gate, tested recovery. What a bank would still add: its own data and policy, SSO and a key vault, its database, integration with the loan system, a penetration test and independent model validation.

**2. Why multi-agent and not one prompt?**
Each step has a different risk. Numbers must be exact and testable, so they are code; rules come from a versioned policy file; only three narrative paragraphs can use a model. Separate agents get separate permissions, tests and owners, and I can suspend one without stopping the rest.

**3. How do you stop the AI making things up?**
Three layers: the model never computes a number; a privacy gateway sends it only an allow-list of anonymised facts; the verifier checks every number, every flag, direction words like "rose/fell", numbers in words, promises, identifiers and decision words. My red-team tests cover each attack and the file goes to the manual queue if anything fails.

**4. What about prompt injection?**
Bank narrations never reach the model. Free text from the borrower (like loan purpose) is checked; instruction-like text is removed and the file gets a HIGH flag so a person sees it. Even if something slipped through, the verifier blocks decision words.

**5. How did you handle messy real-world documents?**
A label dictionary with synonyms and fuzzy matching, unit and year detection, Indian digit grouping, OCR with line confidence and digit repair. Each figure gets a confidence score; low confidence is flagged for a person. Re-adding the statements for both years caught an OCR misread that confidence alone missed.

**6. What did the public benchmark show?**
On 8 real rating rationales, our numeric checks matched the analyst on debt servicing (including the defaulted company) and on leverage, but missed most profitability concerns like raw-material volatility. That is exactly why a person decides.

**7. How does it map to RBI guidance?**
RAAI (voluntary): limits on agent actions, human sign-off lines, reconstructable logs, independent kill switch, inventory, fail-safe fallback, explanation of principal factors. Model-risk guidance: inventory and tiering, independent validation template and evidence pack, change management, monitoring, continuity.

**8. What is maker-checker and where did you use it?**
Two different people must act: the analyst submits, a different officer decides; one admin proposes a policy change, another approves. The code enforces it, not just the screens.

**9. How is personal data protected?**
Encryption at rest with the key kept outside backups; masking of PAN, GSTIN, account numbers on screens and logs; consent recorded at intake; access and erasure requests (erasure respects legal retention when a decision exists); retention job; incident register; DPIA outline.

**10. How do you know it scales?**
A load test with two workers processed 100 files with every file handled exactly once and the audit chain intact. The numbers are from a small cloud machine; I quote them with the machine description.

**11. What breaks first in a real bank?**
Extraction on full annual reports and poor scans (more manual review), SQLite with many users (move to PostgreSQL), and identity (needs bank SSO). The monitor's low-confidence alert is designed to show the first one early.

**12. What would you do in your first 90 days at a bank?**
Weeks 1-4: interviews, baseline time study, data access approvals, model-risk and InfoSec engagement. Weeks 5-8: re-platform on bank infrastructure with the bank's policy; shadow mode on historical files. Weeks 9-12: independent validation findings closed; a small live pilot with maker-checker; go/no-go on measured time and error rates.
