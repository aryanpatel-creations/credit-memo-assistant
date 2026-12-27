# Validation evidence pack

Generated 2026-12-27 04:57 UTC on this machine. Synthetic data only.

## Automated tests

`python -m pytest -q tests/` -> **56 passed in 41.78s**

Test files: test_automation.py, test_controls.py, test_foundation.py, test_inputs.py, test_ops.py, test_redteam.py, test_webapp.py

## Golden set (planted faults)

**Synthetic data only.** These results show the build works as designed on planted test cases. They are not evidence of performance on real bank files.

| Measure | Result |
|---|---|
| Routing accuracy (right queue) | 100.0% |
| Extraction accuracy (228 fields) | 100.0% |
| Calculation accuracy (204 values) | 100.0% |
| Flag precision | 100.0% |
| Flag recall | 100.0% |
| Verifier catch rate (mutation test) | 100.0% |
| Verifier false-alarm rate (undamaged memos) | 0.0% |
| Control tests passed | 9/9 |
| Automation tests passed (inbox watcher) | 7/7 |

### Verifier mutation detail

| Mutation | Caught | Total |
|---|---:|---:|
| changed_number | 60 | 60 |
| decision_language | 36 | 36 |
| dropped_flag | 16 | 16 |

### Routing detail

| App | Actual | Expected |
|---|---|---|
| APP-001 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |
| APP-002 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |
| APP-003 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |
| APP-004 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |
| APP-005 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |
| APP-006 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |
| APP-007 | RETURNED_TO_RM | RETURNED_TO_RM |
| APP-008 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |
| APP-009 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |
| APP-010 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |
| APP-011 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |
| APP-013 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |
| APP-012 | READY_FOR_HUMAN_REVIEW | READY_FOR_HUMAN_REVIEW |

### Control tests

| Test | Result |
|---|---|
| test_kill_switch_sends_everything_to_manual | PASS |
| test_suspended_memo_agent_falls_back_but_keeps_facts | PASS |
| test_no_agent_can_record_a_credit_decision | PASS |
| test_agent_cannot_act_outside_its_permissions | PASS |
| test_unreadable_pdf_falls_back_to_manual | PASS |
| test_missing_document_returns_file_to_rm | PASS |
| test_verifier_blocks_invented_number | PASS |
| test_verifier_blocks_decision_language | PASS |
| test_trace_can_rebuild_the_run | PASS |

### Automation tests

| Test | Result |
|---|---|
| test_all_sample_files_reach_the_expected_outcome | PASS |
| test_zip_slip_writes_nothing_outside | PASS |
| test_every_file_leaves_the_inbox_and_gets_a_notification | PASS |
| test_ready_memo_is_copied_for_the_reviewer | PASS |
| test_kill_switch_still_applies_to_automated_intake | PASS |
| test_file_still_copying_is_left_for_next_scan | PASS |
| test_zip_bomb_style_limits | PASS |


## Robustness set (messy layouts, units, scans, bank formats)

Same companies as the golden set, documents re-issued in other layouts, units, scans and bank formats.

| Measure | Result |
|---|---|
| Routed to the right queue | 9/9 |
| Business flags match the golden set | 9/9 |
| Figures extracted within rounding tolerance | 151/151 |
| Bounce count matches across bank formats | 8/8 |

| Case | What is different | Outcome | Route OK | Flags OK | Fields OK | Read via | Bounces OK | Caution flags |
|---|---|---|---|---|---|---|---|---|
| APP-201 | Synonym labels; Bank A CSV layout with account details above the header | READY_FOR_HUMAN_REVIEW | yes | yes | 19/19 | text | yes | - |
| APP-202 | Latest year first, dates as 31.03.YYYY; Bank B layout (single Amount + Dr/Cr column, Indian grouping) | READY_FOR_HUMAN_REVIEW | yes | yes | 19/19 | text | yes | - |
| APP-203 | Figures in INR crore (2 decimals); bank data as Account Aggregator JSON | READY_FOR_HUMAN_REVIEW | yes | yes | 19/19 | text | yes | - |
| APP-204 | Figures in rupees with Indian grouping, a note-number column, no EBITDA line | READY_FOR_HUMAN_REVIEW | yes | yes | 18/18 | text | yes | - |
| APP-205 | SCANNED statement (needs OCR); 4 bounces written in Bank A style | READY_FOR_HUMAN_REVIEW | yes | yes | 19/19 | ocr | yes | - |
| APP-206 | SCANNED, latest year first, INR crore; Account Aggregator JSON | READY_FOR_HUMAN_REVIEW | yes | yes | 19/19 | ocr | yes | DQ_LOW_CONFIDENCE_EXTRACTION, DQ_PAT_ARITHMETIC_PY, DQ_PBT_ARITHMETIC_PY |
| APP-207 | Units not stated anywhere | READY_FOR_HUMAN_REVIEW | yes | yes | 19/19 | text | yes | DQ_LOW_CONFIDENCE_EXTRACTION |
| APP-208 | Profit after tax line missing | MANUAL_QUEUE | yes | yes | 0/0 | - | - | - |
| APP-209 | Typos in labels; 'March 31, YYYY' headers | READY_FOR_HUMAN_REVIEW | yes | yes | 19/19 | text | yes | - |


## Public benchmark (rating rationales)

8 borrowers from public Crisil Ratings rationales (accessed 2026-12-21). Figures are Crisil-adjusted (INR crore). Our thresholds for gearing, margin and scale are teaching values.

| Borrower | Rating | Interest cover | Gearing | PAT margin | Revenue (cr) | Liquidity | Our signals | Analyst themes |
|---|---|---:|---:|---:|---:|---|---|---|
| Hindustan Forging and Steel Industries | Crisil BB+/Stable | 3.33x | 1.38x | 0.33% | 83 | Adequate | leverage, profitability, scale | profitability, scale, working_capital |
| Procon RMC Plants Private Limited | Crisil BB+/Stable | 3.52x | 3.81x | 2.33% | 175 | Adequate | leverage | leverage, working_capital |
| Om Power Transmission Limited | Crisil BBB/Stable | 6.15x | 0.26x | 7.89% | 279 | Adequate | - | profitability, working_capital |
| Vipul Organics Limited | Crisil BB+/Stable | 5.56x | 0.72x | 2.72% | 163 | Stretched | - | profitability, working_capital |
| Dayal Industries Private Limited (consolidated) | Crisil BBB/Stable | 6.80x | 0.09x | 4.60% | 608 | Adequate | - | profitability, working_capital |
| SEPC Limited | Crisil D (downgraded from Crisil BB+/Negative) | 1.50x | 0.24x | 5.10% | 600 | Poor | debt_servicing | debt_servicing, profitability |
| Jay Bharat Spices Private Limited | Crisil BBB-/Stable | 6.19x | 1.24x | 1.16% | 663 | Adequate | leverage | leverage, profitability |
| Dewan and Sons (consolidated) | Crisil BBB+/Stable | 30.45x | 0.43x | 14.10% | 405 | Adequate | - | profitability, scale |

### Agreement by theme

| Theme | Both | Only our check | Only the analyst | Neither |
|---|---:|---:|---:|---:|
| debt_servicing | 1 | 0 | 0 | 7 |
| leverage | 2 | 1 | 0 | 5 |
| profitability | 1 | 0 | 6 | 1 |
| scale | 1 | 0 | 1 | 6 |

Working-capital weaknesses named by the analyst in 5 of 8 cases cannot be tested from published indicators (no receivable or inventory days). In the full system they come from the balance sheet and bank statement.

How to read this: 'only the analyst' cells are where human judgement saw something our simple numeric checks did not (for example volatility of raw-material prices). That is the reason the system drafts and a person decides.

Sources: the 'url' field of each case in data/public_benchmark.json.


## Load test

Machine: Windows 10, 8 CPU, Python 3.11.9
Files: 100 synthetic loan files; workers: 2

| Measure | Result |
|---|---|
| Intake (checks + encryption + queue) | 3.5 s (28.2 files/s) |
| Processing (all agents, 2 workers) | 13.2 s (455 files/minute) |
| Pipeline time per file, median | 236 ms |
| Pipeline time per file, 95th percentile | 320 ms |
| Audit events written | 2540 |

| Correctness check | Result |
|---|---|
| every file processed | PASS |
| no file processed twice | PASS |
| no job left waiting or failed | PASS |
| audit chain intact | PASS |

(Synthetic file generation took 1.0 s and is not part of the measurement.)


## Backup and recovery drill

Backup file: cm-backup-20261227-044840.zip (129 files, 5741 KB)

| Step | Time |
|---|---|
| Backup | 1.23 s |
| Restore to a new location | 0.49 s |
| Verify | 0.05 s |
| Total (recovery time in this drill) | 1.77 s |

| Check | Result |
|---|---|
| checksums match after restore | PASS |
| audit chain intact after restore | PASS |
| same number of applications | PASS |
| documents unreadable without the separately-kept key | PASS |
| documents readable once the key is supplied | PASS |

Restored: 25 applications, 24 memos, 533 audit events.
Run this drill on a schedule (for example monthly) and keep the reports: regulators ask for tested recovery.


