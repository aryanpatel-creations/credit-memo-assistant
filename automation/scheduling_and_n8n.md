# Running the watcher on a schedule, and the n8n alternative

## A. Windows Task Scheduler (free, recommended)

`automation/run_watcher.bat` runs one scan (`--once`) and appends output to `output/watcher_console.log`.

Command line (run once in a normal Command Prompt; change the path):
```
schtasks /Create /SC MINUTE /MO 5 /TN "CreditMemoWatcher" /TR "\"C:\path\to\code\automation\run_watcher.bat\""
```
Or with the Task Scheduler app: Create Basic Task -> Daily -> Start a program -> the .bat file ->
then open Properties -> Triggers -> Edit -> "Repeat task every 5 minutes" for "Indefinitely".

The task runs while you are logged in. Remove it with `schtasks /Delete /TN "CreditMemoWatcher"`.

For a live demo, simply keep `python watch_inbox.py` running in a terminal instead.

## B. Mac / Linux (cron)
```
*/5 * * * * cd /path/to/code && .venv/bin/python watch_inbox.py --once >> output/watcher_console.log 2>&1
```

## C. n8n instead of Power Automate (free, self-hosted)

Use this if you cannot use Power Automate with your account. n8n's community edition is free to
self-host (Docker or npm).

Workflow:
1. **Email Trigger (IMAP)**: your mailbox, download attachments on.
2. **IF**: attachment file name ends with `.zip`.
3. **Read/Write Files from Disk** (write): save the attachment into the INBOX folder.
4. **Execute Command**: `cd /path/to/code && python watch_inbox.py --once`
5. **Read/Write Files from Disk** (read): `OUTBOX/notifications/*.json` -> **Extract from File** (JSON)
6. **Send Email** (SMTP): to the reviewer, with status, flags and message.

Important for n8n 2.x: the **Execute Command** and **Local File Trigger** nodes are disabled by default
for security, because they can run any command and read the file system. To use step 4 you must
re-enable it by setting the environment variable `NODES_EXCLUDE` (for example `NODES_EXCLUDE="[]"`) and
restarting n8n. Do this only on your own laptop, never on a shared server.

If you run n8n in Docker, mount the code, inbox and outbox folders as volumes and use the paths as
they appear inside the container. Step 5 will re-send old notifications unless you move them after
sending; the simplest fix is to let the Python watcher run on Task Scheduler and use n8n only for
steps 1-3 and an email step triggered by new files.

I did not build or test an n8n workflow; treat this as a design to implement and test yourself.
