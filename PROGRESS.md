# Progress

Ticked = tests pass and every done criterion was met. `[~]` = built, but a criterion could not be verified in the build workspace (see DECISIONS.md).

- [ ] **STAGE-1** Repo, tooling, Docker Compose, CI skeleton, pre-commit
  - Done when: `docker compose up` healthy; CI green on empty app
- [ ] **STAGE-2** Database base: roles, migrations, RLS helper functions, audit log, soft delete, encryption utilities
  - Done when: Migration up/down clean; RLS helper unit tests pass
- [ ] **STAGE-3** Tenancy, users, auth (sign-in dropdown, alias, eye icon, MFA, tokens, invites, domains, pause, subscriptions)
  - Done when: Auth test suite passes; RLS suite for tenancy tables passes
- [ ] **STAGE-4** UI shell: navigation, top bar, theme system (system/light/dark), notifications bell, Professor Sure, tokens, a11y base
  - Done when: Theme e2e passes; axe clean on shell
- [ ] **STAGE-5** Roles and permission catalogue, user screens, consent on save, My privacy, withdrawal, retention job
  - Done when: DPDP tests pass
- [ ] **STAGE-6** Support access grants (DB-enforced) and Platform tier screens
  - Done when: Grant RLS tests pass, including expiry
- [ ] **STAGE-7** Documents, S3 pre-signed flow, ClamAV, file rules
  - Done when: File tests pass
- [ ] **STAGE-8** Data uploads: templates, mapping, validation, sync runs, stale flags, `FeedSource` interface
  - Done when: Upload e2e passes
- [ ] **STAGE-9** Policy register, premiums, coverage check, policy detail
  - Done when: Coverage check unit tests and policy e2e pass
- [ ] **STAGE-10** Template library and Platform approval
  - Done when: Cross-tenant anonymity of submitter tested
- [ ] **STAGE-11** Incidents (mobile), snapshots, review
  - Done when: Incident e2e on phone passes
- [ ] **STAGE-12** Claims: stages, deadlines, queries, checklist, SoD approval, settlement, mobile status
  - Done when: Claim e2e passes
- [ ] **STAGE-13** Email: Insure-IT address (local Mailpit), connected mailbox providers (mocked in tests), secure links, surveyor upload link
  - Done when: Email and link tests pass
- [ ] **STAGE-14** PDFs, reminders engine, dashboards (company, group, platform), exports, full scans, performance smoke
  - Done when: Section 14 entirely green
- [ ] **STAGE-15** Terraform (ap-south-1), deploy, SES domain setup, inbound check (section 8.4), smoke test on deployed URL, seed first Platform Admin
  - Done when: Deployed app reachable over HTTPS; smoke tests pass; `FINAL_REPORT.md` written
