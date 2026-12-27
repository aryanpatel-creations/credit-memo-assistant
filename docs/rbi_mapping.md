# Mapping to RBI guidance (December 2026)

Two RBI documents matter for this system. Both are referred to as "guidance"; say "designed in line with",
never "compliant" - compliance is the bank's legal judgement.

## A. Guidance on Responsible Adoption of AI (RAAI), 10 Dec 2026 - voluntary
| Paragraph (topic) | Build |
|---|---|
| 18-21, 28 Board-approved AI policy | Out of scope for a student; `docs/model_card.md` + `docs/ai_inventory.md` are the inputs a policy would need |
| 37-39 Risk tiers | `risk_tier` per agent in `config/agents_registry.yaml`; high-tier outputs are verified |
| 40-43 Human oversight levels; empowered reviewers | Human-in-the-loop for every file; officers see flags, low-confidence figures and source documents |
| 101-105 Fallback and triggers | Manual queue + template; monitor thresholds; kill switch |
| 106-109 AI inventory | `docs/ai_inventory.md` generated from the registry |
| 139 Limit actions, systems, data, tools | Allowed actions per agent; gateway allow-list for model inputs |
| 140 Human sign-off lines | `write:credit_decision` is human-only; maker-checker in the web app |
| 141 Compounding errors across systems | Verifier after the model; re-addition checks both years; red-team tests |
| 142 Logging, reconstruction, independent intervention | Hash-chained audit log; kill switch read before every step |
| 143-144 Reliability of external inputs | Confidence scores; OCR repair flagged; suspicious-text flag |
| 149-150 Disclosure; explain principal factors | Banner on every screen; "Principal factors" page per application |
| 151-153 Human access and redress | Every file reaches a person; decisions recorded with names |
| 162-164 Fail safely; test fallback | Control tests and automation tests; recovery drill |

## B. Guidance on Regulatory Principles for Model Risk Management, 3 Dec 2026
| Expectation | Build |
|---|---|
| Model inventory and risk tiering | Registry + AI inventory with tiers |
| Independent validation before and after deployment, and periodically | `docs/validation_report.md` template + evidence pack; the validator must be independent of the builder |
| Change management | Policy maker-checker; versions stamped on every memo; CI quality gate blocks regressions |
| Ongoing monitoring | Monitor agent alerts; override rate from human reviews |
| Business continuity | Manual fallback; backup and tested recovery |
| Third-party models | Gemini is optional, behind the gateway; a bank would validate the provider's model with alternative methods where internals are not visible |
