# Power Automate: email in, notification out

Two cloud flows that use **standard connectors only** (Office 365 Outlook and
OneDrive for Business). Microsoft's free Power Automate licence for work or
school accounts covers cloud flows with standard connectors, but your
organisation's admin can still block Power Automate, so check that you can open
make.powerautomate.com with your UPES (or other work/school) account first.

```
Email with LOAN-APPLICATION zip
   -> Flow 1 saves the zip to OneDrive /CreditMemo/inbox
   -> OneDrive syncs it to your laptop
   -> watch_inbox.py runs all agents (Task Scheduler every 5 min, or left running)
   -> watcher writes /CreditMemo/outbox/notifications/<...>.json (+ memo copy in /outbox/memos)
   -> OneDrive syncs it up
   -> Flow 2 emails the reviewer (memo attached) or the RM (file returned / rejected)
```

Why not let Power Automate start Python directly? That needs the action
"Run a flow built with Power Automate for desktop", which is a premium feature
(free users are asked to start a trial), and on Windows Home desktop flows
cannot be triggered from the cloud. The file handoff through OneDrive avoids both.

> I could not run these flows in my environment. Build them, then open each run's
> history and check every step's inputs and outputs on the first test.

## 0. One-time setup (15 minutes)

1. Install / sign in to the OneDrive desktop app with your work or school account.
2. In OneDrive create: `CreditMemo/inbox`, `CreditMemo/outbox/notifications`, `CreditMemo/outbox/memos`.
3. In the project's `.env` set (use your real synced path):
   ```
   INBOX_DIR=C:\Users\YourName\OneDrive - YourOrg\CreditMemo\inbox
   OUTBOX_DIR=C:\Users\YourName\OneDrive - YourOrg\CreditMemo\outbox
   ```
4. Test locally first: copy `inbox_samples\APP-101.zip` into the inbox folder and run
   `python watch_inbox.py --once`. A notification JSON should appear in outbox\notifications.

## 1. Flow 1 - "Loan file intake" (email -> OneDrive inbox)

1. make.powerautomate.com -> **Create** -> **Automated cloud flow**.
   Name: `Credit memo - intake`. Trigger: **When a new email arrives (V3)** (Office 365 Outlook) -> Create.
2. Trigger settings (show advanced / all parameters):
   - Folder: `Inbox`
   - Include Attachments: **Yes**
   - Only with Attachments: **Yes**
   - Subject Filter: `LOAN-APPLICATION`  (only emails with this in the subject are picked up)
3. **+ New step** -> **Apply to each** (newer designer: **For each**).
   Select an output: dynamic content **Attachments**.
4. Inside the loop add **Condition**:
   - Left: expression `endsWith(toLower(items('Apply_to_each')?['name']), '.zip')`
   - Operator: `is equal to`  Right: expression `true`
   - If your loop is called `For_each`, use `items('For_each')` everywhere below.
5. In **If yes** add **Create file** (OneDrive for Business):
   - Folder Path: `/CreditMemo/inbox`
   - File Name (expression): `concat(utcNow('yyyyMMddHHmmss'), '_', items('Apply_to_each')?['name'])`
     (the timestamp stops two emails with the same file name overwriting each other;
      the watcher identifies the application from application.json, not the file name)
   - File Content (expression): `base64ToBinary(items('Apply_to_each')?['contentBytes'])`
     Using `contentBytes` directly is a common cause of corrupted files.
6. Optional, after the loop: **Reply to email (V3)**, Message Id from the trigger,
   Body: `Received. You will get an email when the draft memo is ready.`
7. **Save**. Test: email yourself with subject `LOAN-APPLICATION APP-101` and attach
   `inbox_samples/APP-101.zip`. The zip should appear in OneDrive within a minute or two.

## 2. Flow 2 - "Memo ready notification" (OneDrive outbox -> email)

1. **Automated cloud flow**, name `Credit memo - notify`.
   Trigger: **When a file is created** (OneDrive for Business), Folder: `/CreditMemo/outbox/notifications`.
2. **Parse JSON**
   - Content: the trigger's **File content**. If the step fails with a type error, use the expression
     `json(base64ToString(triggerBody()?['$content']))` instead.
   - Schema: **Use sample payload to generate schema** and paste one notification file from
     `code/sample_output/outbox/notifications/`.
3. **Condition**: `status` (from Parse JSON) is equal to `READY_FOR_HUMAN_REVIEW`.
4. **If yes**:
   - **Get file content using path** (OneDrive for Business):
     File Path `/CreditMemo/outbox/memos/@{body('Parse_JSON')?['memo_file']}`
   - **Send an email (V2)**:
     - To: the reviewer (for the demo: yourself)
     - Subject: `Draft memo ready: @{body('Parse_JSON')?['app_id']} - @{body('Parse_JSON')?['borrower']}`
     - Body: message, verifier status, flags with expression `join(body('Parse_JSON')?['flags'], ', ')`,
       and the line "SYNTHETIC DATA - draft only - the credit officer decides".
     - Attachments: Name `@{body('Parse_JSON')?['memo_file']}`, Content = File content from the previous step.
5. **If no** (returned to RM, manual queue, rejected):
   - **Send an email (V2)** to the RM / operations mailbox (for the demo: yourself)
     Subject `Action needed: @{body('Parse_JSON')?['file']} - @{body('Parse_JSON')?['status']}`,
     Body: `reason` and `message`.
6. Optional: **Post message in a chat or channel** (Microsoft Teams) instead of, or as well as, email.
7. **Save** and test by dropping `inbox_samples/notes.txt` into the inbox: you should get an
   "Action needed ... REJECTED_AT_INTAKE" email.

## Things to know

- Microsoft notes the OneDrive file trigger can fire more than once for one file, so the reviewer may
  occasionally get a duplicate email. The watcher itself is safe: a second copy of the same application
  is rejected as a duplicate.
- Keep zips small. The watcher refuses anything over 25 MB unpacked.
- Use synthetic files only. The flows move data through your email and OneDrive.
- Screenshots of both flows and their run history are good evidence for your portfolio.
