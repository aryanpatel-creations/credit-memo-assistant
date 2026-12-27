# Runbook - operating the Credit Memo Assistant (pilot)

## Start and stop
| Task | Command |
|---|---|
| Web app | `python webapp.py` (http://127.0.0.1:5000) |
| Worker (processes the queue) | `python worker.py` (or `--once`) |
| Inbox watcher (e-mail automation) | `python watch_inbox.py` (or Task Scheduler with `--once`) |
| Everything in containers (optional) | `docker compose up --build` |

## Daily checks (5 minutes)
1. Dashboard: jobs failed (DEAD) should be 0. If not: Admin > Job queue > read the error > fix > Retry.
2. Admin > Monitoring: read any ALERT. Low-confidence alert -> look at the new document layouts. Override alert -> review agent changes with the model owner.
3. Audit page: "Hash chain verified". If BROKEN -> treat as a security incident (below).

## Kill switch
Admin > Kill switch > OFF, with a reason. All new and queued files go to the manual process
(`templates/manual_memo_template.md`). Turn it off when: verifier failures spike, a model or provider
changes unexpectedly, a security incident, or a policy error is found. Turn back on only after the
model owner and the credit head agree; record the reason.

## Suspend one agent
Admin > tick the agent > Save. Example: suspend `memo_agent` if narratives look wrong; the facts pack
is still produced and the analyst writes the memo by hand.

## Policy change
Admin 1 proposes (Admin > Propose) with a reason. Admin 2 approves. Re-run the golden set
(`python run_pipeline.py --fresh && python evaluate.py`) and read which flags changed before announcing.

## Users
Create: Admin > Users, or `python manage_users.py add <name> <role>`. Leavers: Deactivate on the same day.
Review the user list monthly.

## Backup and recovery
Daily: `python ops/backup.py backup` (copy the zip off the machine). Monthly: `python ops/backup.py drill`
and keep `output/dr_drill_report.md`. The key (`var/secret.key` or `CM_DATA_KEY`) is backed up SEPARATELY
in a secure place; without it, documents in a backup cannot be read.

## Incidents
1. Contain: kill switch OFF if the AI path is involved; deactivate affected accounts.
2. Record: Privacy > Incident register (title, severity, personal data yes/no).
3. Inform: the bank's information security and the DPO. Personal-data breaches have notification duties
   under the DPDP Rules; the DPO decides and handles them.
4. Preserve: take a backup of the current state before changing anything; do not edit the database.
5. Review: root cause, fix, test, written lessons; re-enable only with sign-off.

## Releases
Every change goes through GitHub Actions (tests + quality gate). Bump `CODE_VERSION` in
`store/versions.py`; memos made after the release carry the new version.

## Known gaps for a real deployment
Single sign-on and multi-factor login; HTTPS; key in a key vault with rotation; logs to the bank's SIEM;
PostgreSQL instead of SQLite for many concurrent users; integration with the loan origination system.
