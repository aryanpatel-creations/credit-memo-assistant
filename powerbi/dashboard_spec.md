# Power BI dashboard - page specification

Audience: credit operations head (page 1 and 3), model risk / audit (page 2 and 4).
Slicer on every page: Applications[run_id] (single select), Applications[sector].

## Page 1 - Pipeline overview ("Is work flowing?")
| Visual | Fields |
|---|---|
| 4 cards | [Applications], [Ready for Review %], [Returned to RM %], [Manual Fallback %] |
| Stacked bar | Axis: Applications[status]; Value: [Applications] |
| Table | app_id, borrower, sector, amount_lakh, status, flag_codes, verifier_status |
| Card | [Avg Pipeline ms] |

## Page 1b - Automation ("Are files flowing in by themselves?")
| Visual | Fields |
|---|---|
| 4 cards | [Files Received], [Auto Ready %], [Rejected at Intake %], [Avg Minutes Received to Ready] |
| Stacked column | Axis: IntakeLog[received_at] (by day); Value: [Files Received]; Legend: IntakeLog[outcome] |
| Table | IntakeLog: received_at, file, app_id, outcome, reason, flags, minutes_received_to_ready |

Note: "minutes received to ready" counts from when the file landed in the inbox. With OneDrive sync
and a scheduled watcher, most of that time is waiting for the next scan, not agent work.

## Page 2 - Quality and controls ("Can we trust it?")
| Visual | Fields |
|---|---|
| 4 cards | [Verifier First Pass %], [Flags per Drafted Memo], [Permission Denials], [Step Errors] |
| Bar | Axis: Flags[code]; Value: [Flags Raised]; Legend: Flags[severity] |
| Matrix | Rows: Flags[app_id]; Columns: Flags[code]; Values: [Flags Raised] |
| Text box | Latest Monitor[alerts] (use a card with the text field) |
| Static table | Evaluation results pasted from output/evaluation_report.md, labelled "synthetic test set" |

## Page 3 - Human review and value ("Is it worth it?")
| Visual | Fields |
|---|---|
| 3 cards | [Avg Manual Minutes], [Avg Assisted Minutes], [Time Reduction %] |
| Clustered bar | Axis: Reviews[mode]; Value: average of minutes |
| Donut | Legend: Reviews[draft_quality]; Values: count (assisted only - visual filter) |
| 3 cards | [Corrections per Memo], [Wrong Number Rate], [Missed Risk Rate] |
| Bar | Axis: Reviews[human_decision]; Value: count |

## Page 4 - Trace explorer ("What happened, step by step?")
| Visual | Fields |
|---|---|
| Bar | Axis: Steps[agent]; Value: [Avg Step ms] |
| Table | Events: ts, app_id, agent, event, risk_tier, duration_ms, detail (sorted by ts) |
| Slicer | Events[app_id] |

## Design rules
- Every page title states the question it answers.
- Every number from synthetic data carries the subtitle "Synthetic test data".
- No cost or revenue figure appears unless it comes from the Value_Model sheet with a named source.

## Page 5 - Model risk view (v3)
| Visual | Fields |
|---|---|
| 4 cards | [Reviews Done (web)], [Override Rate], [Low-Confidence Files], [Open Alerts] |
| Bar | Axis: LowConfidence[field]; Value: count of app_id ("which figures are hardest to read") |
| Table | Alerts: ts, message |
| Clustered bar | Avg Analyst Minutes (web) vs Avg Manual Minutes (from Reviews) |
