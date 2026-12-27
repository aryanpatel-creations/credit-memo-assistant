# Independent validation report - template

**The validator must be independent of the person who built the system** (for the student project:
a faculty member, a KPMG mentor or a classmate who did not build it). The builder supplies the evidence
pack (`docs/validation_evidence.md`); the validator writes everything below.

| Item | Entry |
|---|---|
| System and version | Credit Memo Assistant, code version ____ , policy version ____ |
| Validator name and role | |
| Independence statement | "I did not design or build this system." |
| Date | |
| Risk tier assessed | High (influences credit decisions) / Medium / Low |

## 1. Conceptual soundness
Are the ratio definitions, projected DSCR method, policy rules and verifier design appropriate for the
stated purpose? Are the limitations stated honestly?

## 2. Data
Is the test data representative? (Synthetic and messy sets; public benchmark.) What is missing for a real
deployment?

## 3. Implementation testing
Re-run independently: `python -m pytest -q tests/`, `python run_pipeline.py --fresh`, `python evaluate.py`,
`python run_pipeline.py --source data/robustness`, `python evaluate_robustness.py`. Do results match the
evidence pack?

## 4. Outcome analysis
Golden set, robustness set, public benchmark, time study (if run). Where does the system disagree with
human judgement, and is that disagreement handled safely?

## 5. Controls
Kill switch, suspension, permissions, maker-checker, audit chain, fallback, recovery drill - each observed working?

## 6. Findings
| # | Finding | Severity (High/Medium/Low) | Builder's response | Closed? |
|---|---|---|---|---|
| 1 | | | | |

## 7. Conclusion
Fit for: [ ] demonstration only  [ ] supervised pilot on synthetic data  [ ] not fit - reasons:
Conditions:

Validator signature: ____________________
