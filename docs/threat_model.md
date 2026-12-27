# Threat model (STRIDE) - Credit Memo Assistant v3

Assets: loan documents (personal and financial data), credit memos, credit decisions, the lending policy,
the audit log, the encryption key, user accounts.
Entry points: e-mail attachments (Power Automate), inbox folder, web upload, web screens, AI model API,
configuration files, backups.

| Threat (STRIDE) | Example | Mitigation in the build | Residual risk / bank step |
|---|---|---|---|
| **S**poofing | Someone logs in as an officer | Hashed passwords (scrypt), lockout after 5 failures, session timeout, roles | Use bank SSO with multi-factor login |
| **S**poofing | Fake e-mail sends a loan file | Files still pass every intake check and reach a person | Accept files only from the loan system or authenticated portals |
| **T**ampering | Edit an old audit record | Hash-chained audit log; auditor page shows the first broken record | Ship logs to a write-once store or SIEM |
| **T**ampering | Change thresholds quietly | Policy maker-checker; every memo stamped with policy version + hash | Restrict file-system access to config |
| **T**ampering | Malicious zip ("zip slip", zip bomb) | Path checks, type, count and size limits before anything is written | Malware scanning at the mail gateway |
| **R**epudiation | "I never approved that" | Decisions recorded with maker and checker names, in the audit chain | Digital signatures on decisions |
| **I**nformation disclosure | Stolen laptop or backup | Documents encrypted at rest; key not inside backups | Full-disk encryption; key in an HSM or key vault |
| **I**nformation disclosure | Personal data sent to an AI provider | Gateway: allow-list, tokenised name, identifier scan, template mode default | Enterprise model under the bank's contract |
| **I**nformation disclosure | Identifiers on screen or in logs | Masking of PAN, GSTIN, Aadhaar-like, account, phone, e-mail | Data-loss-prevention tooling |
| **D**enial of service | Flood of uploads or huge files | Size limits, queue with retries and dead-letter list | Rate limiting at the network edge |
| **E**levation of privilege | Analyst records a decision | Role checks on every route; decision is a human-only action; maker cannot be checker | Periodic access reviews |
| **E**levation (AI) | Prompt injection in a document or field | Narrations never sent; free text sanitised and flagged; verifier blocks decision words and echoes | Red-team the enterprise model before go-live |
| Cross-site request forgery | Forged form submit | CSRF token on every form; SameSite cookies | - |
| Clickjacking / XSS | Embedding or script injection | CSP, X-Frame-Options DENY, auto-escaped templates, memo HTML escaped | Regular dynamic scanning (e.g. OWASP ZAP) |

Tested by: `tests/test_webapp.py`, `tests/test_redteam.py`, `tests/test_automation.py`, `tests/test_foundation.py`.
Not done (needs a professional): penetration test by a CERT-In empanelled auditor, code review by the bank's AppSec team.
