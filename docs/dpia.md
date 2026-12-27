# Data protection impact assessment (DPIA) - outline for the pilot

Prepared under the Digital Personal Data Protection Act, 2023 and DPDP Rules, 2025 as a student
exercise. Not legal advice: a bank's DPO and legal team own the real assessment.

## 1. Processing described
| Item | Detail |
|---|---|
| Purpose | Assess a loan application and prepare a draft memo for a credit officer |
| Data principals | Promoters, partners, proprietors and guarantors of MSME borrowers |
| Personal data | Names, PAN, contact details, KYC status, personal guarantees; business bank statements may contain personal transactions |
| Sources | The borrower (application), the bank's RM, consent-based data (Account Aggregator) |
| Recipients | Bank staff by role; optional AI provider receives only anonymised facts (gateway) |
| Retention | `config/privacy.yaml` (pilot default: documents 365 days unless a legal hold applies) |

## 2. Necessity and proportionality
- Only documents needed for credit assessment are required (policy `required_documents`).
- The AI path is optional and receives no identifiers; template mode needs no external service.
- Masking on all screens and logs; documents decrypted only on request, and that access is logged.

## 3. Rights of data principals
| Right | How it is handled |
|---|---|
| Information / consent | Consent record captured at intake: purpose, scope, validity |
| Access | Privacy > Access request -> masked export of everything held |
| Correction | Analyst re-runs with corrected documents; memo versions kept |
| Erasure | Privacy > Erasure: deleted unless a credit decision or legal hold requires retention; the reason is recorded |
| Grievance | Bank's grievance process; human review of every decision |

## 4. Risks and mitigations
| Risk | Likelihood x impact (pilot view) | Mitigation |
|---|---|---|
| Unauthorised access to documents | Medium x High | Roles, lockout, encryption at rest, audit of document views |
| Over-retention | Medium x Medium | Retention job with dry run; legal-hold flag |
| Data sent to third-party AI | Low x High | Gateway allow-list, token for names, identifier scan, template default |
| Inaccurate data drives a decision | Medium x High | Confidence scores, re-addition checks, verifier, maker-checker |
| Breach not reported in time | Low x High | Incident register; runbook step to inform the DPO |

## 5. Residual risks for a bank deployment
Key management, SSO, SIEM integration, vendor contracts with the AI provider, cross-border transfer
review, and alignment with RBI record-retention requirements.

## 6. Sign-off (to be completed by the bank)
DPO: ____________  Date: ________   Information security: ____________  Date: ________
