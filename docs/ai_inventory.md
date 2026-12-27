# AI inventory

Generated 2026-12-27 from config/agents_registry.yaml. Code version 3.0.0, policy 0.2+e5df9d76ce.

| Agent | Purpose and scope | Accountable owner | Risk tier | Underlying model | Autonomy and human involvement | Allowed actions | Testing |
|---|---|---|---|---|---|---|---|
| intake_agent | Check the file is complete and read the financial statements | Credit operations lead | low | Deterministic code | Prepares; a person reviews every file; cannot decide | read:application_file, write:extracted_data | test_inputs, test_controls |
| spreading_agent | Compute ratios from extracted figures | Credit analytics lead | medium | Deterministic code | Prepares; a person reviews every file; cannot decide | read:extracted_data, write:ratios | test_inputs, evaluate |
| banking_agent | Analyse bank statement and GST turnover | Credit analytics lead | medium | Deterministic code | Prepares; a person reviews every file; cannot decide | read:application_file, read:extracted_data, write:banking_metrics | test_inputs, robustness |
| policy_agent | Compare metrics with the lending policy and list deviations | Credit policy head | high | Deterministic code | Prepares; a person reviews every file; cannot decide | read:policy, read:ratios, read:banking_metrics, read:extracted_data, write:policy_flags | evaluate (flag precision/recall) |
| risk_agent | Group flags into risks and suggest questions and mitigants to consider | Credit risk head | medium | Deterministic code | Prepares; a person reviews every file; cannot decide | read:policy_flags, read:ratios, read:banking_metrics, write:risk_register | evaluate |
| memo_agent | Draft the credit memo from verified facts only | Credit analytics lead | high | Template (default) or Gemini via privacy gateway | Prepares; a person reviews every file; cannot decide | read:facts, read:policy_flags, read:risk_register, write:memo_draft | test_redteam, verifier mutation test |
| verifier_agent | Check every number and flag in the memo against the facts | Model risk / internal audit | high | Deterministic code | Prepares; a person reviews every file; cannot decide | read:facts, read:policy_flags, read:memo_draft, write:verification | mutation test, test_redteam |
| monitor_agent | Watch run-level metrics and raise alerts | Model risk / internal audit | medium | Deterministic code | Prepares; a person reviews every file; cannot decide | read:traces, read:run_summary, write:alerts | test_ops, monitor alerts |

Human-only actions (no agent may hold them): write:credit_decision, write:policy, write:sanction_letter.
Material changes and incidents: see the audit log (policy_approved, kill_switch_changed, incident_logged events).
