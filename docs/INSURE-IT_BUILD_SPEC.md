# Insure-IT — Complete Build Specification (single-run)

**Product:** Insure-IT, by AVY Consulting
**Mascot:** Professor Sure (owl in hard hat, glasses, hi-vis vest)
**For:** Indian manufacturing companies that buy insurance for their own assets, stock and products. Not for the general public, not for insurers or brokers. Insurers, surveyors and brokers never log in.
**Spec version:** 1.0 · 18 Dec 2026

---

## 0. How Claude Code must run this spec

This document is the whole job. Build, test and deploy the entire system in one continuous run, stage by stage, without stopping to ask questions unless a required input in section 1 is missing.

**Run protocol**

1. Create a new Git repository `insure-it` (or use the empty repo you are started in). Work on branch `build/v1`. Commit at the end of every stage with message `STAGE-<n>: <title>`.
2. Create `PROGRESS.md` at the repo root on first start. It lists every stage ID from section 15 with a checkbox. Tick a stage only when its tests pass and its done criteria are met. If the run is interrupted and restarted, read `PROGRESS.md` and continue from the first unticked stage. Every stage must be safe to re-run.
3. Never move to the next stage while the current stage's tests fail. Fix, re-run, then continue.
4. Never weaken a security rule, RLS policy or test to make a test pass. If a rule truly cannot be met, record it in `DECISIONS.md` with the reason and continue.
5. Never run ad-hoc SQL against any shared or deployed database. Every schema change is an Alembic migration in the repo.
6. Where this spec is silent, choose the simplest option that keeps all rules in sections 3–5, and record the choice in `DECISIONS.md`.
7. At the end, write `FINAL_REPORT.md`: what was built, test results with counts, scan results, deployed URLs, anything not done and why.

---

## 1. Inputs required before the deploy stage

Everything up to and including STAGE-14 runs locally with no outside inputs. The deploy stage (STAGE-15) needs the following in `infra/terraform.tfvars` and the shell environment. If any are missing when STAGE-15 starts, finish all other stages, write `FINAL_REPORT.md` listing exactly what is missing, and stop.

| Input | Used for |
|---|---|
| AWS credentials (profile or env vars) for the target account | Terraform and deployment |
| `root_domain` (e.g. `insure-it.<your-domain>`) and Route 53 hosted zone ID | App URL, API URL, mail domain |
| `mail_domain` for claim addresses (e.g. `claims.<root_domain>`) | Per-claim email addresses |
| `alert_email` | CloudWatch alarms |
| `platform_admin_email` | Seed the first Platform Admin |
| Google OAuth client ID/secret (optional) | Google Workspace mail connection |
| Microsoft Entra app client ID/secret (optional) | Microsoft 365 mail connection |

Optional inputs left empty switch their feature off (shown as "Not configured" in the UI), never break the build.

---

## 2. Technology stack (fixed)

| Layer | Choice |
|---|---|
| Front end | React 18 + TypeScript (strict) + Vite, React Router, TanStack Query, Tailwind CSS with design tokens (section 11), react-hook-form + zod |
| Back end | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0 (async), Alembic |
| Database | PostgreSQL 16 with Row-Level Security on every tenant table |
| Background jobs | Worker process consuming AWS SQS (local: ElasticMQ); scheduled jobs via EventBridge Scheduler (local: APScheduler in worker) |
| Files | AWS S3 private bucket, SSE-KMS (local: MinIO) |
| Virus scan | ClamAV container (clamd) called by the worker |
| PDF | WeasyPrint rendering fixed Jinja2 templates (autoescape on) |
| Excel/CSV read | openpyxl (`read_only=True, data_only=True`), csv module; `.xlsm` and macros rejected |
| Email | Amazon SES (ap-south-1) for sending; inbound per section 8.4; optional Google Workspace (Gmail API), Microsoft 365 (Graph API), SMTP/IMAP |
| Secrets | AWS Secrets Manager; encryption keys in AWS KMS |
| Hosting | AWS **ap-south-1 (Mumbai) only** for all data: ECS Fargate (api, worker, clamav), RDS PostgreSQL (encrypted), S3, SQS, SES, Secrets Manager, KMS, CloudWatch. SPA served from S3 + CloudFront (static files only, no data). |
| IaC | Terraform ≥ 1.6 |
| Local dev | `docker compose up` brings up postgres, minio, elasticmq, clamav, mailpit, api, worker, web |

**Data residency rule:** no customer data, file, log or backup leaves ap-south-1. The only global components are CloudFront (serves the static SPA only) and its ACM certificate (must be in us-east-1; holds no data). Record this in `DECISIONS.md`.

---

## 3. Coding standards (enforced in CI and locally)

- **Python:** ruff (lint + format), mypy `--strict`, bandit, pip-audit. No `Any` in public signatures. Every endpoint has a Pydantic request and response model.
- **TypeScript:** `strict: true`, `noUncheckedIndexedAccess: true`, ESLint (typescript-eslint strict, react-hooks, jsx-a11y), Prettier, `npm audit --audit-level=high`.
- **Repo-wide:** gitleaks secret scan, pre-commit hooks running all of the above, Conventional Commits.
- **Lean code:** no unused dependencies, no dead code, no duplicated business rules across front and back end. Business rules live in the back end; the front end only mirrors validation for UX.
- **Structure:**
  ```
  /api      FastAPI app (app/core, app/modules/<module>/{models,schemas,service,router}.py, app/jobs)
  /web      React app (src/app, src/modules/<module>, src/components, src/theme)
  /infra    Terraform
  /tests    e2e (Playwright), security (ZAP config)
  /docs     generated OpenAPI, ERD, runbook
  ```
- **CI (GitHub Actions):** lint → type-check → unit → API + RLS tests → e2e → security scans → build images → Trivy image scan → tfsec + checkov on Terraform. Any failure blocks merge.
- **OWASP ASVS Level 2:** create `docs/asvs-l2.md` mapping each applicable requirement to the code, config or test that satisfies it.

---

## 4. Security rules (must all hold)

### 4.1 Authentication (carried over from AVY Engage)
- Passwords: argon2id; complexity rules enforced; 90-day forced rotation; no account lockout, but per-IP and per-account rate limiting with exponential backoff.
- **Multi-factor sign-in is compulsory for every user**: TOTP (authenticator app) set up at first sign-in; 10 single-use recovery codes, stored hashed.
- Access token (JWT, 15 minutes) in memory only; refresh token in an `HttpOnly; Secure; SameSite=Strict` cookie, rotated on every use, stored hashed, revocable.
- On every refresh, check: user active, company subscription active, company not paused by group, group active. Any failure ends the session.
- Failed sign-in records (IP, time, account) kept 60 days.
- Invite links: single use, expire in 72 hours.
- User name, email and phone editable until first sign-in, then locked (Admin can correct through an audited action).
- **Allowed email-domain list** per company: company users must use a listed domain; an empty list blocks adding users; generic domains (gmail.com, yahoo.com, outlook.com, hotmail.com, rediffmail.com and similar) always blocked for internal users.

### 4.2 Sign-in page
- One sign-in page with a **"Sign in as" dropdown: Company (default), Group, Platform**.
  - Company: fields Company alias, Email, Password.
  - Group: fields Group alias, Email, Password.
  - Platform: fields Email, Password.
- Alias: uppercase, letters and digits only, max 10 characters, immutable once set. The alias field auto-uppercases as the user types.
- Password field has an **eye icon button** to show or hide the text (`aria-label` "Show password" / "Hide password", `aria-pressed`).
- After password: TOTP step (6-digit input, "Use a recovery code" link).
- Error messages never reveal whether the alias, email or password was wrong ("Sign-in details are not correct").
- Shows the Insure-IT logo, Professor Sure and a light/dark toggle.

### 4.3 Authorisation and soft delete
- Role-based permissions from a fixed catalogue (section 6.2), enforced in the API **and** by RLS.
- Segregation of duties: the person who prepares a claim submission can never approve it (checked on the real user ID).
- **Soft delete only** for all business records (`deleted_at`, `deleted_by`); restore by the superseding admin tier. No hard deletes except the anonymisation job (section 5).
- **Admins and transactions:** unlike Engage, the Group Admin may view **and edit** policies and claims of its companies, because Insure-IT serves a different purpose. The Company Admin may also create and edit policies. Platform Admin never edits company data except during a read-and-edit support grant.

### 4.4 Row-Level Security (the core control)
- Every tenant table has `group_id` and `company_id` (and `plant_id` where relevant), `ENABLE` and `FORCE ROW LEVEL SECURITY`.
- The API connects as role `app_user` (no superuser, no `BYPASSRLS`, not the table owner). Migrations run as `app_owner`. Workers run as `app_worker` with RLS and a job-specific context.
- Per request, inside a transaction, the API sets `SET LOCAL app.user_id`, `app.tier` (`platform` | `group` | `company`), `app.group_id`, `app.company_id`, `app.plant_ids` (array, only for plant-scoped roles), `app.request_id`.
- Policies use SQL helper functions (`STABLE`, `SECURITY DEFINER`, fixed `search_path`):
  - `fn_can_read_company(company_id)`: true if tier=company and same company; or tier=group and company belongs to that group; or tier=platform **and** an active, unexpired, unrevoked support grant exists for that company (or its group).
  - `fn_can_write_company(company_id)`: as above, but platform only with a grant whose mode is `read_write`.
  - `fn_plant_allowed(plant_id)`: true if the user has no plant restriction or the plant is in `app.plant_ids`.
- Shared tables (`policy_types`, `insurers`, `timeline_defaults`, `document_categories`, `letter_templates`, `consent_notices`, `retention_rules`, approved `template_versions`) are readable by all signed-in users; writable only by tier=platform. Template submissions are readable by the submitting company and by platform only; the uploading company is **never** exposed to other companies.
- **Files follow RLS:** S3 keys are `g/<group_id>/c/<company_id>/<entity>/<uuid>`. The bucket blocks all public access. Downloads only via pre-signed GET URLs (5-minute expiry) issued after a database read of the file row under RLS. Uploads only via pre-signed PUT to a quarantine prefix, then moved after virus scan.
- **Mandatory test suite** `tests/rls/`: for every tenant table and every file route, create two groups with two companies each, and assert that each tier cannot read, insert, update or delete the other tenant's rows; plant reporters cannot see other plants; platform sees nothing without a grant, read-only with a read grant, cannot write with a read grant, can write with a read-write grant, and loses access the second the grant expires or is revoked. Any success where failure is expected fails the build.

### 4.5 Files, PDFs and links
- Allowed upload types: PDF, PNG, JPG, HEIC, DOCX, XLSX, CSV, EML, MSG. Max 25 MB per file (photos 10 MB). Type verified by magic bytes, not extension.
- Every upload is virus-scanned by ClamAV before it becomes available; infected files are deleted and the event audited.
- Excel read with values only (no formulas evaluated, no macros); formula injection characters (`= + - @`) at cell start are neutralised on any CSV/Excel **export**.
- PDFs are generated only from fixed server templates with autoescaped data; never from user-supplied HTML.
- Secure document links to outsiders: random 32-byte token, expiry up to 7 days, locked to the recipient email with a 6-digit one-time code sent to that email, max 5 code attempts, every download logged.
- Surveyor upload link: same protections, upload-only, scoped to one claim, max 7 days.

### 4.6 Platform hardening
- HTTPS only, HSTS, strict Content-Security-Policy (no inline scripts), `X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors 'none'`.
- CORS: only the app origin.
- AWS WAF managed rule sets on the ALB; rate limits on auth and public link endpoints.
- No secrets in code, env files committed, or logs. Logs never contain personal data, tokens or file contents.
- RDS: encrypted, automated backups 35 days, deletion protection on. S3: versioning, SSE-KMS.

### 4.7 Audit log
- Every create, update, delete, restore, sign-in, failed sign-in, export, download, email send, consent event and support-grant event writes to `audit_log` (actor, tier, acting-as-support flag, action, entity type and ID, before and after JSON with personal fields masked, IP, request ID, timestamp).
- Audit visibility follows tiers: a viewer sees actions by their own tier and below, within their scope. Export to Excel is audited.

### 4.8 Support access grants
- Granted by a Group Admin (for any company in its group, or the whole group) or a Company Admin (own company). Fields: mode (`read_only` | `read_write`), end date-time (max **30 days** ahead), reason (required).
- Ends automatically; can be revoked early by any admin in scope. Platform users see a banner "Support session: <company> · <mode> · ends <time>" and every action is audited as support.

---

## 5. Data protection (DPDP Act)

- **Encryption in the database:** personal fields (user name, email, phone; claim contact name, email, phone; incident reporter free text where it names people) are encrypted at column level using envelope encryption: a data key per company from AWS KMS (local: a dev key), AES-256-GCM, stored as `bytea`. Email lookups use a keyed HMAC column for equality search. RDS storage encryption is also on.
- **Consent on save:** any create or change of a record holding personal data (users, claim contacts, surveyor details) requires a consent checkbox in the form. The API rejects the save without `consent: {notice_version, purpose}`. A `consent_records` row stores person, purpose, notice version, given_by, given_at, the record changed.
- **Consent withdrawal:** from the user's own "My privacy" page, or by the Company Admin on someone's behalf. On withdrawal: record the event; stop processing for that purpose; for the "run insurance claims" purpose, anonymise the person's name, email and phone (replace with "Former user <short id>"), close their sign-in, notify the Company Admin to reassign open tasks; **keep claim and policy history** for the insurer and legal retention.
- **Retention:** `retention_rules` table (platform-managed) per record type with years and end action (`anonymise` | `delete`). A daily job applies them. Default values are configuration, entered by the Platform Admin; seed them as **unset** and show a Platform warning until set.
- **Minimal data:** name, email and phone exist only in `users` and `claim_contacts`; every other table refers to IDs.

---

## 6. Tenancy, tiers and roles

### 6.1 Tiers
| Tier | Created by | Scope | Can |
|---|---|---|---|
| Platform Admin (AVY) | Seeded from `platform_admin_email`; can add more platform users | All groups, subscriptions, shared libraries; company data only during a support grant | Create groups and Group Admins; activate, renew and end subscriptions (default 1 year); approve template versions; manage insurers, policy types, letter templates, consent notices, retention rules |
| Group Admin | Platform Admin | All companies in its group | Create companies and Company Admins; view and edit policies and claims of its companies; pause/unpause a company (reason required, applies from next sign-in); request subscription activation; grant support access; group dashboard |
| Company Admin | Platform or Group Admin | Own company | Plants, storage locations, users, roles, allowed email domains, policies, data uploads, email connection, support grants; company dashboard |
| Company users | Company Admin | Own company, plants as assigned | As their roles allow |

At least one active admin must remain at each tier; the last admin cannot be removed or deactivated.

### 6.2 Permission catalogue (fixed) and starting roles
Company Admins build roles by ticking permissions. Seed four starting roles per company:

| Permission | Insurance coordinator | Plant reporter | Finance | Management |
|---|---|---|---|---|
| policies.view | ✓ | ✓ | ✓ | ✓ |
| policies.edit | ✓ | | | |
| premiums.record | | | ✓ | |
| documents.upload | ✓ | | ✓ | |
| incidents.report (own plants) | ✓ | ✓ | | |
| incidents.review | ✓ | | | ✓ |
| claims.work (queries, documents, status) | ✓ | | | |
| claims.email (send to insurer/surveyor) | ✓ | | | |
| claims.approve_submission | | | | ✓ |
| claims.confirm_settlement | | | ✓ | |
| data.upload (ERP files) | | | ✓ | |
| reports.view (dashboards, folio register) | ✓ | | ✓ | ✓ |

A user can hold several roles. Plant reporters are limited to assigned plants (RLS).

---

## 7. Data model

All tables: `id uuid pk`, `created_at`, `created_by`, `updated_at`, `updated_by`, `deleted_at`, `deleted_by` (soft delete) unless noted. Tenant tables also carry `group_id`, `company_id`. (P) = platform-managed shared table. Use `numeric(18,2)` for money (INR), `date` for dates, `timestamptz` for times. Create the ERD in `docs/erd.md`.

### 7.1 Tenancy and access
- `groups`: name, alias (unique, ≤10, A-Z0-9, immutable), status.
- `companies`: group_id, name, alias (unique, immutable), erp_type, paused (bool), pause_reason, paused_by, paused_at.
- `subscriptions`: company_id, status (`requested` | `active` | `ended`), starts_on, ends_on (default +1 year), requested_by, approved_by.
- `plants`: company_id, erp_plant_code, name, address. `storage_locations`: plant_id, erp_code, name.
- `users`: tier, group_id (nullable for platform), company_id (nullable), name_enc, email_enc, email_hmac (unique per scope), phone_enc, password_hash, totp_secret_enc, mfa_enabled, status (`invited` | `active` | `inactive` | `anonymised`), first_signin_at, password_changed_at.
- `recovery_codes`, `refresh_tokens` (hashed, family id, revoked_at), `failed_signins`, `invites` (token hash, expires_at, used_at).
- `allowed_email_domains`: company_id, domain.
- `permissions` (P, fixed catalogue), `roles` (company), `role_permissions`, `user_roles`, `user_plants`.
- `support_grants`: scope (`group` | `company`), group_id, company_id (nullable for group scope), mode, starts_at, ends_at (≤ +30 days), reason, granted_by, revoked_at, revoked_by.
- `audit_log` (append-only; no update/delete grants even for app_owner at runtime).
- `notifications`: user_id, type, title, body, link, read_at.
- `user_preferences`: user_id, theme (`system` | `light` | `dark`), email_notifications (bool).

### 7.2 Policy register
- `policy_types` (P): code, name, erp_feeds (array), register_only (bool). Seed phase-1 linked types: Fire and allied perils (feeds: org, assets, inventory), Stock floater / declaration (org, inventory), Goods in process (inventory). Seed register-only types: Workmen's compensation, Group health, Directors and officers, Cyber, Product liability, Marine cargo, Machinery breakdown, Loss of profits (the last three become linked in phase 2).
- `insurers` (P): name, irdai_reg_no, default_claims_email.
- `timeline_defaults` (P): policy_type_id, insurer_id, intimation_days, document_days, survey_days.
- `policies`: policy_no, policy_type_id, insurer_id, broker, period_from, period_to, renewal_date, sum_insured, deductible, premium_total, premium_frequency (`annual` | `half_yearly` | `quarterly` | `monthly`), intimation_days, document_days, survey_days (final values, admin-entered, prefilled from timeline_defaults), coordinator_user_id, insurer_claims_email, status.
- `policy_coverage`: policy_id, plant_id, storage_location_id (nullable), asset_class (nullable), basis (`asset` | `stock`), sum_insured.
- `premium_instalments`: policy_id, instalment_no, due_date, amount, paid_on, payment_ref, receipt_document_id. Generated from frequency; editable.

### 7.3 ERP data (file upload now; API connectors later)
- `erp_connections`: company_id, feed (`org` | `assets` | `inventory`), plant scope (nullable = all), source (`upload` | `api`), schedule. **Only `upload` is implemented in this build.** Implement a `FeedSource` interface (`fetch(feed, as_on) -> rows`) with the `UploadSource` implementation and a documented `SapApiSource` stub raising `NotImplemented`, so API connectors plug in later without changing callers.
- `upload_templates` (P): feed, version, columns (JSON: name, type, required), sample file.
- `column_mappings`: company_id, feed, source_column, portal_field.
- `sync_runs`: company_id, feed, source, file_document_id, uploaded_by, as_on_date, rows_total, rows_loaded, status (`validating` | `rejected` | `loaded`), errors (JSON row list).
- `assets`: plant_id, erp_asset_no, asset_class, description, acquisition_value, book_value, as_on_date, sync_run_id.
- `stock_valuations`: plant_id, storage_location_id, category (`RM` | `WIP` | `FG`), material (nullable), quantity, value, as_on_date, sync_run_id.
- `incident_snapshots`: incident_id, feed, as_on_date, source_sync_run_id, data (JSON frozen copy), fresh_upload_requested (bool), fresh_upload_received_at.

### 7.4 Template library
- `checklist_items` (P): policy_type_id, insurer_id (null = master), document_name, mandatory, claim_stage.
- `templates` (P): checklist_item_id, insurer_id, current_version_id.
- `template_versions`: template_id, version_no, file_document_id, submitted_by_company_id (never exposed to other companies), status (`pending` | `approved` | `rejected` | `archived`), review_note, reviewed_by, reviewed_at.
- `company_checklist_overrides`: company_id, policy_id, checklist_item_id, required (bool), note.

### 7.5 Incidents and claims
- `incidents`: incident_no (`INC-YYYY-NNN` per company), plant_id, storage_location_id, occurred_at, type (`fire` | `water` | `theft` | `collapse` | `other`), description_enc, reported_by, status (`reported` | `under_review` | `claim_opened` | `closed_no_claim`), close_reason.
- `incident_photos` → documents.
- `incident_policies`: incident_id, policy_id, source (`suggested` | `confirmed`).
- `claims`: claim_no (`CLM-YYYY-NNN`), incident_id, policy_id, insurer_claim_no, email_token (random, unique), stage (`reported` | `insurer_notified` | `survey` | `documents` | `assessment` | `settlement` | `closed`), side (`with_us` | `with_insurer` | `none`, derived from open queries), amount_claimed, amount_assessed, amount_settled, submission_prepared_by, submission_approved_by, submission_approved_at.
- `claim_contacts`: claim_id, role (`insurer` | `surveyor` | `broker`), name_enc, email_enc, phone_enc.
- `claim_status_history`: claim_id, from_stage, to_stage, changed_by, changed_at, note.
- `claim_deadlines`: claim_id, type (`intimation` | `documents` | `survey`), due_at (incident time + policy days), met_at, reminder_level.
- `claim_documents`: claim_id, checklist_item_id (nullable), document_id, version.
- `queries`: claim_id, query_no (`Q1…`), raised_by_party (`insurer` | `surveyor`), raised_on, description, due_on, owner_user_id, status (`open` | `closed`), closed_on, days_with_us, days_with_insurer (computed).
- `query_documents`: query_id, claim_document_id.
- `settlements`: claim_id, amount, date, payment_ref, confirmed_by (manual now; ERP matching in phase 2).

### 7.6 Communication
- `email_connections`: company_id, provider (`insure_it` | `google` | `microsoft365` | `smtp_imap`), sending_address, secret_ref (Secrets Manager ARN), status, connected_by, connected_at.
- `email_messages`: claim_id, query_id (nullable), direction (`in` | `out`), provider, from, to, cc, subject, body_text (stored in S3 object, encrypted), message_id, in_reply_to, sent_at/received_at, status.
- `secure_links`: token_hash, claim_id, purpose (`download` | `surveyor_upload`), document_ids, recipient_email_enc, expires_at, otp_hash, otp_attempts, revoked_at.
- `link_access_log`: secure_link_id, event, ip, at.

### 7.7 Documents, reminders, PDFs, privacy
- `document_categories` (P): attached_to (`policy` | `claim` | `company`), name, tracks_expiry. Seed: Policy — Schedule and wording, Endorsements, Premium receipts, Renewal notice; Claim — Claim form, Surveyor reports, Insurer letters, Photos, Supporting invoices, Settlement letter; Company — Fire NOC, Factory licence, Pollution consent, Valuation reports, Other statutory certificates.
- `documents`: owner type and ID, category_id, s3_key, file_name, mime, size, sha256, scan_status (`pending` | `clean` | `infected`), version, expiry_date, uploaded_by.
- `reminders`: type (`renewal` | `premium` | `document_expiry` | `claim_deadline` | `upload_due`), target type and ID, due_date, lead_days (60, 30, 15, 7 for renewal/premium/document expiry), channel (`email` | `in_app`), sent_at, done_at. Repeat on schedule until `done_at` is set.
- `letter_templates` (P): type (`intimation_of_loss` | `claim_cover_letter` | `stock_declaration` | `endorsement_request` | `folio_register`), version, Jinja2 source.
- `generated_pdfs`: type, entity type and ID, filters (JSON), generated_by, document_id.
- `consent_notices` (P): version, purpose, text, effective_from.
- `consent_records`: person type and ID, purpose, notice_version, given_by, given_at, record_type, record_id, withdrawn_at, withdrawn_by, withdrawal_reason.
- `retention_rules` (P): record_type, years, end_action.

---

## 8. Functional modules

### 8.1 Data uploads (Data sources)
- Per feed and plant scope, show source, last update, as-on date, records, status (`Synced` < 35 days old; `Stale · N days` otherwise).
- Upload flow: choose file → map columns (prefill saved mapping; save on success) → validate → load. Validation: required columns, data types, unknown plant/storage location codes, missing values, duplicates (same item + location). **Nothing loads unless every row is valid.** Row-level error report downloadable as Excel.
- Template download for each feed (blank) and "download current data" in the same layout. Uploading an outdated template version is blocked with a prompt to download the new one.
- Monthly upload reminder (default the 3rd) to users with `data.upload`, escalating to Company Admin after 5 days.

### 8.2 Policy register and coverage check
- List with filters (type, insurer, plant, status); policy detail with summary cards, premium schedule, reminders, documents by category, claims on the policy, PDF actions.
- Create/edit: policy type dropdown drives which feeds apply and which checklist is used; timelines prefilled from `timeline_defaults`, admin enters final values; coverage lines mapped to plants/storage locations/asset classes; premium frequency generates instalments.
- **Coverage check:** for each coverage line, compare sum insured with current value (assets book value for `asset` basis, stock value for `stock` basis, latest as-on data). Status: Under-insured (value > sum insured), Near limit (value ≥ 90% of sum insured), Adequate, Over-insured (sum insured > 125% of value). Show data freshness beside every figure.

### 8.3 Incidents and claims
- **Report incident** (mobile-first page, works at 360 px): plant (only assigned plants), location, date-time, type, description, photos (camera capture). On submit: suggest active policies whose coverage includes that plant/location; create snapshot from the latest data on or before the incident date; if that data is older than 7 days, request a fresh as-on-date upload and remind until received; notify coordinator and plant head; create intimation deadline.
- **Review:** coordinator or Management decides "Open claim" (choose policy, creates claim) or "Close without claim" (reason).
- **Claim workspace:** stage tracker; three deadline cards; "time on each side" counter; queries log (log, assign owner, due date, attach documents, close by sending); document checklist from master + insurer override + company override, with template download and upload per item; SAP snapshot card; letters and forms (PDF); email composer and history; settlement entry (Finance confirms).
- Stage changes are audited in `claim_status_history`. Submission to insurer of the document pack requires `claims.approve_submission` by a different person than the preparer.
- **Mobile claim status page:** status, assigned query with progress, deadlines, latest activity, "Scan papers" (camera upload to the open query).

### 8.4 Email
- **Default (Insure-IT address):** each claim has `clm-<email_token>@<mail_domain>`. Sending via SES (ap-south-1) with SPF, DKIM, DMARC set up by Terraform. Display name = company name; coordinator in CC.
- **Inbound:** at STAGE-15, check whether SES email receiving is available in ap-south-1. If yes, use an SES receipt rule → S3 (ap-south-1) → SQS → worker parses and attaches to the claim by token (unknown tokens rejected). If no, do **not** use another region; set the default mode to send-only with replies going to the company's connected mailbox or to the coordinator, show "Replies: via connected mailbox" in Email settings, and record it in `DECISIONS.md`.
- **Connected mailbox (optional per company, Company Admin only):** Microsoft 365 (Graph, OAuth delegated, scopes limited to send and read mail), Google Workspace (Gmail API, OAuth), or SMTP/IMAP (credentials to Secrets Manager, never shown again). Send claim mail from the company domain; read replies only from threads started by Insure-IT (match by Message-ID / In-Reply-To / claim token in subject). "Send test" and "Disconnect" actions. Tokens refreshed by the worker; failures notify the Company Admin.
- Every sent and received message is stored on the claim. Attachments over 10 MB, or any total over 20 MB, go as a secure link (section 4.5).

### 8.5 Template library
- Company view: approved templates (filter by insurer and policy type), "Upload newer version", own submissions with status.
- Platform view: approval queue with automated checks (file type, scan clean, PDF/DOCX text scanned for personal-data patterns such as emails, phone numbers, PAN and GSTIN, flagged "Needs manual check"), approve/reject with note. Approval makes it current, archives the previous version, and notifies every company whose policies use that insurer and type.

### 8.6 Documents, reminders, notifications
- Document vault on policies, claims and company profile, by category; versioning; expiry dates for company documents.
- Reminder engine (daily job): renewal, premium instalment and document expiry at 60, 30, 15 and 7 days before; claim deadlines at 50% and 80% of the window and on the due day; repeats until done. Sent by email (if the user allows) and in-app.
- **Notifications (in-app):** bell icon with unread count in the top bar on every page; dropdown list; mark read / mark all read; links to the record; poll every 60 seconds (no websockets needed). Email notifications toggle on the user's profile.

### 8.7 PDFs
- Claim templates (blank download; pre-filled where the template has mapped fields).
- Letters on the company's logo: intimation of loss, claim cover letter (lists enclosed documents), stock declaration (values from latest upload), endorsement request (coverage gap figures).
- Insurance folio register: per company, filter by plant, policy and period; sections selectable: premiums paid and due, claims and settlements, endorsements and changes, renewal history.
- Every PDF generated is stored as a document and audited.

### 8.8 Dashboards
- **Company:** KPI cards (active policies, total sum insured vs current value, open claims, deadlines in 7 days), Professor Sure tip (highest-priority item), coverage check by plant, open claims, upcoming deadlines.
- **Group:** company switcher, KPIs, companies table (plants, policies, sum insured, coverage gaps, open claims, renewals in 60 days, data freshness), company access (pause), support grants across the group.
- **Platform:** groups and subscriptions (ending in 30 days highlighted), template approval queue, active support grants, retention-rules-unset warning. No company business data.

### 8.9 Users, access and privacy screens
- Users and access with tabs: Users, Roles (permission grid), Support access, Audit log, Email, Privacy and consent.
- Edit user shows the consent box; Save disabled until ticked when personal fields change.
- My privacy: consents list, withdraw (confirmation panel explaining anonymisation and that claim history stays), consent history.

---

## 9. UI shell (on every signed-in page)
- Left navigation (dark), collapsible to icons; on phones becomes a top bar with a menu.
- Top bar: tier and scope (e.g. "Group A › Company A", with company switcher for Group Admins), **notification bell**, **light/dark mode toggle**, user menu (My profile, My privacy, Sign out).
- **Theme:** `system` by default (follows `prefers-color-scheme`), user can pick Light or Dark; saved in `user_preferences` and applied before first paint (no flash). Every colour comes from tokens with light and dark values; all text meets WCAG AA contrast in both modes.
- Support-session banner for Platform users inside a grant.
- Professor Sure appears on sign-in, empty states ("No open claims. Nice and safe!"), success confirmations and the dashboard tip.
- Accessibility: WCAG 2.1 AA, keyboard navigation everywhere, visible focus, labelled inputs, touch targets ≥ 44 px, `prefers-reduced-motion` respected.
- Formatting: Indian number grouping (`1,20,00,00,000`), `₹` with Cr/L short forms on cards, dates `18 Dec 2026`, times in IST.

---

## 10. API conventions
- REST under `/api/v1`, JSON, cursor pagination, ISO dates, RFC 7807 error bodies.
- Every mutating endpoint: permission check, RLS-scoped transaction, audit write, idempotency key header supported.
- OpenAPI generated to `docs/openapi.json`; the front end uses types generated from it.
- Health: `/healthz` (liveness), `/readyz` (DB, S3, SQS reachable).

---

## 11. Design tokens and brand

| Token | Light | Dark |
|---|---|---|
| brand (Insure teal) | #0E6B6B | #3FB5AA |
| nav background (Night) | #0F1A24 | #0B131B |
| page background (Ground) | #F4F5F7 | #12181F |
| surface | #FFFFFF | #1A222B |
| border | #E5E7EB | #2A3440 |
| text | #111827 | #E6E8EB |
| text muted | #4B5563 | #A3ACB8 |
| accent amber (hard hat) | #F5B800 | #F5B800 |
| hi-vis orange | #F97316 | #FB8A3C |
| success bg / text | #DCFAE6 / #067647 | #0F3A26 / #6CE3A0 |
| warning bg / text | #FEF0C7 / #93370D | #3D2A08 / #F8C164 |
| danger bg / text | #FEE4E2 / #B42318 | #3F1513 / #F59A92 |
| info bg / text | #E0F2FE / #075985 | #0C2E44 / #7CC8F2 |

Font: Inter (self-hosted, no external font requests). Radius 8 px (controls), 12 px (cards). Spacing scale 4 px.

### 11.1 Logo mark (save as `web/public/brand/insureit-mark.svg`)
```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="Insure-IT">
<rect width="64" height="64" rx="14" fill="#0E6B6B"/>
<path d="M14 30 Q15 12 32 11 Q49 12 50 30 Z" fill="#F5B800"/>
<rect x="10" y="28" width="44" height="6" rx="3" fill="#E0A200"/>
<circle cx="24" cy="42" r="9" fill="#FFFFFF"/><circle cx="40" cy="42" r="9" fill="#FFFFFF"/>
<circle cx="25.5" cy="43" r="4.5" fill="#1F2937"/><circle cx="38.5" cy="43" r="4.5" fill="#1F2937"/>
<circle cx="24" cy="42" r="10.5" fill="none" stroke="#1F2937" stroke-width="2.2"/>
<circle cx="40" cy="42" r="10.5" fill="none" stroke="#1F2937" stroke-width="2.2"/>
<path d="M32 49 L29 53 Q32 57 35 53 Z" fill="#F2A20C"/>
</svg>
```

### 11.2 Professor Sure (save as `web/public/brand/professor-sure.svg`)
```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 480" role="img" aria-label="Professor Sure, the Insure-IT owl">
<ellipse cx="200" cy="462" rx="120" ry="12" fill="#0F1A24" opacity="0.15"/>
<path d="M95 196 L58 150 L126 182 Z" fill="#6E4A2E"/><path d="M305 196 L342 150 L274 182 Z" fill="#6E4A2E"/>
<ellipse cx="200" cy="300" rx="122" ry="150" fill="#8B5E3C"/>
<ellipse cx="200" cy="345" rx="78" ry="92" fill="#F3DFC1"/>
<path d="M160 320 q10 12 20 0 M190 320 q10 12 20 0 M220 320 q10 12 20 0 M170 350 q10 12 20 0 M200 350 q10 12 20 0 M180 380 q10 12 20 0 M210 380 q10 12 20 0" fill="none" stroke="#D9B98F" stroke-width="4" stroke-linecap="round"/>
<path d="M84 300 Q70 380 104 432 L162 432 L160 318 Q120 296 84 300 Z" fill="#F97316"/>
<path d="M316 300 Q330 380 296 432 L238 432 L240 318 Q280 296 316 300 Z" fill="#F97316"/>
<path d="M80 372 L161 372 L161 388 L84 388 Z" fill="#E5E7EB"/><path d="M320 372 L239 372 L239 388 L316 388 Z" fill="#E5E7EB"/>
<rect x="108" y="330" width="34" height="22" rx="4" fill="#0E6B6B"/>
<path d="M118 341 l5 5 l10 -10" fill="none" stroke="#FFFFFF" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M88 300 Q34 330 52 398 Q78 372 98 344 Z" fill="#6E4A2E"/>
<rect x="252" y="326" width="76" height="96" rx="8" fill="#FFFFFF" stroke="#0E6B6B" stroke-width="5"/>
<rect x="274" y="318" width="32" height="14" rx="4" fill="#0E6B6B"/>
<path d="M266 352 l7 7 l12 -13 M292 354 h24 M266 378 l7 7 l12 -13 M292 380 h24 M266 404 l7 7 l12 -13 M292 406 h18" fill="none" stroke="#0E6B6B" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M314 300 Q356 336 334 392 Q312 376 296 350 Z" fill="#6E4A2E"/>
<rect x="138" y="428" width="56" height="30" rx="13" fill="#1F2937"/><rect x="206" y="428" width="56" height="30" rx="13" fill="#1F2937"/>
<rect x="138" y="446" width="56" height="8" rx="4" fill="#F5B800"/><rect x="206" y="446" width="56" height="8" rx="4" fill="#F5B800"/>
<circle cx="150" cy="236" r="60" fill="#E9C48F"/><circle cx="250" cy="236" r="60" fill="#E9C48F"/>
<circle cx="150" cy="236" r="40" fill="#FFFFFF"/><circle cx="250" cy="236" r="40" fill="#FFFFFF"/>
<circle cx="157" cy="241" r="20" fill="#1F2937"/><circle cx="243" cy="241" r="20" fill="#1F2937"/>
<circle cx="164" cy="232" r="7" fill="#FFFFFF"/><circle cx="250" cy="232" r="7" fill="#FFFFFF"/>
<circle cx="150" cy="236" r="46" fill="none" stroke="#1F2937" stroke-width="7"/>
<circle cx="250" cy="236" r="46" fill="none" stroke="#1F2937" stroke-width="7"/>
<path d="M194 230 Q200 220 206 230" fill="none" stroke="#1F2937" stroke-width="7" stroke-linecap="round"/>
<ellipse cx="112" cy="290" rx="15" ry="9" fill="#F4A6A6" opacity="0.7"/><ellipse cx="288" cy="290" rx="15" ry="9" fill="#F4A6A6" opacity="0.7"/>
<path d="M200 268 L184 288 Q200 312 216 288 Z" fill="#F2A20C"/>
<path d="M86 178 Q90 72 200 66 Q310 72 314 178 Z" fill="#F5B800"/>
<rect x="188" y="68" width="24" height="108" rx="10" fill="#FFCC33"/>
<rect x="68" y="166" width="264" height="24" rx="12" fill="#E0A200"/>
<path d="M200 104 L224 112 V130 Q224 146 200 154 Q176 146 176 130 V112 Z" fill="#0E6B6B"/>
<path d="M190 128 l7 7 l13 -14" fill="none" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
```

---

## 12. Screen list (build all)

Public: Sign in (with tier dropdown, eye icon, TOTP step), MFA setup, Forgot/reset password, Accept invite, Secure link (OTP + download), Surveyor upload page.
Company: Dashboard; Policies list; Policy detail; Create/edit policy; Incidents list; Report incident (mobile-first); Incident review; Claims list; Claim workspace; Mobile claim status; Template library; Data sources (feeds + upload flow); Users and access (Users, Roles grid, Support access, Audit log, Email, Privacy and consent); Edit user with consent; My profile; My privacy; Company documents.
Group: Group overview; Companies (create, pause/unpause, request subscription); Group admins; plus company screens through the switcher.
Platform: Platform overview; Groups and subscriptions; Template approvals; Support grants; Insurers; Policy types and timeline defaults; Checklist items; Letter templates; Consent notices; Retention rules; Platform users; Audit log.

Every list: search, filters, sort, pagination, Excel export (audited, formula-safe). Every form: inline validation, unsaved-changes guard. Every page: loading, empty (with Professor Sure) and error states.

---

## 13. Seed and demo data
- `make seed-demo` creates a sandbox group `DEMO` with companies `DEMOA`, `DEMOB`, users for every role, plants 1000/2000/3000, sample policies, uploads, incidents, a claim with three queries, so every screen shows data. Demo records are flagged `is_demo` and **never** created in production; production seeding creates only shared tables and the first Platform Admin.
- Shared table seeds: permissions catalogue, policy types, document categories, letter templates (the five types), consent notice v1 (text placeholder marked "To be approved by AVY legal" — Platform must publish before companies can save personal data), upload templates v1 for the three feeds. Insurers and timeline defaults are entered by the Platform Admin (seed none in production; demo seed adds "Insurer A" and "Insurer B").

---

## 14. Testing (all must pass in the single run)
- **Unit (pytest, vitest):** coverage ≥ 85% back end, ≥ 75% front end on business modules.
- **API tests:** every endpoint — success, validation error, permission denied, not found under RLS.
- **RLS suite** (section 4.4): mandatory, runs against real Postgres in Docker.
- **Auth tests:** MFA required, token expiry at 15 min, refresh rotation and reuse detection (reuse revokes the family), subscription pause/end blocks refresh, rate limits, invite expiry, last-admin protection, domain allow-list.
- **DPDP tests:** save without consent rejected; withdrawal anonymises and keeps claims; retention job applies rules; personal columns unreadable in a raw DB dump (encrypted).
- **File tests:** EICAR test file rejected; wrong magic bytes rejected; pre-signed URL for another tenant's file refused; expired secure link refused; OTP attempt limit.
- **E2E (Playwright, desktop 1440 and phone 390):** sign in as each tier (dropdown default = Company, eye icon toggles visibility, TOTP); upload inventory file with errors then corrected; create policy with quarterly premiums; coverage check shows under-insured; report incident on phone; open claim; log query; send email (Mailpit locally) with secure link; approve submission by a different user; generate all PDFs; toggle dark mode and reload (persists, no flash); notification bell shows new reminder; support grant read-only then expiry blocks access; consent withdrawal.
- **Accessibility:** axe-core on every page in both themes, zero serious or critical issues.
- **Security scans:** bandit, pip-audit, npm audit, gitleaks, Trivy (images), tfsec + checkov (Terraform) — zero high/critical; OWASP ZAP baseline against the local stack — zero high, mediums documented with fix or justification in `docs/security-findings.md`.
- **Performance smoke:** dashboard API p95 < 500 ms with 50,000 stock rows and 5,000 assets per company in the demo data.

---

## 15. Build stages (in order)

Each stage: implement → tests → done criteria → commit → tick in `PROGRESS.md`.

| ID | Stage | Done when |
|---|---|---|
| STAGE-1 | Repo, tooling, Docker Compose, CI skeleton, pre-commit | `docker compose up` healthy; CI green on empty app |
| STAGE-2 | Database base: roles, migrations, RLS helper functions, audit log, soft delete, encryption utilities | Migration up/down clean; RLS helper unit tests pass |
| STAGE-3 | Tenancy, users, auth (sign-in dropdown, alias, eye icon, MFA, tokens, invites, domains, pause, subscriptions) | Auth test suite passes; RLS suite for tenancy tables passes |
| STAGE-4 | UI shell: navigation, top bar, theme system (system/light/dark), notifications bell, Professor Sure, tokens, a11y base | Theme e2e passes; axe clean on shell |
| STAGE-5 | Roles and permission catalogue, user screens, consent on save, My privacy, withdrawal, retention job | DPDP tests pass |
| STAGE-6 | Support access grants (DB-enforced) and Platform tier screens | Grant RLS tests pass, including expiry |
| STAGE-7 | Documents, S3 pre-signed flow, ClamAV, file rules | File tests pass |
| STAGE-8 | Data uploads: templates, mapping, validation, sync runs, stale flags, `FeedSource` interface | Upload e2e passes |
| STAGE-9 | Policy register, premiums, coverage check, policy detail | Coverage check unit tests and policy e2e pass |
| STAGE-10 | Template library and Platform approval | Cross-tenant anonymity of submitter tested |
| STAGE-11 | Incidents (mobile), snapshots, review | Incident e2e on phone passes |
| STAGE-12 | Claims: stages, deadlines, queries, checklist, SoD approval, settlement, mobile status | Claim e2e passes |
| STAGE-13 | Email: Insure-IT address (local Mailpit), connected mailbox providers (mocked in tests), secure links, surveyor upload link | Email and link tests pass |
| STAGE-14 | PDFs, reminders engine, dashboards (company, group, platform), exports, full scans, performance smoke | Section 14 entirely green |
| STAGE-15 | Terraform (ap-south-1), deploy, SES domain setup, inbound check (section 8.4), smoke test on deployed URL, seed first Platform Admin | Deployed app reachable over HTTPS; smoke tests pass; `FINAL_REPORT.md` written |

---

## 16. AWS infrastructure (STAGE-15)
- VPC with private subnets for ECS and RDS, public subnets for ALB only; NAT gateway; VPC endpoints for S3, SQS, Secrets Manager, KMS, CloudWatch.
- ECS Fargate services: `api` (2 tasks), `worker` (1), `clamav` (1); images in ECR with scan-on-push.
- RDS PostgreSQL 16, encrypted (KMS), automated backups 35 days, deletion protection, Performance Insights; parameter group forcing SSL.
- S3: `files` (private, SSE-KMS, versioning, public access block, lifecycle for quarantine prefix 1 day), `web` (SPA, served only via CloudFront origin access control), `inbound-mail` (if SES receiving is available).
- SQS queues with DLQs; EventBridge Scheduler for daily reminders, retention, stale-data checks, token refresh.
- SES: domain identity, DKIM, SPF, DMARC (`p=quarantine`), configuration set with bounce/complaint handling.
- ALB with ACM certificate (ap-south-1) and AWS WAF (managed common, known bad inputs, SQLi, IP reputation, rate limit).
- CloudFront for the SPA with security headers policy; ACM certificate in us-east-1 for CloudFront only.
- CloudWatch: log groups (30-day retention, no personal data), alarms (5xx rate, DLQ depth, RDS CPU/storage, failed sign-in spikes) to `alert_email`.
- Terraform state in S3 (ap-south-1) with DynamoDB lock; `terraform plan` output saved to `docs/`.
- Deploy pipeline: build → push → run migrations as `app_owner` (one-off ECS task) → deploy services → smoke tests.

---

## 17. Out of scope for this build (designed for, not built)
- SAP (and other ERP) API connectors — the `FeedSource` interface and `erp_connections.source = api` are ready.
- Logistics, maintenance and financials feeds; marine, machinery breakdown and loss-of-profits as linked policy types.
- Automatic settlement matching against ERP payments.
- Integration with BEAM Safety (incident model keeps a nullable `beam_ref`).
- Insurer or broker logins.
