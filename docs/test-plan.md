# Insure-IT test plan

Owner: Sneha Kulkarni, QA Lead (SDET). Source: build spec sections 4, 13, 14 and 15, and `docs/acceptance-criteria.md`. Version 0.1, 19 Dec 2026.

## 1. Rules

- Put the acceptance criterion ID (`AC-nn-nn`) in each test name. Section C of the criteria maps section 14 to IDs; this plan says how each is proven.
- A check that did not run is reported as **not run**, never as passed. Section 5 lists them.
- A failing test is reported to the owner of the code. It is not skipped, loosened or retried (Playwright runs with no retries).
- Test data is invented, uses `.example` addresses and is thrown away after the run.

## 2. Suites and commands

| Suite | Location | Command, from the repository root |
|---|---|---|
| Back-end unit, API and RLS | `api/tests/` | `cd api && ./scripts/dev_db.sh && PG_TEST_DB=insureit_<name> uv run pytest -q --cov=app --cov-fail-under=85` |
| RLS only | `api/tests/rls/` | As above with `uv run pytest -q tests/rls` |
| Front-end unit | `web/src/**/*.test.tsx` | `cd web && npm test` |
| Self-tests of the stand-ins | `tests/stack/` | `api/.venv/bin/python -m pytest tests/stack -q` |
| Browser, pages with a mocked API | `tests/e2e/specs/` | `tests/e2e/run-local.sh ui` |
| Browser, everything on the real API and database | `tests/e2e/specs/` | `tests/e2e/run-local.sh` |
| Browser, against Compose (as in CI) | `tests/e2e/specs/` | `make up`, then `cd tests/e2e && npm ci && npx playwright test` |
| Performance smoke | `tests/perf/` (to write) | Set with the suite in STAGE-14 |
| Security scans | CI and `make scan` | Section 4 |

Once per checkout, for the browser suite without Docker: `cd tests/e2e && npm ci --omit=dev`. This installs axe-core only.

**The local stack.** `api/.venv/bin/python tests/stack/run.py` starts S3 and SQS (moto), a mail sink, a clamd stand-in and a private, migrated PostgreSQL 16, and prints the app's settings. With `-- <command>` it runs one command against them and shuts down. `--random-ports` allows parallel runs. Health: `http://127.0.0.1:8025/readyz`. It is for tests only and refuses `INSUREIT_ENV=production`.

## 3. What proves each section 14 bullet

| Bullet | Proof | State on 19 Dec 2026 |
|---|---|---|
| Unit, 85% back end, 75% front end | Coverage thresholds that fail the run | Back-end threshold is in CI. Front end has none: `@vitest/coverage-v8` is not installed |
| API: each endpoint has success, validation, permission and not-found tests | A check over `docs/openapi.json` that fails on an endpoint with no test (AC-14-38) | Check to write |
| RLS suite | `api/tests/rls/` on real PostgreSQL as `app_user` and `app_worker`: every tier, plant scope and grant state. A catalogue check fails on any tenant table without ENABLE, FORCE and a policy (AC-14-39) | Built by Vikram; file routes follow in STAGE-7 |
| Auth | `api/tests/modules/test_auth.py` for tokens, reuse, expiry, limits and domains. `auth.live.spec.ts` for the browser path | Both exist |
| DPDP | API tests for consent, withdrawal and retention. For encryption, `pg_dump` is searched for known names, emails and phones (AC-05-20) | Dump search to confirm or write |
| Files: EICAR | Upload through the real worker; the stand-in reports EICAR; the object is gone, no URL is issued, the event is audited | STAGE-7 |
| Files: wrong magic bytes | A renamed executable and each other mismatch are refused | STAGE-7 |
| Files: another tenant's file | The API gives 404 and no URL, before S3 is involved | STAGE-7 |
| Files: expired secure link, code limit | API tests with a moved clock; 5 wrong codes lock the link | STAGE-13 |
| E2E: sign in as each tier | `auth-pages.spec.ts` (fields, alias, eye icon), `auth.live.spec.ts` (TOTP, each tier) | Runs |
| E2E: dark mode persists, no flash | Every early frame is sampled after a reload; the choice follows the account to a new browser | Runs |
| E2E: the other ten flows | `flows.live.spec.ts`, steps and pass conditions written | `test.fixme` until the screens exist |
| Accessibility | axe on every screen and state, both themes, both sizes; nothing excluded | Runs for sign-in, MFA, forgot, reset, invite and the shell. 40 screens wait |
| Security scans | Section 4 | Part |
| Performance smoke | 50,000 stock rows and 5,000 assets in one company, with 4 other companies loaded so that RLS has work. 200 dashboard requests after a warm-up, 10 at a time; fail if p95 is 500 ms or more. `EXPLAIN (ANALYZE, BUFFERS)` is kept with the result | STAGE-14 |

Also planned, from section 4: log hygiene (after a full browser run, search the API and worker logs for every test name, email, phone, token and password, AC-14-43), one audit row per state change, and audit rows that no application role can change.

## 4. Security scans

| Scan | Runs in this workspace | Notes |
|---|---|---|
| bandit, pip-audit, npm audit | Yes | Fail on high or critical |
| checkov on Terraform | Yes | Reads the files; needs no Terraform. Its 62 skips each need a written reason that Farhan accepts |
| gitleaks, tfsec, Trivy, OWASP ZAP | No | Section 5 |

## 5. What cannot run in this workspace

Report these as **not run** until CI or a machine with open network access has run them. The network policy blocks Docker registries, HashiCorp, ClamAV and GitHub release hosts (decision D-002).

| Check | What is therefore unproven |
|---|---|
| `docker compose up`, image builds | That the images build, start and work together. `docker compose config` does pass |
| Trivy on images | Vulnerabilities in base images and system packages |
| OWASP ZAP baseline | Dynamic scan of the running app |
| gitleaks, tfsec | Secrets in the Git history; tfsec's Terraform rules |
| `terraform validate`, `plan`, deploy, smoke test | That the AWS set-up is valid and reachable |
| Real ClamAV | Detection of anything except EICAR, signature updates, real scan times and its size limits |
| Real S3 | **Moto ignores the signature and expiry of pre-signed URLs.** Refusal after 5 minutes (AC-07-08), unsigned access (AC-07-10), bucket policies, public access block and KMS need MinIO or AWS. Here we can only check that the URL is issued for 300 seconds, for the right key |
| Real SQS, SES, KMS, Secrets Manager, WAF | Their limits, delivery, SPF, DKIM, DMARC, inbound mail and IAM rights |
| Google and Microsoft mailboxes | Mocks only, as the spec allows |
| HTTPS, HSTS and CloudFront headers | The browser suite runs on `http://localhost`. The CSP from `infra/docker/nginx.conf` is applied to the pages in a test |
| Safari, Firefox and real phones | Chromium only, with an emulated 390 px phone |

## 6. Entry and exit for each stage

- **Enter:** the stage's criteria are agreed and its fixme flows have steps.
- **Exit:** its criteria pass, its flows are no longer `fixme`, axe is clean on its screens, the RLS suite covers its tables, and all earlier suites are still green.
- **Severity:** a failure in tenant isolation, RLS, uploads, audit or log hygiene is SEV1 and fails the stage, whatever else passes.

Sneha Kulkarni, QA Lead (SDET)
