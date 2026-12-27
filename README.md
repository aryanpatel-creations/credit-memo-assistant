# Credit Memo Assistant v3 - multi-agent AI with production-grade controls (student pilot)

Author: Aryan Patel. **Synthetic data only. The lending policy is illustrative, not any bank's.**

An MSME loan file arrives (e-mail, upload or batch). Eight agents read it, compute, check the policy and
draft a memo; a verifier checks every number and claim; an analyst (maker) reviews and submits; a
different officer (checker) decides. Everything is encrypted, logged in a tamper-evident audit chain,
monitored, and can be switched off.

```
e-mail / upload / batch -> intake checks -> encrypted store -> job queue -> worker
   -> extract (any layout, OCR) -> spread -> banking (3 formats) -> policy -> risk
   -> memo (template, or AI via privacy gateway) -> verifier -> analyst (maker) -> officer (checker)
problems at any step -> back to RM / manual queue      kill switch -> everything to the manual process
```

## Quick start (Windows commands; Mac/Linux in brackets)
```bash
python -m venv .venv
.venv\Scripts\activate                    (source .venv/bin/activate)
pip install -r requirements.txt           # also install Tesseract + Poppler for scanned files (see requirements.txt)
copy .env.example .env                    (cp .env.example .env)
python make_synthetic_applications.py     # 13 golden-set loan files + answer key
python run_pipeline.py --fresh            # intake -> queue -> agents
python manage_users.py demo               # one user per role; passwords printed ONCE
python webapp.py                          # http://127.0.0.1:5000
```

## Evaluate and prove it
```bash
python -m pytest -q tests/                          # 56 tests: foundation, inputs, controls, automation, web, red team, ops
python evaluate.py                                  # golden set: routing, extraction, flags, verifier mutation test
python make_messy_applications.py                   # robustness set: layouts, units, scans, 3 bank formats
python run_pipeline.py --source data/robustness
python evaluate_robustness.py
python public_benchmark.py                          # our checks vs. real rating-analyst weaknesses
python ops/load_test.py 100 2                       # throughput with 2 concurrent workers
python ops/backup.py drill                          # backup -> restore -> verify (timed)
python ci_gate.py                                   # fails if quality drops
python generate_governance_pack.py                  # docs/ai_inventory.md + docs/validation_evidence.md
python export_powerbi.py                            # output/powerbi_dataset.xlsx
```

## Time study (the only real performance number)
Manual baseline: `python review.py --manual APP-003` (times a memo written without the assistant).
Assisted: review in the web app; it records analyst and officer minutes automatically.
`python export_time_study.py` merges both into `output/reviews.csv` for the workbook's Time_Study sheet.

## Automation (e-mail in, notification out)
`python make_inbox_samples.py`, copy the zips into `inbox/`, run `python watch_inbox.py --once`.
Power Automate flows: `automation/power_automate_flows.md`. Scheduling and n8n: `automation/scheduling_and_n8n.md`.

## Map of the code
| Path | What it is |
|---|---|
| `intake_service.py` | The one entry point: safe zip, IDs, duplicates, consent, encryption, queue |
| `store/` | SQLite database, hash-chained audit log, encrypted document store, job queue, version stamps |
| `worker.py`, `orchestrator.py` | Queue worker; the agent workflow under the control plane |
| `agents/` | intake, fin_extract (layouts + OCR), spreading (ratios, projected DSCR), bank_parsers, banking, policy, risk, memo, verifier, monitor |
| `gateway.py`, `llm.py` | Privacy gateway; template narrative (default) or Gemini |
| `webapp.py`, `web/templates/` | Screens: login, queues, memo, maker-checker, admin, privacy, audit |
| `review.py`, `export_time_study.py` | Time-study recorder for the manual baseline; merge with web-app timings |
| `security.py`, `privacy.py`, `policy_admin.py`, `review_service.py` | Passwords, lockout, masking; DPDP features; policy maker-checker; human workflow rules |
| `config/` | policy, agent registry, kill switch + monitoring thresholds, privacy settings, RBI benchmarks |
| `ops/` | load test, backup / restore / drill |
| `docs/` | model card, AI inventory, validation report template + evidence, threat model, runbook, DPIA, RBI mapping |
| `public_data/` | how to test on real annual reports (PDFs are never committed) |
| `.github/workflows/ci.yml`, `Dockerfile`, `docker-compose.yml` | CI and optional containers (written, not run by the author) |

## Honest limits
Synthetic and public data only; illustrative thresholds; the verifier checks patterns, not meaning;
SQLite and a file-based key are pilot choices (a bank uses PostgreSQL/Oracle, SSO and a key vault);
no penetration test; the AI path and the Power Automate flows must be tested on your own machine.
