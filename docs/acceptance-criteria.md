# Insure-IT acceptance criteria, STAGE-3 to STAGE-14

Owner: Ananya Sharma, Product Owner. Source: `docs/INSURE-IT_BUILD_SPEC.md` v1.0. Draft, 18 Dec 2026.

## How to use this document

- **ID:** `AC-<stage>-<number>`. Put the ID in the test name or docstring.
- **Spec:** the section the criterion comes from.
- **Level:** Unit, API, RLS (real Postgres as `app_user` or `app_worker`) or E2E (Playwright).
- **Basis:** `Spec` means the rule is in the spec. `A-nn` means all or part of the expected result is an **assumption** listed in section A. Building to an assumption needs an entry in `DECISIONS.md`.

**Test fixtures**

| Name | Meaning |
|---|---|
| G1, G2 | Two groups. G1 owns companies C1A and C1B; G2 owns C2A and C2B |
| Plants | C1A has plants 1000, 2000, 3000. C1B also has a plant coded 1000 |
| Coordinator, Reporter, Finance, Manager | C1A users holding one seeded starting role each. Reporter is assigned plant 1000 only |
| Clock | 18 Dec 2026, 10:00 IST unless the criterion says otherwise |
| Money | INR, two decimals, Indian grouping. 1 Cr = 1,00,00,000 |

**Refusal codes used below (A-01):** 401 not signed in, 403 permission missing, 404 record hidden by RLS (wrong tenant, plant or no grant), 409 state conflict, 410 expired or revoked link, 422 invalid input, 429 rate limited. Bodies follow RFC 7807 (section 10).

**Standard RLS matrix (section 4.4).** Every criterion named "RLS matrix" runs all of these for each table listed:

1. A C1A user cannot select, insert, update or delete rows of C1B, C2A or C2B.
2. A G1 admin reaches C1A and C1B, and cannot reach C2A or C2B.
3. A plant-restricted user cannot reach rows of plants 2000 and 3000, where the table has a plant.
4. A platform user sees zero rows with no grant, can read but not write with a `read_only` grant, can write with a `read_write` grant, and sees zero rows once the grant expires or is revoked.

---

## STAGE-3: Tenancy, users, authentication

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-03-01 | 4.2 | Given the sign-in page, when it opens, then "Sign in as" shows Company and the fields are Company alias, Email, Password | E2E | Spec |
| AC-03-02 | 4.2 | When Group is chosen, then fields are Group alias, Email, Password; when Platform is chosen, then only Email and Password | E2E | Spec |
| AC-03-03 | 4.2 | When the user types `demoa` in the alias field, then it shows `DEMOA` | E2E | Spec |
| AC-03-04 | 4.2 | Given a typed password, when the eye icon is pressed, then the text shows, the label is "Hide password" and `aria-pressed=true`; pressing again hides it and the label is "Show password" | E2E | Spec |
| AC-03-05 | 4.2 | Given three attempts (wrong alias; wrong email; wrong password), then all three return the same status and "Sign-in details are not correct" | API | Spec |
| AC-03-06 | 4.1 | Given a correct alias, email and password, when submitted, then the reply asks for TOTP and contains no access or refresh token | API | Spec |
| AC-03-07 | 4.1 | Given a user at first sign-in, when the password is accepted, then TOTP setup is forced, 10 recovery codes are shown once, and only their hashes are stored | API | Spec |
| AC-03-08 | 4.1 | Given a password-only session (TOTP not done), when any business endpoint is called, then 401 | API | Spec |
| AC-03-09 | 4.1 | Given an unused recovery code, when used, then sign-in succeeds; when the same code is used again, then refused | API | Spec |
| AC-03-10 | 4.1 | Given a wrong 6-digit code, then refused. Given a TOTP code already accepted, when replayed inside its time step, then refused | API | A-02 |
| AC-03-11 | 4.1, 14 | Given an access token issued at 10:00:00, when used at 10:14:59, then accepted; at 10:15:01, then 401 | API | Spec |
| AC-03-12 | 4.1 | When a refresh token R1 is used, then a new R2 is issued in an `HttpOnly; Secure; SameSite=Strict` cookie, R1 stops working, and the database holds hashes only | API | Spec |
| AC-03-13 | 4.1, 14 | Given R1 was exchanged for R2, when R1 is used again, then the whole family is revoked and R2 is also refused | API | Spec |
| AC-03-14 | 4.1 | Given a signed-in user, when any one of these is true at refresh (user inactive, subscription ended, company paused, group inactive), then refresh is refused and the session ends; one test each | API | Spec |
| AC-03-15 | 4.1, 6.1 | Given a C1A user is signed in, when the G1 admin pauses C1A, then the current access token works until it expires (at most 15 minutes), the next refresh is refused and a new sign-in is refused; the G1 admin can still open C1A | API | A-03 |
| AC-03-16 | 6.1 | When a Group Admin pauses C1A without a reason, then 422 and C1A stays active; with a reason, `paused_by` and `paused_at` are saved and audited | API | Spec |
| AC-03-17 | 6.1 | Given C1A is paused, when the Group Admin unpauses it, then C1A users can sign in again | API | Spec |
| AC-03-18 | 6.1, 4.4 | When the G1 admin tries to pause C2A, then 404; when a C1A Company Admin tries to pause C1A, then 403 | API | Spec |
| AC-03-19 | 6.1, 7.1 | When a subscription is activated with `starts_on` 18 Dec 2026 and no end, then `ends_on` is 18 Dec 2027 | Unit | Spec |
| AC-03-20 | 4.1 | Given `ends_on` 18 Dec 2026, when a user refreshes on 18 Dec, then accepted; on 19 Dec 00:00:01 IST, then refused | API | A-04 |
| AC-03-21 | 6.1 | When a Group Admin requests a subscription, then status is `requested`; if the Group Admin tries to activate it, then 403; when the Platform Admin activates it, then status is `active` and `approved_by` is set | API | Spec |
| AC-03-22 | 4.1 | When the password `password` is set, then 422; when a password meeting the complexity rules is set, then accepted and stored as an argon2id hash | Unit | A-05 |
| AC-03-23 | 4.1 | Given today is 18 Dec 2026: a password changed on 20 Sep (89 days) signs in normally; one changed on 19 Sep (90 days) forces a change before any other page | API | Spec |
| AC-03-24 | 4.1 | Given 5 failed sign-ins on one account, when a 6th is tried, then 429 with `Retry-After`, and the wait doubles on each further failure; after the wait, the correct password works (no lockout). Repeat per IP across accounts | API | A-06 |
| AC-03-25 | 4.1 | When sign-in fails, then IP, time and account are recorded; given records 59 and 61 days old, when the cleanup runs, then only the 61-day record is removed | API | Spec |
| AC-03-26 | 4.1, 14 | Given an invite sent on 15 Dec at 10:00, when opened on 18 Dec at 09:59, then accepted; at 10:01, then refused as expired | API | Spec |
| AC-03-27 | 4.1 | Given an invite already used, when opened again, then refused and no second password can be set | API | Spec |
| AC-03-28 | 4.2 | Alias `ACMEPUNE01` (10 characters) is accepted; `ACMEPUNE012` (11), `ACME-01` and an empty alias give 422; an alias already in use gives 409 | API | Spec |
| AC-03-29 | 4.2 | Given a saved alias, when any tier tries to change it, then refused and the value is unchanged | API | Spec |
| AC-03-30 | 4.1 | Given C1A allows `acme.example`, when `a@acme.example` is added, then accepted; `a@other.example` and `a@mail.acme.example` give 422; `a@ACME.example` is accepted | API | A-07 |
| AC-03-31 | 4.1 | Given C1A has no allowed domains, when any user is added, then refused with a message to add a domain first | API | Spec |
| AC-03-32 | 4.1 | When `gmail.com`, `yahoo.com`, `outlook.com`, `hotmail.com` or `rediffmail.com` is added to the allowed list, or a user with that domain is added, then refused | API | Spec |
| AC-03-33 | 7.1 | Given `a@acme.example` exists in C1A, when added again in C1A, then 409; when added in C1B, then accepted as a separate user | API | Spec |
| AC-03-34 | 4.1 | Given a user who has never signed in, then name, email and phone can be edited; after first sign-in the user's own edit is refused, and a Company Admin correction succeeds and is audited | API | Spec |
| AC-03-35 | 6.1 | Given one active admin at a tier (company, group, platform in turn), when that admin is removed or deactivated, then 409; with two active admins, then it succeeds | API | Spec |
| AC-03-36 | 6.1 | When a Group Admin creates a company with its first Company Admin and allowed domain, then both are created in that group; when a Company Admin tries to create a company, then 403 | API | A-08 |
| AC-03-37 | 4.3 | When a record is deleted, then `deleted_at` and `deleted_by` are set, the row still exists and lists hide it. A record deleted by a company user is restored by the Company Admin, and one deleted by the Company Admin by the Group Admin; a company user's restore gives 403 | API | A-09 |
| AC-03-38 | 4.4 | RLS matrix passes for `companies`, `subscriptions`, `plants`, `storage_locations`, `users`, `recovery_codes`, `refresh_tokens`, `invites`, `allowed_email_domains`; a group admin of G1 cannot read the `groups` row of G2 | RLS | Spec |
| AC-03-39 | 4.4 | Given a C1A Company Admin, when a create request body carries the `company_id` of C2A, then no row is written to C2A | API | Spec |
| AC-03-40 | 4.4 | Given `app_user` with no `app.*` settings in the transaction, when any tenant table is read, then zero rows or an error, never data | RLS | Spec |
| AC-03-41 | 4.7, 7.1 | Given sign-in, failed sign-in, create, update, delete and restore, then each writes one `audit_log` row with masked personal fields; when `app_user` tries to update or delete an audit row, then the database refuses | RLS | Spec |
| AC-03-42 | 12, 4.2 | Forgot password returns the same message for a known and an unknown email; the link works once, for 1 hour, and the next sign-in still needs TOTP | API | A-10 |
| AC-03-43 | 10 | Given the same `Idempotency-Key` sent twice on create plant, then one plant exists and both replies match | API | Spec |
| AC-03-44 | 6.1 | When the Company Admin adds plant 1000 and a storage location, then both are saved under C1A; when the Coordinator tries, then 403 | API | Spec |
| AC-03-45 | 9, 4.1 | When the user signs out, then the refresh token is revoked and cannot be used again | API | Spec |

## STAGE-4: UI shell

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-04-01 | 9 | Given theme `system`, when the device is dark, then the app is dark; when the device switches to light, then the app follows | E2E | Spec |
| AC-04-02 | 9, 14 | Given the user picks Dark on a light device, when the page reloads, then the first paint is already dark (no flash) and `user_preferences.theme` is `dark` | E2E | Spec |
| AC-04-03 | 11 | Page background is `#F4F5F7` in light and `#12181F` in dark; no colour is hard-coded outside tokens | Unit | Spec |
| AC-04-04 | 9 | For each text and background token pair used in the UI, contrast is at least 4.5:1 (3:1 for large text) in both themes | Unit | Spec |
| AC-04-05 | 9 | At 1440 px the left navigation collapses to icons and back; at 390 px it is a top bar with a menu | E2E | Spec |
| AC-04-06 | 9 | On every signed-in page, the top bar shows tier and scope, the bell, the theme toggle and a user menu with My profile, My privacy and Sign out | E2E | Spec |
| AC-04-07 | 8.6 | Given 3 unread notifications, then the bell shows 3; after marking one read, 2; after "mark all read", no count | E2E | Spec |
| AC-04-08 | 8.6 | Given an open page, when a new notification is created, then the bell updates within 60 seconds without a reload | E2E | Spec |
| AC-04-09 | 8.6 | When a notification is selected, then the linked record opens; if the user can no longer see that record, then a "not found" page shows and no data leaks | E2E | Spec |
| AC-04-10 | 4.4 | Given a notification for another C1A user, when read or marked read by ID, then 404 and it is unchanged | RLS | Spec |
| AC-04-11 | 9 | Using the keyboard only, a user can reach and use navigation, bell, theme toggle and user menu, with visible focus at every step | E2E | Spec |
| AC-04-12 | 9 | At 390 px every interactive target is at least 44 x 44 px | E2E | Spec |
| AC-04-13 | 9 | Given `prefers-reduced-motion: reduce`, then animations and transitions do not run | E2E | Spec |
| AC-04-14 | 14 | axe-core on the shell and sign-in page finds zero serious or critical issues in light and dark | E2E | Spec |
| AC-04-15 | 9 | 1200000000 shows as `₹1,20,00,00,000`; date 2026-12-18 as `18 Dec 2026`; 2026-12-17T18:45:00Z as 18 Dec 2026, 00:15 IST | Unit | Spec |
| AC-04-16 | 9 | On cards, 1200000000 shows as `₹120 Cr`, 12500000 as `₹1.25 Cr` and 1250000 as `₹12.5 L` | Unit | A-11 |
| AC-04-17 | 9, 12 | Given a list with no rows, then Professor Sure and a message show (claims: "No open claims. Nice and safe!"); while loading, a loading state; on a 500, an error state with retry | E2E | Spec |
| AC-04-18 | 12 | Given a form with an invalid field, then the error shows beside the field; given unsaved changes, when the user leaves, then a warning asks first | E2E | Spec |
| AC-04-19 | 10, 12 | Given 120 rows, then the list returns pages by cursor with no row repeated or missed; search, each filter and sort apply to the whole set, not just the page | API | Spec |
| AC-04-20 | 4.6, 11 | Loading any page makes no request to an external font or script host, and the CSP has no inline-script allowance | E2E | Spec |
| AC-04-21 | 9 | The company switcher shows only C1A and C1B to the G1 admin; company users have no switcher | E2E | Spec |

## STAGE-5: Roles, consent, privacy, retention

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-05-01 | 6.2 | When a company is created, then four roles exist with exactly the section 6.2 grid: Coordinator 8 permissions, Reporter 2, Finance 6, Management 4 | API | Spec |
| AC-05-02 | 6.2 | For each of the 28 unticked cells in the grid, when a user with only that role calls an endpoint needing that permission, then 403 and no change | API | Spec |
| AC-05-03 | 6.2 | Given a user holding Finance and Coordinator, then both sets of permissions work; when Finance is removed, then `premiums.record` is refused | API | Spec |
| AC-05-04 | 6.2 | When the Company Admin creates a role with `policies.view` and `reports.view`, then saved; with a made-up permission `claims.delete_all`, then 422 | API | Spec |
| AC-05-05 | 6.2, 4.3 | Given a permission is removed from a role, then it is refused no later than the user's next token refresh (15 minutes) | API | A-12 |
| AC-05-06 | 6.1 | When the Coordinator edits a role, then 403; when the C1A Company Admin edits a C1B role by ID, then 404 | API | Spec |
| AC-05-07 | 6.2 | When Reporter is assigned plant 1000, then only plant 1000 data is visible; when the Admin tries to assign a C1B plant, then refused | RLS | Spec |
| AC-05-08 | 5, 14 | When a user is created without `consent`, or with no `notice_version` or `purpose`, then 422 and neither a user nor a consent row is saved | API | Spec |
| AC-05-09 | 5 | When saved with consent for notice version 1, then one `consent_records` row holds person, purpose, version 1, `given_by`, `given_at` and the record changed | API | Spec |
| AC-05-10 | 8.9 | When only a user's roles change, then no consent is needed; when the phone changes, then it is | API | Spec |
| AC-05-11 | 8.9 | Given the Edit user form with a changed phone, then Save is disabled until the consent box is ticked | E2E | Spec |
| AC-05-12 | 5 | When consent names an unknown, unpublished or superseded notice version, then 422 | API | A-13 |
| AC-05-13 | 13 | Given consent notice v1 is not yet published, when a company saves personal data, then refused with a message that the notice is not published | API | Spec |
| AC-05-14 | 8.9 | On My privacy the user sees own consents and history; "Withdraw" opens a panel saying details will be anonymised and claim history stays; Cancel changes nothing | E2E | Spec |
| AC-05-15 | 5, 14 | When the user confirms withdrawal for "run insurance claims", then name becomes "Former user <short id>", email and phone are replaced, status is `anonymised`, all sessions end, sign-in is refused and the Company Admin is notified to reassign open tasks | API | Spec |
| AC-05-16 | 5, 14 | Given that user coordinated claim CLM-2026-001 and 2 policies, after withdrawal the claim, its history and both policies are unchanged and show "Former user <short id>" | API | Spec |
| AC-05-17 | 5 | When the Company Admin withdraws on a person's behalf, then `withdrawn_by` is the admin and the result matches AC-05-15; when the Coordinator tries, then 403; for a C1B user, then 404 | API | Spec |
| AC-05-18 | 5, 6.1 | Given the only active Company Admin, when they withdraw consent, then refused with a request to add another admin first | API | A-14 |
| AC-05-19 | 5 | Given an anonymised user, when the same email is added again as a new user, then accepted with no link to the old record | API | A-15 |
| AC-05-20 | 5, 14 | Given known test names, emails and phones, when a raw database dump is searched, then none appear in clear text | RLS | Spec |
| AC-05-21 | 5 | Data encrypted with the C1A key cannot be decrypted with the C1B key; an email search matches through the HMAC column | Unit | Spec |
| AC-05-22 | 5 | Given retention rules are unset, when the daily job runs, then nothing is anonymised or deleted and the Platform overview shows the warning | API | Spec |
| AC-05-23 | 5, 14 | Given a test rule "claims, 8 years, anonymise", when the job runs on 18 Dec 2026, then a claim closed on 17 Dec 2018 has its contacts anonymised and one closed on 19 Dec 2018 does not. 8 years is a test value only | API | A-16 |
| AC-05-24 | 5, 6.1 | When the Platform Admin sets a retention rule, then saved and audited; when a Group or Company Admin tries, then 403 | API | Spec |
| AC-05-25 | 4.4 | RLS matrix passes for `roles`, `role_permissions`, `user_roles`, `user_plants`, `consent_records`, `user_preferences` | RLS | Spec |
| AC-05-26 | 5 | A schema check finds name, email or phone columns only in `users` and `claim_contacts`, plus the address fields the spec itself lists in `secure_links` and `email_messages` | Unit | A-17 |
| AC-05-27 | 4.7 | In the Audit log tab a Company Admin sees C1A actions by company-tier users, not by group or platform users; the G1 admin sees both company and group actions in G1, none from G2 | API | Spec |
| AC-05-28 | 4.7 | When the audit log is exported to Excel, then the file has only rows the viewer may see, and the export writes its own audit row; a Reporter gets 403 | API | Spec |
| AC-05-29 | 8.6 | On My profile, when the user turns email notifications off, then `email_notifications` is false and stays off after signing in again | E2E | Spec |

## STAGE-6: Support grants and Platform screens

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-06-01 | 4.8 | When the C1A Company Admin grants `read_only` until 20 Dec 2026 18:00 with a reason, then the grant is active and audited | API | Spec |
| AC-06-02 | 4.8 | Given the grant starts 18 Dec 2026 10:00, an end of 17 Jan 2027 10:00 (30 days) is accepted; 17 Jan 2027 10:01 gives 422 | API | Spec |
| AC-06-03 | 4.8 | A grant with no reason, no mode, or an end time in the past gives 422 | API | Spec |
| AC-06-04 | 4.8 | The G1 admin can grant for C1A, for C1B or for all of G1. Refused: the G1 admin for C2A (404), a Company Admin for the whole group (403), the Coordinator (403), a Platform user for themselves (403) | API | Spec |
| AC-06-05 | 4.4 | Given no grant, when a Platform user selects from each tenant business table, then zero rows | RLS | Spec |
| AC-06-06 | 4.4 | Given a `read_only` grant on C1A, then Platform can select C1A rows; every insert, update and delete on C1A is refused by the database | RLS | Spec |
| AC-06-07 | 4.4 | Given a `read_write` grant on C1A, then Platform can update a C1A policy | RLS | Spec |
| AC-06-08 | 4.4 | Given a grant ending at 18:00:00 and one open Platform session, a read at 17:59:59 returns rows and the same read at 18:00:01 returns zero rows, with no new sign-in | RLS | Spec |
| AC-06-09 | 4.4, 4.8 | Given an active grant, when it is revoked, then the next Platform query returns zero rows and `revoked_by` is set | RLS | Spec |
| AC-06-10 | 4.8 | The G1 admin can revoke a grant made by the C1A Company Admin; the C1B Company Admin gets 404 | API | Spec |
| AC-06-11 | 4.4 | A grant on C1A shows nothing of C1B; a group grant on G1 shows C1A and C1B, and nothing of G2 | RLS | Spec |
| AC-06-12 | 4.4 | Given both a `read_only` and a `read_write` grant on C1A, when the `read_write` one is revoked, then reads still work and writes are refused | RLS | Spec |
| AC-06-13 | 4.8, 9 | During a grant, the Platform user sees "Support session: <company> · <mode> · ends <time>" on every page; it goes when the grant ends | E2E | Spec |
| AC-06-14 | 4.7, 4.8 | Every Platform read of a file, and every change during a grant, is audited with the acting-as-support flag and the Platform user's own ID | API | Spec |
| AC-06-15 | 4.8 | Given an active group grant on G1, when company C1C is created in G1, then the grant covers C1C | RLS | A-18 |
| AC-06-16 | 8.8 | Platform screens list groups, subscriptions and active support grants, and no API reply to them contains policy, claim or stock figures | API | Spec |
| AC-06-17 | 6.1 | When the Platform Admin creates a group with alias and first Group Admin, then both exist; when a Group Admin tries to create a group, then 403 | API | Spec |
| AC-06-18 | 4.4 | For `policy_types`, `insurers`, `timeline_defaults`, `checklist_items`, `document_categories`, `letter_templates`, `consent_notices`, `retention_rules`: every signed-in tier can read; inserts and updates by group and company tiers are refused by the database; Platform succeeds | RLS | Spec |
| AC-06-19 | 6.1 | When the Platform Admin adds a second Platform user, then that user can sign in under Platform after MFA setup | API | Spec |
| AC-06-20 | 7.7, 13 | When Platform publishes consent notice v2, then new saves record v2 and existing records still show v1 | API | Spec |
| AC-06-21 | 12, 4.7 | The Platform audit log shows platform actions, and no before or after values from company records when there is no grant | API | A-19 |
| AC-06-22 | 4.4 | RLS matrix points 1 and 2 pass for `support_grants`; a Platform user cannot insert, extend or un-revoke a grant | RLS | Spec |

## STAGE-7: Documents and files

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-07-01 | 4.4, 4.5 | When a 2 MB clean PDF is uploaded, then it goes by pre-signed PUT to quarantine, shows `pending`, then `clean` after the scan and can be downloaded | API | Spec |
| AC-07-02 | 4.5 | Given a file with `scan_status` `pending`, when a download is requested, then 409 and no URL | API | Spec |
| AC-07-03 | 4.5, 14 | When the EICAR file is uploaded, then it is marked `infected`, the object is deleted, no URL is ever issued and the event is audited | API | Spec |
| AC-07-04 | 4.5, 14 | Given a Windows program renamed `invoice.pdf`, when uploaded, then refused because the content is not PDF | API | Spec |
| AC-07-05 | 4.5 | PDF, PNG, JPG, HEIC, DOCX, XLSX, CSV, EML and MSG are accepted; `.xlsm`, `.exe`, `.svg` and `.zip` are refused | API | Spec |
| AC-07-06 | 4.5 | A document of exactly 25 MB is accepted and 25 MB plus 1 byte refused; a photo of exactly 10 MB is accepted and 10 MB plus 1 byte refused | API | A-20 |
| AC-07-07 | 4.4 | The stored key matches `g/<group_id>/c/<company_id>/<entity>/<uuid>` and does not contain the file name | API | Spec |
| AC-07-08 | 4.4 | Given a download URL issued at 10:00:00, then it works at 10:04:59 and is refused at 10:05:01 | API | Spec |
| AC-07-09 | 4.4, 14 | When a C1B or C2A user asks for a download URL using a C1A document ID, then 404 and no URL | API | Spec |
| AC-07-10 | 4.4 | When an object is requested from the bucket with no signature, then refused | API | Spec |
| AC-07-11 | 6.2 | When the Reporter uploads a document to a policy, then 403; the Reporter can add photos to an incident at plant 1000 | API | Spec |
| AC-07-12 | 8.6 | Given version 1 of a document, when a new file is uploaded to it, then version 2 is current and version 1 can still be downloaded | API | Spec |
| AC-07-13 | 8.6 | When a Fire NOC is uploaded with expiry 31 Mar 2027, then the date is saved and shown in Company documents | E2E | Spec |
| AC-07-14 | 7.7 | When category "Fire NOC" (company) is used on a policy document, then 422 | API | Spec |
| AC-07-15 | 7.7 | Seeds contain exactly 4 policy, 6 claim and 5 company categories | Unit | Spec |
| AC-07-16 | 4.3 | When a document is deleted, then it leaves the list, no new URL is issued and the row remains with `deleted_at` | API | Spec |
| AC-07-17 | 4.7 | Each upload and each download URL issued writes one audit row with user, file ID and IP | API | Spec |
| AC-07-18 | 4.4 | Given a `read_only` grant, then Platform can download but not upload; a URL issued 2 minutes before the grant ends expires at the grant end, not after 5 minutes | API | A-21 |
| AC-07-19 | 4.5 | Given ClamAV is down, when a file is uploaded, then it stays `pending` and unavailable, and is scanned when ClamAV returns | API | Spec |
| AC-07-20 | 4.4 | Given a photo on an incident at plant 2000, when the plant 1000 Reporter asks for it, then 404 | RLS | Spec |
| AC-07-21 | 4.4 | RLS matrix passes for `documents` and for every file upload and download route | RLS | Spec |

## STAGE-8: Data uploads

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-08-01 | 8.1, 13 | Blank v1 templates can be downloaded for `org`, `assets` and `inventory` | API | Spec |
| AC-08-02 | 8.1 | Given a valid 10-row inventory file as on 30 Nov 2026, when Finance uploads it, then the run is `loaded`, `rows_total` 10, `rows_loaded` 10 | API | Spec |
| AC-08-03 | 8.1 | Given the same file with 2 bad rows, then the run is `rejected`, `rows_loaded` is 0 and earlier data is unchanged | API | Spec |
| AC-08-04 | 8.1 | Each of these gives one row error naming row, column and reason: plant 4000 unknown; storage location unknown in plant 1000; quantity blank; value `abc`; same material and location on rows 3 and 7 | Unit | A-22 |
| AC-08-05 | 8.1, 4.5 | The error report downloads as Excel with one line per error; a source cell `=1+1` appears in it as text, not a formula | API | Spec |
| AC-08-06 | 8.1 | Given a required column is missing or unmapped, then the run is rejected before row checks, naming the column | API | Spec |
| AC-08-07 | 8.1 | Given a mapping used in a loaded upload, when the next file is chosen, then the mapping is prefilled; a mapping from a rejected upload is not saved | API | Spec |
| AC-08-08 | 8.1 | Given template v2 is current, when a v1 template is uploaded, then it is blocked with a link to v2; a company's own ERP export without a template version uses column mapping and is not blocked | API | A-23 |
| AC-08-09 | 2, 4.5 | `.xlsm` is refused. A formula cell is read as its saved value; a formula with no saved value counts as a missing value | Unit | Spec |
| AC-08-10 | 8.1 | On 18 Dec 2026, data as on 14 Nov (34 days) shows `Synced`; as on 13 Nov (35 days) shows `Stale · 35 days` | Unit | A-24 |
| AC-08-11 | 8.1 | Given a feed never uploaded, then its status is "No data", not `Synced` | Unit | A-24 |
| AC-08-12 | 8.1 | Data sources shows source, last update, as-on date, record count and status for each feed and plant scope | E2E | Spec |
| AC-08-13 | 6.1, 6.2 | Finance and the Company Admin can upload; Coordinator, Reporter and Management get 403 | API | Spec |
| AC-08-14 | 4.4 | Given C1A and C1B both have plant code 1000, when C1A uploads, then only C1A plant 1000 changes; C1B mappings and runs are not visible to C1A | RLS | Spec |
| AC-08-15 | 8.1 | A file with no data rows, an as-on date of 19 Dec 2026 (tomorrow), or rows outside the chosen plant scope is rejected | API | A-25 |
| AC-08-16 | 8.1 | Given stock as on 30 Nov is loaded, when a corrected file for 30 Nov and the same scope loads, then figures are replaced, not added together; both runs stay in history | API | A-26 |
| AC-08-17 | 8.2 | Given data as on 30 Nov, when a file as on 31 Oct loads, then 30 Nov is still the current value | API | Spec |
| AC-08-18 | 7.3, 17 | `SapApiSource.fetch` raises `NotImplemented`; choosing source `api` in the UI is not possible | Unit | Spec |
| AC-08-19 | 8.1 | "Download current data" gives the template layout; uploading that file unchanged passes validation | API | Spec |
| AC-08-20 | 4.4 | A worker job for C1A cannot read or write C1B rows | RLS | Spec |
| AC-08-21 | 4.4 | RLS matrix passes for `erp_connections`, `column_mappings`, `sync_runs`, `assets`, `stock_valuations` | RLS | Spec |
| AC-08-22 | 14 | When Finance uploads an inventory file with errors, downloads the report, corrects it and uploads again, then the second run loads and Data sources shows the new as-on date | E2E | Spec |

## STAGE-9: Policy register, premiums, coverage check

### Coverage check worked examples

Rule (section 8.2), checked in this order on unrounded values: Under-insured if value > sum insured; Near limit if value >= 90% of sum insured; Over-insured if sum insured > 125% of value; otherwise Adequate.

| ID | Spec | Sum insured | Current value | Working | Then status is | Level | Basis |
|---|---|---|---|---|---|---|---|
| AC-09-01 | 8.2 | 10,00,00,000.00 | 10,00,00,000.01 | Value above sum insured by 0.01 | Under-insured | Unit | Spec |
| AC-09-02 | 8.2 | 10,00,00,000.00 | 10,00,00,000.00 | Equal, so not under; 100% | Near limit | Unit | Spec |
| AC-09-03 | 8.2 | 10,00,00,000.00 | 9,00,00,000.00 | Exactly 90% | Near limit | Unit | Spec |
| AC-09-04 | 8.2 | 10,00,00,000.00 | 8,99,99,999.99 | Just under 90% | Adequate | Unit | Spec |
| AC-09-05 | 8.2 | 10,00,00,000.00 | 8,00,00,000.00 | 125% of value = 10,00,00,000.00, not exceeded | Adequate | Unit | Spec |
| AC-09-06 | 8.2 | 10,00,00,000.00 | 7,99,99,999.99 | 125% of value = 9,99,99,999.9875, exceeded | Over-insured | Unit | Spec |
| AC-09-07 | 8.2 | 10,00,00,000.00 | 0.00 (loaded data) | 125% of zero is exceeded | Over-insured | Unit | Spec |

### Coverage check, other cases

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-09-08 | 8.2 | Given a stock line for plant 1000 with no location, sum insured 5,00,00,000, and stock RM 1,80,00,000 + WIP 70,00,000 + FG 2,60,00,000, then value is 5,10,00,000, status Under-insured, gap 10,00,000 | Unit | Spec |
| AC-09-09 | 8.2 | Given a stock line for location L1 only, sum insured 2,00,00,000, with L1 stock 1,50,00,000 and L2 stock 3,00,00,000, then value is 1,50,00,000 and status Over-insured (125% = 1,87,50,000) | Unit | Spec |
| AC-09-10 | 8.2 | Given an asset line for one asset class, sum insured 12,00,00,000, book value 10,00,00,000, acquisition value 15,00,00,000, then book value is used and status is Adequate (83.3%) | Unit | Spec |
| AC-09-11 | 8.2 | Given stock 4,00,00,000 as on 31 Oct and 4,80,00,000 as on 30 Nov, sum insured 5,00,00,000, then only 30 Nov counts and status is Near limit (96%) | Unit | Spec |
| AC-09-12 | 8.2 | Given no data was ever loaded for a line's plant, then the line shows "No data", never Adequate or Over-insured | Unit | A-24 |
| AC-09-13 | 7.2 | Given a register-only type such as Cyber, then no feeds apply and no coverage status is shown | Unit | Spec |
| AC-09-14 | 8.2 | Beside every coverage figure, the as-on date and `Synced` or `Stale · N days` show | E2E | Spec |
| AC-09-15 | 7.2, 7.3 | An `asset` basis line with a storage location gives 422 (assets have no location); a coverage sum insured of 0 or less gives 422 | API | A-27 |

### Premium instalments worked examples

Due dates and rounding are assumptions A-28 (first due on `period_from`, later dates counted in months from `period_from`, moved back to month end when the day does not exist) and A-29 (each instalment rounded down to the paisa, the remainder added to the last).

| ID | Spec | Given (total, frequency, period) | Then instalments are | Level | Basis |
|---|---|---|---|---|---|
| AC-09-16 | 7.2, 8.2 | 1,00,000.00, annual, 1 Apr 2026 to 31 Mar 2027 | 1: 1,00,000.00 on 1 Apr 2026 | Unit | A-28 |
| AC-09-17 | 7.2, 8.2 | 1,00,000.00, half-yearly, same period | 2: 50,000.00 on 1 Apr and 1 Oct 2026 | Unit | A-28 |
| AC-09-18 | 7.2, 8.2 | 1,00,000.00, quarterly, same period | 4: 25,000.00 on 1 Apr, 1 Jul, 1 Oct 2026 and 1 Jan 2027 | Unit | A-28 |
| AC-09-19 | 7.2, 8.2 | 1,00,000.00, monthly, same period | 12 on the 1st of each month, 1 Apr 2026 to 1 Mar 2027: 11 of 8,333.33 (= 91,666.63) and a last of 8,333.37; total 1,00,000.00 | Unit | A-28, A-29 |
| AC-09-20 | 7.2 | 1,00,000.01, half-yearly | 50,000.00 and 50,000.01 | Unit | A-29 |
| AC-09-21 | 7.2 | 1,00,000.01, quarterly | 3 of 25,000.00 and a last of 25,000.01 | Unit | A-29 |
| AC-09-22 | 7.2 | 1,00,000.05, monthly (8,333.3375 each) | 11 of 8,333.33 and a last of 8,333.42; total 1,00,000.05 | Unit | A-29 |
| AC-09-23 | 7.2 | Monthly from 31 Jan 2027 to 30 Jan 2028 | 31 Jan, 28 Feb, 31 Mar, 30 Apr, 31 May, 30 Jun, 31 Jul, 31 Aug, 30 Sep, 31 Oct, 30 Nov, 31 Dec 2027 | Unit | A-28 |
| AC-09-24 | 7.2 | Monthly from 31 Jan 2028 (leap year) | Second instalment 29 Feb 2028, third 31 Mar 2028 | Unit | A-28 |
| AC-09-25 | 7.2 | Quarterly from 30 Nov 2026 to 29 Nov 2027 | 30 Nov 2026, 28 Feb, 30 May, 30 Aug 2027 | Unit | A-28 |
| AC-09-26 | 7.2 | Half-yearly from 31 Aug 2026 to 30 Aug 2027 | 31 Aug 2026, 28 Feb 2027 | Unit | A-28 |
| AC-09-27 | 7.2 | 1,00,000.00, quarterly, 6-month policy 1 Apr to 30 Sep 2026 | 2: 50,000.00 on 1 Apr and 1 Jul 2026 (only due dates inside the period) | Unit | A-30 |

### Policies and premiums, behaviour

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-09-28 | 7.2 | When a policy editor changes an unpaid instalment's date or amount, then it saves with before and after in the audit log | API | Spec |
| AC-09-29 | 7.2 | Given one instalment is paid, when the frequency or premium total changes, then 409 and the schedule stays; with none paid, the schedule is rebuilt | API | A-31 |
| AC-09-30 | 6.2 | When Finance records payment on 1 Jul 2026 with a reference and receipt, then `paid_on` and `payment_ref` are saved; when the Coordinator tries, then 403 | API | Spec |
| AC-09-31 | 8.2 | Given timeline defaults of 7, 30 and 15 days for a type and insurer, when both are chosen on a new policy, then the fields prefill 7, 30, 15; the admin saves 10, 30, 15 and those are used | E2E | Spec |
| AC-09-32 | 7.2 | Given a saved policy with 10, 30, 15, when Platform changes the default to 5, then the policy still has 10 | API | Spec |
| AC-09-33 | 8.2 | When the policy type is chosen, then its feeds and document checklist follow (Fire: org, assets, inventory; Stock floater: org, inventory) | API | Spec |
| AC-09-34 | 8.2 | A policy with `period_to` before `period_from`, a missing insurer or a negative premium gives 422 with a field error | API | A-32 |
| AC-09-35 | 4.4 | When a coverage line names a plant of C1B, then refused and nothing is saved | API | Spec |
| AC-09-36 | 6.2, 4.3 | Create and edit work for Coordinator, Company Admin and the G1 admin; Finance, Reporter and Management get 403 | API | Spec |
| AC-09-37 | 4.4 | When a C1B or C2A user opens a C1A policy by ID, then 404; the G2 admin also gets 404 | API | Spec |
| AC-09-38 | 6.2, 4.4 | The plant 1000 Reporter sees policies that cover plant 1000, with only the plant 1000 coverage lines; a policy covering only plant 2000 gives 404 | RLS | A-33 |
| AC-09-39 | 8.2 | The policy list filters by type, insurer, plant and status, alone and combined | API | Spec |
| AC-09-40 | 8.2 | Policy detail shows summary cards, premium schedule, reminders, documents by category, claims on the policy and PDF actions | E2E | Spec |
| AC-09-41 | 14 | When the Coordinator creates a quarterly fire policy with a coverage line below the loaded value, then four instalments show and the line shows Under-insured | E2E | Spec |
| AC-09-42 | 4.4 | RLS matrix passes for `policies`, `policy_coverage`, `premium_instalments` | RLS | Spec |

## STAGE-10: Template library

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-10-01 | 8.5 | When C1A uploads a newer version of Insurer A's claim form, then it is `pending`, visible to C1A and Platform only, and the current version still downloads for everyone | API | Spec |
| AC-10-02 | 8.5 | When Platform approves v2, then v2 is current, v1 is `archived` and v2 downloads for C1B and C2A | API | Spec |
| AC-10-03 | 8.5 | When Platform rejects with a note, then v1 stays current and C1A sees `rejected` with the note | API | Spec |
| AC-10-04 | 8.5 | Given C1B has a fire policy with Insurer A and C2A only with Insurer B, when the Insurer A fire form is approved, then C1B is notified and C2A is not | API | Spec |
| AC-10-05 | 4.4, 15 | For an approved version submitted by C1A, no reply, export, notification, audit view or download URL seen by C1B or C2A contains the C1A name, company ID, group ID or uploader | API | Spec |
| AC-10-06 | 4.4 | Because S3 keys carry group and company IDs, the approved file is served from a key without the submitter's IDs | API | Spec |
| AC-10-07 | 4.4 | `submitted_by_company_id` cannot be selected by `app_user` for another company's submission; another company's pending or rejected versions return zero rows | RLS | Spec |
| AC-10-08 | 8.5 | Given a DOCX containing an email, a phone number, a PAN or a GSTIN (one test each), then the queue shows "Needs manual check"; a blank form shows no flag | API | Spec |
| AC-10-09 | 8.5, 4.5 | An infected or wrong-type template never reaches the approval queue as approvable | API | Spec |
| AC-10-10 | 4.4, 6.1 | When a Group Admin or Company Admin calls approve or reject, then 403, and a direct database update is also refused | RLS | Spec |
| AC-10-11 | 8.5 | The company view filters by insurer and policy type and lists its own submissions with status | E2E | Spec |
| AC-10-12 | 7.4 | Given a master checklist item for fire claims and an Insurer A item, then an Insurer A fire claim shows both, and an Insurer B fire claim shows only the master item | API | Spec |
| AC-10-13 | 7.4 | Given a C1A override marking an item not required on one policy, then it applies to that policy only and C1B is not affected; RLS matrix passes for `company_checklist_overrides` | RLS | Spec |
| AC-10-14 | 12, 6.1 | Platform can add and edit a checklist item; company tiers can read it but not change it | API | Spec |

## STAGE-11: Incidents

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-11-01 | 8.3, 14 | At 390 px, when the Reporter files a fire at plant 1000 with 2 photos, then the incident is saved with number `INC-2026-001` and a success message shows | E2E | Spec |
| AC-11-02 | 8.3 | At 360 px the report form has no sideways scroll and the photo field opens the camera | E2E | Spec |
| AC-11-03 | 8.3, 4.4 | The plant list shows the Reporter only plant 1000; when the API is called with plant 2000, then refused and nothing is saved | API | Spec |
| AC-11-04 | 8.3 | Missing plant, date-time, type or description gives 422; an incident time later than now gives 422 | API | A-34 |
| AC-11-05 | 7.5 | Two incidents in C1A in 2026 get `INC-2026-001` and `002`; C1B's first is also `001`; the first in 2027 (IST) is `INC-2027-001`; two filed at the same moment never share a number; after 999 comes 1000 | API | A-35 |
| AC-11-06 | 8.3 | Given an incident at plant 1000, location L1, then policies covering plant 1000 as a whole or L1 are suggested; one covering only L2 or only plant 2000 is not | Unit | Spec |
| AC-11-07 | 8.3 | Given an incident on 10 Dec 2026, a policy for 1 Apr 2026 to 10 Dec 2026 is suggested; one that ended on 9 Dec 2026 or starts on 11 Dec 2026 is not | Unit | A-36 |
| AC-11-08 | 8.3 | Given an incident on 10 Dec and stock as on 31 Oct, 30 Nov and 11 Dec, then the snapshot uses 30 Nov | Unit | Spec |
| AC-11-09 | 8.3 | Given an incident on 10 Dec: data as on 3 Dec (7 days) needs no fresh upload; data as on 2 Dec (8 days) sets `fresh_upload_requested` and notifies users with `data.upload` | Unit | Spec |
| AC-11-10 | 8.3 | Given a fresh upload was requested, then reminders repeat daily until a file as on the incident date loads, which sets `fresh_upload_received_at` and stops them | API | A-37 |
| AC-11-11 | 7.3 | Given a snapshot showing stock 4,80,00,000, when later files change stock, then the snapshot still shows 4,80,00,000; the fresh file is kept as a second snapshot beside it | API | A-37 |
| AC-11-12 | 8.3 | Given no data exists on or before the incident date, then the incident still saves, the snapshot shows "No data" and a fresh upload is requested | API | A-37 |
| AC-11-13 | 8.3 | On submit, the coordinator of each suggested policy and the plant head are notified in-app | API | A-38 |
| AC-11-14 | 8.3 | Given an incident on 10 Dec 2026 22:30 IST with suggested policies of 7 and 10 intimation days, then the intimation deadline is 17 Dec 2026 22:30 IST (the earliest) until a policy is chosen | Unit | A-39 |
| AC-11-15 | 8.3, 6.2 | When the Coordinator or Management reviews and selects "Open claim" with a policy, then a claim is created, the incident is `claim_opened` and the policy link is `confirmed`; a Reporter gets 403 | API | Spec |
| AC-11-16 | 8.3 | "Close without claim" with no reason gives 422; with a reason the status is `closed_no_claim` and the reason is kept | API | Spec |
| AC-11-17 | 8.3 | When a second reviewer acts on an incident already closed or turned into a claim, then 409 | API | A-40 |
| AC-11-18 | 5 | The incident description is stored encrypted and does not appear in logs | RLS | Spec |
| AC-11-19 | 4.4 | RLS matrix, including plants, passes for `incidents`, `incident_photos`, `incident_policies`, `incident_snapshots`; a plant 1000 Reporter opening a plant 2000 incident gets 404 | RLS | Spec |
| AC-11-20 | 6.2 | Finance, who has no `incidents.report`, gets 403 on submit | API | Spec |

## STAGE-12: Claims

### Deadlines worked examples

Rule (section 7.5): `due_at` = incident time + policy days, in calendar days, keeping the time of day.

| ID | Spec | Given | Then | Level | Basis |
|---|---|---|---|---|---|
| AC-12-01 | 7.5 | Incident 10 Dec 2026 22:30 IST; intimation 7, survey 15, documents 30 days | Intimation 17 Dec 2026 22:30; survey 25 Dec 2026 22:30; documents 9 Jan 2027 22:30 (all IST) | Unit | Spec |
| AC-12-02 | 7.5 | Incident 31 Dec 2026 23:45 IST; intimation 7 days | 7 Jan 2027 23:45 IST | Unit | Spec |
| AC-12-03 | 7.5 | Incident 30 Jan 2028 09:00 IST; documents 30 days | 29 Feb 2028 09:00 IST (leap year) | Unit | Spec |
| AC-12-04 | 7.5 | Policy with no survey days | Intimation and documents deadlines only; the survey card shows "Not set" | Unit | A-41 |

### Days with us and days with the insurer, worked example

Assumptions A-42 and A-43. Claim moved to `insurer_notified` on 1 Dec 2026. Q1 raised 3 Dec, closed 7 Dec. Q2 raised 10 Dec, closed 12 Dec. Q3 raised 11 Dec, still open. Today is 18 Dec.

| ID | Spec | Check | Expected | Level | Basis |
|---|---|---|---|---|---|
| AC-12-05 | 7.5 | `days_with_us` per query | Q1 = 4, Q2 = 2, Q3 = 7 | Unit | A-42, A-43 |
| AC-12-06 | 7.5 | `days_with_insurer` per query | Q1 = 3 (7 to 10 Dec), Q2 = 0 (Q3 was open), Q3 = 0 | Unit | A-42, A-43 |
| AC-12-07 | 8.3 | Claim counter | With insurer 5 (1 to 3 Dec = 2, 7 to 10 Dec = 3); with us 12 (3 to 7 Dec = 4, 10 to 18 Dec = 8); total 17. Overlapping queries count each day once, so 12, not 13 | Unit | A-42, A-43 |
| AC-12-08 | 7.5 | `side` on 2, 5, 8 and 18 Dec | `with_insurer`, `with_us`, `with_insurer`, `with_us` | Unit | A-42 |
| AC-12-09 | 7.5 | `side` at stage `reported`, and at `closed` | `none`; the counter does not move | Unit | A-42 |
| AC-12-10 | 7.5 | Query raised and closed on the same day | 0 days with us | Unit | A-43 |

### Claims behaviour

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-12-11 | 7.5 | A new claim gets `CLM-2026-001`, stage `reported` and a random unique email token that cannot be worked out from the claim number | API | Spec |
| AC-12-12 | 7.5, 8.3 | When the stage moves from `survey` to `documents`, then one history row stores from, to, who, when and note; an unknown stage gives 422 | API | Spec |
| AC-12-13 | 6.2 | When Finance, Management or Reporter changes a claim stage or logs a query, then 403 | API | Spec |
| AC-12-14 | 8.3 | When a deadline is marked met on 15 Dec, then `met_at` is saved, its card shows met and its reminders stop | API | Spec |
| AC-12-15 | 8.3 | Queries number `Q1`, `Q2`, `Q3` within a claim, and start at `Q1` on the next claim; each needs raised by, raised on, description, due date and owner | API | Spec |
| AC-12-16 | 4.4 | When a query owner from C1B is chosen, then refused | API | Spec |
| AC-12-17 | 8.3 | Given an open query with 2 documents, when the reply is sent, then it is `closed` with `closed_on` today; if sending fails, then it stays open | API | Spec |
| AC-12-18 | 4.3, 8.3, 14 | Given the Coordinator prepared the pack, when Management (a different person) approves, then `submission_approved_by` and `submission_approved_at` are saved and the pack can be sent | API | Spec |
| AC-12-19 | 4.3 | Given one user holds both Coordinator and Management roles and prepared the pack, when the same user approves, then 403, in the UI and by direct API call | API | Spec |
| AC-12-20 | 4.3 | Given a Group Admin or a Platform user on a `read_write` grant prepared the pack, when the same person approves, then refused, because the check uses the real user ID | API | Spec |
| AC-12-21 | 8.3 | When the document pack is sent before approval, then 409 and no email leaves | API | Spec |
| AC-12-22 | 6.2 | When Finance or the Coordinator, with no `claims.approve_submission`, approves someone else's pack, then 403 | API | Spec |
| AC-12-23 | 4.3 | Given an approved pack, when its documents change before sending, then the approval is cleared and a new one is needed | API | A-44 |
| AC-12-24 | 8.3 | The checklist joins master, insurer and company items; each item allows template download and upload; mandatory items without a file are marked missing | E2E | Spec |
| AC-12-25 | 6.2, 8.3 | When Finance confirms a settlement of 40,00,000 on 18 Dec with a payment reference, then `confirmed_by` is set; when the Coordinator confirms, then 403 | API | Spec |
| AC-12-26 | 7.5 | Given two settlements of 40,00,000 and 10,00,000, then `amount_settled` is 50,00,000 | Unit | A-45 |
| AC-12-27 | 5 | When a surveyor contact is saved without consent, then 422 and nothing is stored; with consent, name, email and phone are stored encrypted with a consent record | API | Spec |
| AC-12-28 | 5 | When a claim contact's consent is withdrawn, then name, email and phone are anonymised and the claim, queries and emails remain | API | Spec |
| AC-12-29 | 8.3, 14 | At 390 px, the claim status page shows status, assigned query with progress, deadlines and latest activity; "Scan papers" adds a photo to the open query | E2E | Spec |
| AC-12-30 | 8.3 | Given no open query, then "Scan papers" is not offered | E2E | A-46 |
| AC-12-31 | 6.1, 4.3 | The G1 admin can edit a C1A claim through the switcher; the G2 admin gets 404. A Company Admin with no claim role can view the claim but gets 403 on edits | API | A-47 |
| AC-12-32 | 4.4 | RLS matrix passes for `claims`, `claim_contacts`, `claim_status_history`, `claim_deadlines`, `claim_documents`, `queries`, `query_documents`, `settlements`; a plant 1000 Reporter cannot read a claim from a plant 2000 incident | RLS | Spec |
| AC-12-33 | 8.3, 14 | The workspace shows the stage tracker, three deadline cards, time on each side, queries log, checklist, snapshot card, letters, email history and settlement; opening a claim and logging a query works end to end | E2E | Spec |

## STAGE-13: Email and secure links

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-13-01 | 8.4, 14 | When the Coordinator sends claim mail in default mode, then Mailpit receives it from `clm-<token>@<mail_domain>`, display name = company name, Coordinator in CC, and it is stored on the claim | E2E | Spec |
| AC-13-02 | 6.2 | When Finance, Management or Reporter sends claim mail, then 403 | API | Spec |
| AC-13-03 | 8.4 | An inbound message to a valid token is attached to that claim only; an unknown token is rejected and stored on no claim | API | Spec |
| AC-13-04 | 8.4, 4.4 | Given a C2A claim token, when mail arrives for it, then only C2A users and the G2 admin can read it | RLS | Spec |
| AC-13-05 | 8.4 | An attachment of exactly 10 MB goes attached; 10 MB plus 1 byte goes as a secure link | Unit | A-20 |
| AC-13-06 | 8.4 | Two files of 10 MB (total 20 MB) go attached; three of 7 MB (total 21 MB) go as a secure link | Unit | A-20 |
| AC-13-07 | 4.5 | When a link is created for 7 days, then accepted; 7 days and 1 minute gives 422; the token is 32 random bytes and only its hash is stored | API | Spec |
| AC-13-08 | 4.5 | When the recipient opens the link, then a 6-digit code goes only to the locked email and no file name shows before the code is accepted | E2E | Spec |
| AC-13-09 | 4.5, 14 | Given 4 wrong codes, the correct code on the 5th try works; given 5 wrong codes, the correct code is refused and the link is locked | API | Spec |
| AC-13-10 | 14 | Given a link expiring on 18 Dec at 10:00, when opened at 10:00:01, even by someone who passed the code earlier, then 410 and no file | API | Spec |
| AC-13-11 | 7.6 | Given a link with `revoked_at` set, when opened, then 410 | API | Spec |
| AC-13-12 | 4.5 | Each open, code attempt and download writes a `link_access_log` row with IP and time | API | Spec |
| AC-13-13 | 4.5 | The surveyor upload link for CLM-2026-001 accepts files after the code, adds them to that claim only, and cannot list or download any file | API | Spec |
| AC-13-14 | 4.5 | A surveyor upload that is infected, the wrong type or over the limit is refused by the same rules as AC-07-03 to AC-07-06 | API | Spec |
| AC-13-15 | 4.5 | A download link token used on the upload page, or an upload token on the download page, is refused | API | Spec |
| AC-13-16 | 8.4 | Only the Company Admin can connect or disconnect a mailbox; the Coordinator gets 403 | API | Spec |
| AC-13-17 | 8.4, 4.6 | After saving SMTP/IMAP credentials, no reply, log or audit row contains them; the database holds only `secret_ref` | API | Spec |
| AC-13-18 | 8.4 | Given a connected mailbox (mock), when the sync runs, then replies matching Message-ID, In-Reply-To or the claim token are stored, and unrelated mail is neither stored nor logged | API | Spec |
| AC-13-19 | 8.4 | For each provider (Google, Microsoft 365, SMTP/IMAP mocks), "Send test" reports success or failure; after "Disconnect", sending uses the default address | API | A-48 |
| AC-13-20 | 8.4 | When a token refresh fails, then the Company Admin is notified and the connection status shows the failure | API | Spec |
| AC-13-21 | 1 | Given no Google or Microsoft client ID is configured, then that option shows "Not configured" and the app starts normally | E2E | Spec |
| AC-13-22 | 8.4, 4.5 | Attachments on inbound mail are scanned and type-checked before anyone can open them | API | A-49 |
| AC-13-23 | 4.7 | Each send writes an audit row; no log line holds the subject, body, address or token | API | Spec |
| AC-13-24 | 8.4 | When inbound mail is unavailable, then Email settings shows "Replies: via connected mailbox" and sending still works | E2E | Spec |
| AC-13-25 | 4.4 | RLS matrix passes for `email_connections`, `email_messages`, `secure_links`, `link_access_log` | RLS | Spec |

## STAGE-14: PDFs, reminders, dashboards, exports, full checks

### Reminder days worked examples

The job runs daily and works on IST calendar dates (A-50).

| ID | Spec | Given | Then reminders are sent on | Level | Basis |
|---|---|---|---|---|---|
| AC-14-01 | 8.6 | Renewal date 31 Mar 2027 | 30 Jan (60), 1 Mar (30), 16 Mar (15), 24 Mar 2027 (7); none on 29 Jan or 31 Jan | Unit | Spec |
| AC-14-02 | 8.6 | Premium instalment due 1 Jan 2027 | 2 Nov (60), 2 Dec (30), 17 Dec (15), 25 Dec 2026 (7) | Unit | Spec |
| AC-14-03 | 8.6 | Fire NOC expires 1 Mar 2028 (leap year) | 1 Jan (60), 31 Jan (30), 15 Feb (15), 23 Feb 2028 (7) | Unit | Spec |
| AC-14-04 | 8.6 | Claim deadline window 10 Dec 10:00 to 20 Dec 2026 10:00 (10 days) | 15 Dec (50%), 18 Dec (80%), 20 Dec (due day) | Unit | Spec |
| AC-14-05 | 8.6 | Window 10 Dec 22:30 to 17 Dec 2026 22:30 (7 days): 50% falls on 14 Dec 10:30, 80% on 16 Dec 12:54 | 14 Dec, 16 Dec, 17 Dec | Unit | A-50 |
| AC-14-06 | 8.6 | Window 10 Dec 22:30 to 9 Jan 2027 22:30 (30 days) | 25 Dec 2026 (50%), 3 Jan 2027 (80%), 9 Jan 2027 (due day) | Unit | Spec |
| AC-14-07 | 8.6 | Window 10 Dec 08:00 to 11 Dec 08:00 (1 day): 50% on 10 Dec 20:00, 80% on 11 Dec 03:12 | One on 10 Dec and one on 11 Dec (the due-day reminder replaces the 80% one) | Unit | A-50 |
| AC-14-08 | 8.1 | No inventory file loaded in December | 3 Dec to users with `data.upload`; 8 Dec to the Company Admin. If a file loads on 5 Dec, no 8 Dec message | Unit | A-51 |

### Reminders behaviour

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-14-09 | 8.6, 7.7 | Given the 60-day reminder went out, when the instalment is paid before the 30-day date, then `done_at` is set and no further reminder is sent | API | Spec |
| AC-14-10 | 8.6 | When the daily job runs twice on one day, then each reminder is sent once | API | A-52 |
| AC-14-11 | 8.6 | Given an item still not done after its due date, then it is repeated once a day until done | Unit | A-53 |
| AC-14-12 | 8.6 | Given a policy created 40 days before renewal, then the 60-day reminder is skipped and 30, 15 and 7 are sent; given the job missed a day, then the next run sends that reminder once | Unit | A-52 |
| AC-14-13 | 8.6 | Given email notifications are off, then the reminder shows in the bell and no email is sent; given on, both | API | Spec |
| AC-14-14 | 4.4 | The reminder job for C1A notifies no user of another company; RLS matrix passes for `reminders` and `notifications` | RLS | Spec |
| AC-14-15 | 14 | When the job creates a reminder, then the bell count goes up and the item links to the record | E2E | Spec |

### PDFs and exports

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-14-16 | 8.7, 14 | Each output is generated and opens as a valid PDF: intimation of loss, claim cover letter, stock declaration, endorsement request, folio register, blank and pre-filled claim template | E2E | Spec |
| AC-14-17 | 8.7 | The cover letter lists exactly the documents enclosed in the pack: 4 in the pack, 4 in the letter, same names | API | Spec |
| AC-14-18 | 8.7 | Given the latest stock is 4,80,00,000 as on 30 Nov 2026, then the stock declaration shows that value and date | API | Spec |
| AC-14-19 | 8.7 | Given sum insured 10,00,00,000 and value 12,00,00,000, then the endorsement request shows both and a gap of 2,00,00,000 | API | Spec |
| AC-14-20 | 8.7 | Given the folio register filtered to plant 1000 and 1 Apr to 31 Dec 2026 with only Premiums selected, then only those premiums appear and other sections are absent | API | Spec |
| AC-14-21 | 4.5 | Given a company named `<script>alert(1)</script> Ltd`, then the PDF prints it as plain text and no outside resource is fetched | Unit | Spec |
| AC-14-22 | 8.7 | Each PDF is stored as a document with type, filters and `generated_by`, and audited | API | Spec |
| AC-14-23 | 6.2 | A Reporter, with no `reports.view`, gets 403 on the folio register; Coordinator, Finance and Management succeed | API | Spec |
| AC-14-24 | 6.2, 8.7 | Claim letters need `claims.work`; stock declaration and endorsement request need `policies.edit`; others get 403 | API | A-54 |
| AC-14-25 | 4.4 | When a C1B user asks for a PDF of a C1A policy or claim, then 404; RLS matrix passes for `generated_pdfs` | RLS | Spec |
| AC-14-26 | 12, 4.5 | Each list exports to Excel with the current filters; text starting with `=`, `+`, `-` or `@` opens as text; the number -500.00 stays a number | API | A-55 |
| AC-14-27 | 12, 4.7 | Each export writes an audit row and contains only rows the user can see (a Reporter's incident export has plant 1000 only) | API | Spec |

### Dashboards

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-14-28 | 8.8 | The company dashboard shows active policies, total sum insured against current value, open claims, deadlines in 7 days, Professor Sure tip, coverage by plant and upcoming deadlines; each figure equals its source list | API | Spec |
| AC-14-29 | 8.8 | On 18 Dec 2026, a deadline on 25 Dec counts in "deadlines in 7 days" and one on 26 Dec does not; met deadlines do not count | Unit | A-56 |
| AC-14-30 | 8.8 | On 18 Dec 2026, a renewal on 16 Feb 2027 counts in "renewals in 60 days" and one on 17 Feb does not | Unit | A-56 |
| AC-14-31 | 8.8 | The group overview for G1 totals C1A and C1B only, shows the eight table columns, pause and grants; G2 figures never appear | RLS | Spec |
| AC-14-32 | 8.8 | On 18 Dec 2026, Platform highlights a subscription ending 17 Jan 2027 (30 days) and not one ending 18 Jan; shows the approval queue, active grants and retention warning, and no company business data | API | A-56 |
| AC-14-33 | 6.2 | A Reporter calling a dashboard endpoint gets 403 and lands on Incidents after sign-in | API | A-57 |

### Seeds and full checks

| ID | Spec | Given / When / Then | Level | Basis |
|---|---|---|---|---|
| AC-14-34 | 13 | `make seed-demo` creates DEMO, DEMOA and DEMOB, every role, plants 1000, 2000, 3000 and a claim with 3 queries, all flagged `is_demo`; it refuses to run in production mode | API | Spec |
| AC-14-35 | 13 | Production seed creates shared tables and one Platform Admin only; no insurers, timeline defaults or companies | API | Spec |
| AC-14-36 | 14 | With 50,000 stock rows and 5,000 assets in a company, the dashboard API p95 is under 500 ms | API | Spec |
| AC-14-37 | 14 | Coverage is at least 85% back end and 75% front end on business modules | Unit | Spec |
| AC-14-38 | 14 | Each endpoint in `docs/openapi.json` has tests for success, validation error, permission denied and not found under RLS; an endpoint with none fails the build | API | Spec |
| AC-14-39 | 4.4, 14 | A check lists every tenant table in the database and fails if any lacks ENABLE and FORCE RLS, a policy, or an entry in the RLS suite | RLS | Spec |
| AC-14-40 | 14 | axe-core on every section 12 page, in both themes, finds zero serious or critical issues | E2E | Spec |
| AC-14-41 | 14 | bandit, pip-audit, npm audit, gitleaks, Trivy, tfsec and checkov report zero high or critical | Scan | Spec |
| AC-14-42 | 14 | ZAP baseline reports zero high; each medium has a fix or reason in `docs/security-findings.md` | Scan | Spec |
| AC-14-43 | 4.6 | After a full E2E run, the logs contain no test email, phone, name, token, password or document text | API | Spec |
| AC-14-44 | 4.6 | Replies carry HSTS, CSP with `frame-ancestors 'none'`, `nosniff` and `Referrer-Policy`; a request from another origin gets no CORS permission | API | Spec |
| AC-14-45 | 12 | Every section 12 page has loading, empty and error states, and every list has search, filter, sort, pagination and export | E2E | Spec |
| AC-14-46 | 10 | `/healthz` returns 200 while the process runs; `/readyz` returns 503 when the database, S3 or SQS is unreachable | API | Spec |

---

## A. Assumptions

The spec is silent or unclear on these. Each is the simplest option that keeps sections 3 to 5. Those marked **Confirm** change what users see, or carry legal or money effect.

| ID | Assumption | Used in |
|---|---|---|
| A-01 | HTTP codes as listed at the top; wrong-tenant records give 404, not 403 | All |
| A-02 | A TOTP code is accepted once only | AC-03-10 |
| A-03 | **Confirm.** 6.1 says pause applies "from next sign-in", but 4.1 and 14 say it blocks refresh. Section 4.1 is followed: access ends within 15 minutes. Group Admins are not blocked | AC-03-15 |
| A-04 | A subscription works through its end date in IST | AC-03-20 |
| A-05 | Password rule: at least 12 characters with upper case, lower case, digit and symbol | AC-03-22 |
| A-06 | Rate limit starts after 5 failures and the wait doubles | AC-03-24 |
| A-07 | Domain match is exact (no subdomains) and ignores case | AC-03-30 |
| A-08 | The first allowed domain is entered when the company is created; otherwise an empty list would block the first Company Admin | AC-03-36 |
| A-09 | "Superseding admin tier" means the tier above the person who deleted. A Group Admin's deletion has no clear restorer without a support grant | AC-03-37 |
| A-10 | Password reset link: single use, 1 hour, same reply for unknown emails | AC-03-42 |
| A-11 | Short forms show up to 2 decimals with trailing zeros removed | AC-04-16 |
| A-12 | Role changes take effect by the next token refresh | AC-05-05 |
| A-13 | Only the current published consent notice is accepted | AC-05-12 |
| A-14 | **Confirm (legal).** Withdrawal by the last admin waits until another admin exists; the last-admin rule and the right to withdraw conflict | AC-05-18 |
| A-15 | An anonymised person's email can be used again | AC-05-19 |
| A-16 | **Confirm (legal).** Retention counts from claim closure. The start date, and whether `delete` means a real delete (4.3 forbids hard deletes except anonymisation), are not stated | AC-05-23 |
| A-17 | "Only in `users` and `claim_contacts`" (5) conflicts with `secure_links.recipient_email_enc` and the address fields of `email_messages` (7.6). These are allowed as listed and must be encrypted | AC-05-26 |
| A-18 | A group grant covers companies created later in the group | AC-06-15 |
| A-19 | With no grant, company values are hidden from the Platform audit log | AC-06-21 |
| A-20 | 1 MB = 1,048,576 bytes. When the total passes 20 MB, all files go by link | AC-07-06, AC-13-05, AC-13-06 |
| A-21 | During support, a download URL lasts 5 minutes or until the grant ends, whichever is sooner | AC-07-18 |
| A-22 | "Same item" is material within category, or category alone when material is blank; for assets, the asset number | AC-08-04 |
| A-23 | The version block applies only to files made from a portal template | AC-08-08 |
| A-24 | Age is counted from the as-on date, not the upload time. Feeds and lines with no data show "No data" | AC-08-10, AC-08-11, AC-09-12 |
| A-25 | Empty files, future as-on dates and rows outside the chosen scope are refused | AC-08-15 |
| A-26 | A new upload for the same feed, scope and date replaces the earlier figures | AC-08-16 |
| A-27 | Asset lines cannot name a storage location; sum insured is above zero | AC-09-15 |
| A-28 | **Confirm.** Instalment due dates: first on `period_from`, then every 12, 6, 3 or 1 months counted from `period_from`, with month-end adjustment | AC-09-16 to 19, 23 to 26 |
| A-29 | **Confirm.** Round down to the paisa; the last instalment takes the difference | AC-09-19 to 22 |
| A-30 | `premium_total` covers the whole period; instalments are those due inside it | AC-09-27 |
| A-31 | The schedule is not rebuilt once an instalment is paid | AC-09-29 |
| A-32 | Basic checks on dates, insurer and premium | AC-09-34 |
| A-33 | **Confirm.** Plant reporters hold `policies.view` but see only policies and lines for their plants. `policies` has no `plant_id`, so RLS must go through `policy_coverage` | AC-09-38 |
| A-34 | These incident fields are required, and the time cannot be in the future | AC-11-04 |
| A-35 | Numbering uses the IST year of creation and continues past 999 | AC-11-05 |
| A-36 | "Active policy" means in force on the incident date, both end dates included. The spec lists no values for `policies.status` | AC-11-07 |
| A-37 | The fresh upload must be as on the incident date and is stored as a second snapshot; reminders are daily; no earlier data triggers a request | AC-11-10 to 12 |
| A-38 | **Confirm.** The spec has no "plant head" role or field. Used here: active users assigned to that plant who hold `incidents.review`; if none, the Company Admin | AC-11-13 |
| A-39 | **Confirm.** Before a policy is chosen, the shortest intimation period applies. `claim_deadlines` needs a claim, so the data model needs a place for a deadline on an incident | AC-11-14 |
| A-40 | A reviewed incident cannot be reviewed again | AC-11-17 |
| A-41 | Empty timeline days mean no deadline | AC-12-04 |
| A-42 | **Confirm.** Side is `with_us` while any query is open, `with_insurer` when none is open from `insurer_notified` to `settlement`, and `none` at `reported` and `closed`. Per query, insurer days run from closing until any query is next open, or the claim closes | AC-12-05 to 09 |
| A-43 | Days are date differences in IST: the start day counts, the end day does not | AC-12-05 to 07, AC-12-10 |
| A-44 | Changing an approved pack clears the approval | AC-12-23 |
| A-45 | Several settlements add up | AC-12-26 |
| A-46 | "Scan papers" needs an open query | AC-12-30 |
| A-47 | **Confirm.** 4.3 lets Group Admins edit claims but names only policies for Company Admins. Company Admins can view claims, and need a role to work on them | AC-12-31 |
| A-48 | After disconnecting, the company goes back to the Insure-IT address | AC-13-19 |
| A-49 | Inbound attachments follow the upload rules | AC-13-22 |
| A-50 | Reminders go out on the IST date on which the threshold falls; if two fall on one day, only the later one is sent | AC-14-05, AC-14-07 |
| A-51 | The monthly upload is done once the feed loads on or after the 1st; escalation is on the 8th (3rd plus 5 days) | AC-14-08 |
| A-52 | A reminder is sent once per item, lead time and channel; passed lead times are skipped on new items; a missed run catches up once | AC-14-10, AC-14-12 |
| A-53 | **Confirm.** "Repeats until done" means daily after the due date | AC-14-11 |
| A-54 | Permissions for letters (the catalogue names only the folio register) | AC-14-24 |
| A-55 | Formula protection applies to text cells, not real numbers | AC-14-26 |
| A-56 | "In 7, 30 and 60 days" includes the last day | AC-14-29, 30, 32 |
| A-57 | Users without `reports.view` land on Incidents, not the dashboard | AC-14-33 |

**Open points with no criterion, because any answer would be a new rule**

1. May edited instalments add up to something other than `premium_total`?
2. Do missing mandatory documents block approval of the claim pack, or only warn?
3. May claim stages be skipped, moved back, or reopened after `closed`? Until decided, any listed stage is accepted.
4. When two policies cover the same plant, should their sums insured be added before the coverage check? The spec checks each line alone, which can show false under-insurance.
5. By section 4.7, a Company Admin cannot see what Platform support did in their company, because Platform is a higher tier. Is that intended?

---

## B. Coverage: section 12 screens

| Tier | Screen | Criteria |
|---|---|---|
| Public | Sign in (dropdown, eye icon, TOTP) | AC-03-01 to 06, 09, 10 |
| Public | MFA setup | AC-03-07, 08 |
| Public | Forgot/reset password | AC-03-42 |
| Public | Accept invite | AC-03-26, 27 |
| Public | Secure link (OTP and download) | AC-13-07 to 12 |
| Public | Surveyor upload page | AC-13-13 to 15 |
| Company | Dashboard | AC-14-28, 29, 33, 36 |
| Company | Policies list | AC-09-38, 39 |
| Company | Policy detail | AC-09-14, 37, 40 |
| Company | Create/edit policy | AC-09-15 to 36, 41 |
| Company | Incidents list | AC-11-19, AC-14-27 |
| Company | Report incident | AC-11-01 to 14, 20 |
| Company | Incident review | AC-11-15 to 17 |
| Company | Claims list | AC-12-32, AC-14-45. **Thin:** the spec names no claim-specific filters |
| Company | Claim workspace | AC-12-01 to 28, 31, 33 |
| Company | Mobile claim status | AC-12-29, 30 |
| Company | Template library | AC-10-01, 03, 11 |
| Company | Data sources | AC-08-01 to 19, 22 |
| Company | Users and access: Users | AC-03-30 to 35, AC-05-07, 08 |
| Company | Users and access: Roles grid | AC-05-01 to 06 |
| Company | Users and access: Support access | AC-06-01 to 04, 09, 10 |
| Company | Users and access: Audit log | AC-05-27, 28 |
| Company | Users and access: Email | AC-13-16 to 21, 24 |
| Company | Users and access: Privacy and consent | AC-05-17 |
| Company | Edit user with consent | AC-05-08 to 13 |
| Company | My profile | AC-03-34, AC-05-29 |
| Company | My privacy | AC-05-14 to 16, 18 |
| Company | Company documents | AC-07-12 to 14 |
| Group | Group overview | AC-14-30, 31 |
| Group | Companies (create, pause, subscription) | AC-03-15 to 18, 21, 36 |
| Group | Group admins | AC-03-35, AC-06-17 |
| Group | Company screens through the switcher | AC-04-21, AC-09-36, AC-12-31 |
| Platform | Platform overview | AC-05-22, AC-06-16, AC-14-32 |
| Platform | Groups and subscriptions | AC-03-19 to 21, AC-06-17 |
| Platform | Template approvals | AC-10-02 to 04, 08 to 10 |
| Platform | Support grants | AC-06-05 to 16 |
| Platform | Insurers | AC-06-18 |
| Platform | Policy types and timeline defaults | AC-06-18, AC-09-31 to 33 |
| Platform | Checklist items | AC-06-18, AC-10-12, 14 |
| Platform | Letter templates | AC-06-18 |
| Platform | Consent notices | AC-05-13, AC-06-18, 20 |
| Platform | Retention rules | AC-05-22 to 24, AC-06-18 |
| Platform | Platform users | AC-03-35, AC-06-19 |
| Platform | Audit log | AC-06-21 |
| All | List, form and page behaviour | AC-04-17 to 19, AC-14-26, 27, 40, 45 |

## C. Coverage: section 14 tests

| Section 14 bullet | Criteria |
|---|---|
| Unit coverage thresholds | AC-14-37 |
| API tests on every endpoint | AC-14-38 |
| RLS suite | AC-14-39; AC-03-38, 40; AC-04-10; AC-05-25; AC-06-05 to 12, 18, 22; AC-07-20, 21; AC-08-14, 20, 21; AC-09-42; AC-10-07, 10, 13; AC-11-19; AC-12-32; AC-13-25; AC-14-14, 25, 31 |
| Auth: MFA required | AC-03-06 to 08 |
| Auth: token expiry at 15 minutes | AC-03-11 |
| Auth: refresh rotation and reuse | AC-03-12, 13 |
| Auth: subscription pause/end blocks refresh | AC-03-14, 15, 20 |
| Auth: rate limits | AC-03-24 |
| Auth: invite expiry | AC-03-26 |
| Auth: last-admin protection | AC-03-35 |
| Auth: domain allow-list | AC-03-30 to 32 |
| DPDP: save without consent | AC-05-08, AC-12-27 |
| DPDP: withdrawal anonymises, keeps claims | AC-05-15, 16, AC-12-28 |
| DPDP: retention job | AC-05-22, 23 |
| DPDP: encrypted in raw dump | AC-05-20 |
| Files: EICAR | AC-07-03 |
| Files: wrong magic bytes | AC-07-04 |
| Files: another tenant's file | AC-07-09 |
| Files: expired secure link | AC-13-10 |
| Files: OTP attempt limit | AC-13-09 |
| E2E: sign in as each tier | AC-03-01, 02, 04 (screens); AC-03-06, 07 (TOTP steps, run for each tier) |
| E2E: inventory file with errors, then corrected | AC-08-22 |
| E2E: policy with quarterly premiums; under-insured | AC-09-41 |
| E2E: report incident on phone | AC-11-01 |
| E2E: open claim; log query | AC-12-33 |
| E2E: send email with secure link | AC-13-01, 08 |
| E2E: approve submission by a different user | AC-12-18, 19 (also run in the browser) |
| E2E: generate all PDFs | AC-14-16 |
| E2E: dark mode persists, no flash | AC-04-02 |
| E2E: bell shows new reminder | AC-14-15 |
| E2E: read-only grant, then expiry blocks access | AC-06-06, 08, 13 (also run in the browser) |
| E2E: consent withdrawal | AC-05-14, 15 |
| Accessibility (axe) | AC-04-14, AC-14-40 |
| Security scans | AC-14-41, 42 |
| Performance smoke | AC-14-36 |

**Not covered, or only partly covered**

- **No screen or section 14 bullet is without a criterion.**
- **Claims list, Insurers and Letter templates** have only shared or access criteria, because the spec gives no rules specific to these screens.
- **Policy types** has no create or edit rules in the spec beyond Platform-only access.
- **Not in section 12, but needed:** screens for plants, storage locations and allowed email domains. Section 6.1 gives these to the Company Admin. The rules are covered by AC-03-30, 31 and 44 at API level; there is no screen criterion.

Ananya Sharma, Product Owner
