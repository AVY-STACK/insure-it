# Decisions

| # | Decision | Reason |
|---|---|---|
| D-001 | All customer data stays in ap-south-1. CloudFront (static SPA only) and its us-east-1 ACM certificate are the only global components and hold no data. | Spec section 2, data residency rule |
| D-002 | Compose, Dockerfiles and Terraform are written but could not be executed in the build workspace. | Docker registries, HashiCorp and ClamAV hosts are blocked by its network policy |
| D-003 | Tests run on a real PostgreSQL 16. S3 and SQS use moto, mail uses a local SMTP sink, and clamd uses a stand-in that speaks the clamd INSTREAM protocol and detects only EICAR. | Same network limit. The stand-ins are test-only and never shipped in the app |
| D-004 | Stages with a criterion that could not be verified are marked `[~]`, not ticked, and the build continues. | Spec section 0 rules 2 and 4 |
| D-005 | AWS variables already present in the workspace are not used. | Not supplied as the section 1 deploy inputs |
| D-006 | RLS helper functions are owned by `app_definer`, a role with no login and no BYPASSRLS, which has explicit read policies on three tables only. | FORCE RLS also binds the owner; this avoids any BYPASSRLS role |
| D-007 | Application roles have no DELETE grant on any table. The retention job gets narrow rights when it is built. | Enforces "soft delete only" in the database |
| D-008 | The Platform Admin creates Company Admins only during a read_write support grant. Otherwise the Group Admin creates them. | The RLS rule in section 4.4 outranks section 6.1 convenience |
| D-009 | Threat-model findings G-1 to G-8 are accepted as build requirements. STAGE-2 is unticked until G-1 to G-4 and G-7 are fixed and tested. | Confirmed by probes against the migrated database (docs/threat-model.md section 2) |
| D-010 | Company and Group Admins can see support-session audit rows for their own data (G-5). | The customer who grants access should see how it was used; section 4.8 requires it to be audited as support |
| D-011 | Defaults in docs/requirements-gaps.md are followed unless Sachin changes them. D-010 replaces the C-13 default. For C-04, consent withdrawal wins over last-admin protection, except for the last Platform Admin. | Spec section 0 rule 6; section 5 outranks section 6 |
| D-012 | `users.is_admin` marks admins; platform and group users are always admins. A user is plant-limited only when all their roles are plant-scoped. | Schema needs one clear rule for each |
| D-013 | Template submissions are visible only to the submitting company and the platform, not its group. Approved files move to `shared/templates/`. | Section 4.4 submitter anonymity; threat model U-3 |
| D-014 | Letter templates are files in the repository; the database row only names one. | Threat model U-2: stored Jinja2 source could run code in the worker |
| D-015 | User status and session are checked on every request, not only on refresh. Pause takes effect within 15 minutes, at refresh. | Threat model A-6, U-10; spec section 4.1 |
| D-016 | `app_definer` also has column-limited reads for sign-in and link lookups, and writes failed sign-ins and number counters. Supersedes the "three tables" wording in D-006. | Sign-in happens before any tenant context exists |
| D-017 | The as-on date is entered at upload and applies to the whole file. Negative values are refused. | Spec 7.3 stores it on the sync run as well; one date per file prevents mixed snapshots |
| D-018 | 90-day password rotation stays as specified and is recorded as an ASVS exception. | Spec section 4.1 is explicit; threat model U-6 |
| D-019 | Priya's review of 482fcec (verdict: block) is accepted. Findings 1 to 11 are fixed and tested before STAGE-7 and later work is accepted. STAGE-2 is unticked again. | Each finding was proved with SQL or a reproduction |
| D-020 | The database also enforces admin rights: `app.is_admin` is part of the context and is required for writes to users, invites, roles, plant assignments and support grants. | Section 4.3 requires permissions in the API and by RLS (review finding 8) |
| D-021 | A soft-deleted company is not readable through a support grant. | Least access; the spec is silent (review finding 18) |
| D-022 | Password reset links last 30 minutes. | Threat model A-11; the spec is silent and the shorter life is safer |
| D-023 | Production mail goes through the SES API with the task role, not SMTP credentials. | No long-lived secret to store or rotate |
| D-024 | Scheduled work arrives as job messages to one worker entry point, `app.jobs.worker`. | One path to secure and test (threat model W-1, W-3) |
| D-025 | Admins are never plant-limited, even if all their roles are plant-scoped. Refines D-012. | Otherwise such an admin would lose the audit log |
| D-026 | `allowed_email_domains` and `email_connections` writes also require admin rights in the database. | Same risk as the tables in D-020 |
| D-027 | An uploaded ERP file is a company-owned document; the sync run points to it. Data is "Stale" from 35 days after its as-on date. | The file exists before the run; the as-on date is what the coverage check relies on |
| D-028 | Sign-in delays apply per account and address together, with loose account-wide and address-wide limits. | One attacker could otherwise lock out a user or a whole office (review finding 9) |
| D-029 | Company and Group Admins keep all 12 permissions, including approving submissions, confirming settlements and recording premiums. Supersedes the default in requirements-gaps S-01 and D-011 on this point. | Decided by Sachin on 19 Dec 2026. Trade-off accepted: one admin can enter and approve; segregation of duties then rests on who is made Admin |
| D-030 | There is no per-account sign-in cap. Sign-in is limited by the per-account-and-address delay and a loose per-address window. Supersedes the account-wide part of D-028. | Security re-check: a botnet could reach the 100-failure account cap and lock the owner out |
| D-031 | Forgot-password is capped per address (429). The per-account cap of five mails an hour skips the mail silently with the same reply. | Security re-check: five requests from anyone could stop the owner asking |
| D-032 | A document is readable only with a permission that matches its owner type (policy and company: policies.view; claim: a claims permission; incident: incidents.report or review; template and ERP run: data.upload). | Security re-check: policies.view alone must not open claim files |
| D-033 | An idempotency key is tied to the path, query string and company of the request. Accepting an invite revokes the person's earlier sessions. | Security re-check findings |
