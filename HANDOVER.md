# Handover

State on 19 Dec 2026. Read with PROGRESS.md, DECISIONS.md and TEAM.md. The spec is docs/INSURE-IT_BUILD_SPEC.md.

## Verified in the build workspace
- Backend: 1,568 tests on PostgreSQL 16, including tenant isolation for every table. ruff, mypy strict, bandit clean.
- Web: 199 unit tests. 126 browser tests against the real API at 1440 and 390 px; 115 more are placeholders, skipped.

## Why some stages are `[~]`
| Stage | Missing |
|---|---|
| 1 | Docker Compose and CI have never run (registries blocked) |
| 5 | Proof that claims survive consent withdrawal, once claims exist |
| 7 | Refusal of expired or foreign signed URLs against MinIO or S3; real ClamAV |
| 8, 9 | Backend done. Screens and browser tests not built |

## Not started or unfinished
- STAGE-10 and 11 backend: partial, untested code on branch `wip/templates-incidents`.
- STAGE-12 claims, STAGE-13 email and links, STAGE-14 PDFs, reminders, dashboards, demo seed.
- STAGE-15: Terraform written and scanned with checkov only. Never planned or applied. Needs the section 1 inputs.
- A second independent review of everything after commit 482fcec. The first review blocked the build; its findings are reported fixed but have not been re-checked by the reviewer.

## Next owners
Vikram: claims. Karan: templates and incidents. Nikhil: email and links. Ishita: policy, data and document screens; also hide raw permission codes on the Roles screen. Arjun: PDFs, reminders, dashboards. Priya: second review. Sneha: replace placeholder browser tests.

## First run elsewhere
`docker compose up --build`, then `make help`. Expect to fix small problems: this has not been run. CI actions are pinned to tags, not commit SHAs: run `make pin-actions`.
