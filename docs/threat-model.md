# Insure-IT threat model

**Owner:** Farhan Qureshi, Security & Compliance Lead · **Version:** 0.1 draft · 18 Dec 2026
**Covers:** build spec v1.0 and the code at commit `2a60d3c` (STAGE-2). Re-review at the end of STAGE-3, 7, 10, 13 and 15.

**How to use it.** Each row is a build requirement. A stage is not finished until the tests in its rows exist and pass.
S = Spoofing, T = Tampering, R = Repudiation, I = Information disclosure, D = Denial of service, E = Elevation of privilege.
Test names are the names to create, unless marked *exists*. Spec references are written `§4.4`.
**[+]** marks a control the spec does not ask for. It is proposed here and needs Kavya's acceptance.

## 1. What we protect, and from whom

| Asset | Worst outcome |
|---|---|
| Claim files, queries, settlement figures | A competitor or outsider reads a company's losses, or a claim is altered before submission |
| Personal data (users, claim contacts, people named in incidents and emails) | Disclosure, or processing continued after withdrawal |
| Connected-mailbox tokens and passwords | Reading or sending mail as the customer |
| Signing, HMAC and KMS keys | Forged sessions, decryption of every tenant |
| Audit log | Support misuse or fraud cannot be proven |

**Attackers:** outsider without an account; outsider holding a link or claim address; insider with a low role (plant reporter); a malicious Company or Group Admin; a malicious tenant submitting templates; a compromised Platform account.

**Trust boundaries:** browser to API · API to PostgreSQL (RLS) · browser to S3 (pre-signed) · worker to clamd · worker to the internet (customer mail hosts, Google, Microsoft) · SES to worker · CI to AWS.

**Two limits of RLS that developers must not forget**
1. PostgreSQL trusts whatever `app.*` values the connection sets. SQL injection as `app_user` can set any tenant. RLS is the second wall, not a substitute for parameterised queries.
2. RLS knows the *tier*, not the *role*. At database level, a plant reporter and a Company Admin are both `company`.

## 2. Gaps found in the code that already exists

I ran the 21 existing tests (all pass) and then probed the migrated database as `app_user`, in rolled-back transactions. These are confirmed, not theoretical. The API does not exist yet, so none is reachable today.

| ID | Finding | Evidence | Fix | Owner | By |
|---|---|---|---|---|---|
| G-1 | **A row can point at another tenant's row.** Foreign-key checks ignore RLS. Company A inserted a child row referencing Company B's parent, which it could not see. | Probe using the policy shape in `api/migrations/helpers.py` | Every tenant table gets `UNIQUE (company_id, id)`. Every tenant-to-tenant FK is composite: `(company_id, policy_id) REFERENCES policies (company_id, id)`. Add a catalogue test that fails on any single-column FK between tenant tables. | Vikram | STAGE-3 |
| G-2 | **A support grant can be rewritten after it is given.** A company session changed `read_only` to `read_write`, moved the end to 329 days ahead, cleared `revoked_at`, and stored a `granted_by` that was not the caller. A grant starting 300 days ahead was also accepted at insert. §4.8 allows at most 30 days ahead. | Probe on `support_grants`, `0001_base.py` lines 78-86 and 129 | `BEFORE INSERT` trigger: `starts_at = now()`, `ends_at <= now() + 30 days`, `granted_by = app_user_id()`. `BEFORE UPDATE` trigger: only `revoked_at` and `revoked_by` may change, once, from null. | Vikram | STAGE-3 |
| G-3 | **A paused company can unpause itself.** | `UPDATE companies SET paused=false` succeeded as tier `company` | Column grants or a trigger: `paused*`, `group_id`, `is_demo` change only when tier is `group` (platform under a read-write grant if D-008 is extended to it). | Vikram | STAGE-3 |
| G-4 | **Audit rows can be planted.** With no tier set, a row for any company was accepted. Tier `platform` wrote a row for a company it has no grant for, with `support_session=false`. | Probe on `audit_log`, policy at `0001_base.py` line 164 | No tier: allow only sign-in, reset, invite and link actions. Platform with a `company_id`: require `fn_can_read_company(company_id)`. Set `support_session` in a trigger, never from the caller. | Vikram | STAGE-3 |
| G-5 | **Support actions are hidden from the customer.** The Company and Group Admin who gave access cannot see what support did. | `audit_log` read policy, lines 157-162; matches the wording of §4.7 | Let company and group scopes also read rows where `support_session` is true. **[+]**, see section 9 | Vikram | STAGE-6 |
| G-6 | **XML bomb protection is missing in production only.** openpyxl uses `defusedxml` only if it is installed. It is installed here through `pip-audit`, a dev tool. The production dependency tree does not have it, so tests would pass and production would be exposed. | `uv tree --no-dev` | Add `defusedxml` to main dependencies. Test: fail start-up if `openpyxl.xml.DEFUSEDXML` is false. | Arjun | STAGE-7 |
| G-7 | **Settings fail open.** With `INSUREIT_ENV` unset the app starts as `local` with the public development secrets. In production, one-character secrets and an `http://` origin are accepted. | Run against `api/app/core/config.py` | Give `env` no default. In production require secrets of 32 bytes or more, different from each other, an `https://` origin, and TLS on all database URLs. | Arjun | STAGE-3 |
| G-8 | **Plant limits apply only where `plant_id` exists.** `claims`, `documents`, `queries` and `claim_documents` have no `plant_id` in §7, so a plant reporter could read other plants' claims and files. | `tenant_table(plant=False)` default | Carry `plant_id` on these tables (nullable only where a record is truly company-wide), set by trigger from the parent. Test each with a reporter from another plant. | Vikram | STAGE-7, 11, 12 |

## 3. Sign-in and tokens (STAGE-3)

| ID | STRIDE | Attack | Required control | Proof |
|---|---|---|---|---|
| A-1 | S | Credential stuffing across many accounts or addresses | Counters in PostgreSQL (two API tasks run, so memory is not shared), keyed by IP and by account HMAC. Exponential delay, returned as 429 with `Retry-After`. Never a permanent lock. Count TOTP and recovery-code failures too. | `test_rate_limit_shared_across_processes`, `test_totp_guessing_limited` |
| A-2 | I | Finding valid aliases or emails by message or response time | One message and one status for every failure. If no user is found, verify against a fixed dummy argon2id hash. Forgot-password always answers the same and queues the mail. | `test_signin_failures_identical`, `test_unknown_user_runs_argon2` |
| A-3 | E | Skipping TOTP by calling an API with the step-one token | Step one returns a 5-minute `typ=mfa_pending` token, valid only on the MFA routes. All other routes require `typ=access`. Forgot-password never signs the user in and never resets MFA. | `test_mfa_pending_token_rejected_on_every_route` |
| A-4 | S | Replaying a seen TOTP code | Store the last accepted time-step and reject it or anything older, using an atomic `UPDATE ... WHERE last_step < :step`. Accept at most one step of clock drift. | `test_totp_code_single_use_concurrent` |
| A-5 | S | Forged JWT: `alg=none`, other key, other audience | `jwt.decode(algorithms=["HS256"], audience=..., issuer=..., options={"require": ["exp","iat","aud","iss","sub","sid","typ"]})`. Claims hold IDs only. No name or email. | `test_jwt_tampering_matrix` |
| A-6 | E | Disabled, withdrawn or re-roled user keeps working for 15 minutes | On every request, load user status, session (`sid`), roles and plants from the database, then build `TenantContext`. Never take tier, group, company, roles or plants from the token or request. Group Admin's chosen company is checked against the group. **[+]** for the per-request session check | `test_deactivated_user_blocked_immediately`, `test_company_header_outside_group_rejected` |
| A-7 | S | Stolen refresh token reused | 32 random bytes, stored as SHA-256. Rotate in one transaction with a row lock. Reuse revokes the family, is audited, and notifies the user. The SPA must send one refresh at a time across tabs (Web Locks), or normal use will trigger revocation. | `test_refresh_reuse_revokes_family`, `test_concurrent_refresh` |
| A-8 | T | Cross-site call to the refresh or sign-out route | Cookie `__Host-rt; Secure; HttpOnly; SameSite=Strict; Path=/`, no `Domain`. Exact `Origin` match against `app_origin`. POST with JSON only. | `test_refresh_rejects_foreign_origin`, `test_cookie_attributes` |
| A-9 | E | Pre-sign-in lookup run under a fake `platform` context to get past RLS | One `SECURITY DEFINER` function, `fn_auth_lookup(tier, alias, email_hmac)`, owned by `app_definer`, returning only the fields sign-in needs. Same pattern for refresh, invite and reset tokens. Never set a tier before authentication completes. | `test_no_tier_sees_no_users`, `test_auth_lookup_columns` |
| A-10 | E | An admin changes the approver's email, resets the password and signs in as them, defeating segregation of duties | After first sign-in, an email change or MFA reset needs the admin's fresh TOTP, ends the target's sessions, tells the old address, and is audited. The user then enrols MFA again through an invite. **[+]** | `test_admin_email_change_revokes_and_notifies` |
| A-11 | E | Invite or reset link forwarded, reused or leaked in logs | 32 random bytes, hashed, single use (atomic update). Invite 72 hours. Reset 30 minutes **[+]**. Put the token in the URL fragment (`#t=`), send it in a POST body, so it never reaches access logs or `Referer`. | `test_invite_single_use_concurrent`, `test_tokens_absent_from_logs` |
| A-12 | R | User denies signing in | Audit sign-in, failure, MFA enrol and reset, reset request, sign-out, reuse. Failed rows hold the email HMAC, not the typed email. Purge at 60 days. | `test_auth_events_audited` |

## 4. Tenant isolation and support grants (STAGE-3, STAGE-6)

| ID | STRIDE | Attack | Required control | Proof |
|---|---|---|---|---|
| I-1 | I/E | Changing an ID in a URL to reach another tenant | Every query runs in `tenant_session()`. No other way to get a session. Not visible returns 404, not 403. | Generated test: every route in OpenAPI called with another tenant's ID |
| I-2 | T | Planting a reference to another tenant's record | Composite foreign keys (G-1) | `test_no_single_column_tenant_fk` |
| I-3 | E | Context left on a pooled connection | `set_config(..., true)` inside a transaction only, as in `api/app/core/context.py`. Ban session-level `SET` with a lint or grep check. | `test_pooled_connection_has_no_context` |
| I-4 | E | New table shipped without RLS | `tenant_table()` or `platform_table()` only | `test_every_table_forces_rls` (*exists*); extend it to fail when a table has no policy, or a `true` policy for `app_user` |
| I-5 | E | Role escalation inside a company: a reporter writes `user_roles`, `role_permissions`, `support_grants`, `allowed_email_domains`, `email_connections` | API permission check, **and** policies that call `fn_is_scope_admin()`, which looks up `app_user_id()` in the database. **[+]** for the database half | `test_reporter_cannot_write_admin_tables_in_sql` |
| I-6 | T | Mass assignment: sending `group_id`, `status`, `created_by`, `submission_approved_by` | Separate request models with `extra="forbid"`. Server sets ownership and workflow fields. | Generated test: extra fields get 422 on every write route |
| I-7 | T | One person approves their own submission, or the pack is changed after approval | Database `CHECK (submission_approved_by <> submission_prepared_by)`. Approval stores a SHA-256 of the ordered document IDs, versions and hashes. Sending re-checks it. Any change clears the approval. | `test_sod_db_constraint`, `test_pack_change_voids_approval` |
| I-8 | I | Cursor, count, unique error or export reveals another tenant | Cursors carry no scope. Duplicate errors are generic except for alias. Exports use the same session and permission as the list. | `test_export_rows_equal_list_rows` |
| G-a | E | Platform user extends, upgrades or revives a grant | Platform cannot write grants (*exists*: `test_platform_cannot_grant_itself_access`); rows immutable except revocation (G-2) | `test_grant_is_immutable`, `test_grant_start_cannot_be_future` |
| G-b | E | Access continues after the grant ends | Database checks `clock_timestamp()` (*exists*: `test_access_ends_inside_an_open_transaction`). Pre-signed URLs outlive a grant: for platform, sign for `min(60 s, time left)`. Jobs started under a grant re-check it when they run. | `test_support_url_expiry_capped`, `test_job_rechecks_grant` |
| G-c | R | Support reads sensitive files without trace | Under a grant, audit **reads** of records and files, not only writes. Show them to the customer (G-5). | `test_support_read_is_audited_and_visible` |
| G-d | E | Platform signs in and quietly works in a company | User picks one company to enter. `app.company_id` is set to it, the banner is driven by the API, and the platform dashboard never mixes in company data. | `test_platform_without_entered_company_gets_no_data` |

## 5. Files

### 5.1 Upload and download (STAGE-7)

| ID | STRIDE | Attack | Required control | Proof |
|---|---|---|---|---|
| F-1 | D/T | Uploading something bigger or different from what was declared | API creates the key. Sign `Content-Length`, `Content-Type`, `x-amz-checksum-sha256`, SSE-KMS headers and `If-None-Match: *` into the PUT, 5-minute expiry. Worker checks the real size before reading. | `test_put_with_other_length_refused` (moto may not enforce signatures: repeat in the STAGE-15 smoke test) |
| F-2 | T | Swapping the file after the scan while the PUT URL is still valid | Worker records the S3 `VersionId`, then scans, hashes and copies **that version** to the clean key. API never signs a GET for a quarantine key. | `test_swap_after_scan_serves_scanned_version` |
| F-3 | T/E | Disguised file: wrong type, macro in DOCX or XLSX, polyglot | Check extension, magic bytes and container. For ZIP formats read `[Content_Types].xml`; reject `vbaProject.bin`, macro content types, encrypted files. Re-encode PNG, JPG and HEIC, which also removes GPS data **[+]**. SVG and HTML are never accepted. | `test_file_matrix` with one bad sample per rule |
| F-4 | D | ZIP bomb in DOCX or XLSX | Before opening: at most 2,000 entries, 200 MB total expanded, ratio 100:1. Image limit 50 megapixels. Parse in a child process with 60 s and 512 MB limits. | `test_zip_bomb_rejected_under_limits` |
| F-5 | E | Scanner down or limit exceeded, file treated as clean | Only an explicit `OK` reply is clean. Timeout, error or unknown reply stays `pending` and retries. Set `StreamMaxLength` to at least 26M, `AlertExceedsMax yes`, `AlertEncrypted yes`. Alarm when signatures are older than 48 hours. | `test_scanner_error_never_clean`; EICAR against a **real** clamd before go-live, because D-003 tests a stand-in |
| F-6 | I | Downloading another tenant's file | Read the row under RLS, require `scan_status='clean'`, check permission, audit, then sign for 5 minutes. Client sends a document ID, never a key. | `test_download_other_tenant_404`, `test_pending_file_not_downloadable` |
| F-7 | E | Uploaded file runs as a page in the browser | Sign `response-content-disposition=attachment` with an encoded file name and `response-content-type` from our allow-list. Files never come from the app origin. | `test_signed_url_forces_attachment`, names with `"`, CRLF and Unicode |
| F-8 | I | "Deleted" infected or anonymised files survive as old S3 versions | Delete every version and marker by `VersionId`. Add lifecycle expiry for non-current versions. Audit it. | `test_infected_file_has_no_versions_left` |
| F-9 | I | Signed URL leaks through logs or history | Return it in a JSON body with `Cache-Control: no-store`. Never log it. Task role is limited to the bucket prefixes it needs. Bucket policy denies non-TLS. | `test_logs_have_no_signature` |

### 5.2 Secure links and the surveyor page (STAGE-13)

| ID | STRIDE | Attack | Required control | Proof |
|---|---|---|---|---|
| L-1 | S | Guessing or harvesting a link | 32 random bytes, stored as SHA-256, in the URL fragment. The page shows the same message for unknown, expired, revoked and used-up links, and shows no company or claim name before the code is accepted. | `test_link_states_indistinguishable` |
| L-2 | S | Guessing the 6-digit code | Five wrong tries per **link in total**, not per code, with an atomic counter. Code lives 10 minutes, single use, stored as HMAC bound to the link ID. At most 5 sends per link, 60 s apart. Then the link is dead. | `test_otp_limit_survives_resend`, `test_otp_parallel_guesses` |
| L-3 | E | Using a link to reach more than it covers | After the code, issue a 30-minute `typ=link` token holding only the link ID. A dedicated context and RLS policy reach only that link's documents. Never a user tier. Re-check expiry and revocation on every call. | `test_link_token_rejected_on_app_routes`, `test_revoked_link_stops_session` |
| L-4 | I | Surveyor page used to read the claim | Upload-only: no list, no file names already present, no GET URL. | `test_surveyor_session_has_no_read_route` |
| L-5 | D/T | Surveyor link used to dump files | Same pipeline as F-1 to F-5. At most 30 files and 250 MB per link **[+]**. Files marked "from outside" and the coordinator told. | `test_surveyor_quota` |
| L-6 | S | Link sent to the wrong person | Recipient address is fixed at creation. Warn when it is not a contact on the claim. Coordinator can revoke at once. Public pages send `Referrer-Policy: no-referrer` and `no-store`. | `test_recipient_immutable` |
| L-7 | R | Dispute over who downloaded | Write to `link_access_log` before signing: open, code sent, failure, success, each file, IP, time. | `test_every_link_event_logged` |

### 5.3 Excel and CSV (STAGE-8)

| ID | STRIDE | Attack | Required control | Proof |
|---|---|---|---|---|
| X-1 | D | XML entity expansion | `defusedxml` as a production dependency (G-6) | `test_billion_laughs_rejected`, run in the production image |
| X-2 | D | File claiming a million empty rows or columns | Stop at 100,000 rows, 100 columns, 32,767 characters per cell, 1 sheet. Ignore the declared dimensions (`reset_dimensions()`), count while reading. Limits in F-4 apply. | `test_fake_dimensions_bounded` |
| X-3 | T | Formula injection into someone's Excel, through our exports **and the error report** | One shared export writer. Text starting with `= + - @`, tab or CR gets a leading apostrophe. In XLSX force string type. Numbers are written as numbers, so negatives still work. | `test_every_export_route_uses_safe_writer` |
| X-4 | T | NaN, infinity or huge numbers distort coverage figures | Parse to `Decimal`, finite, `numeric(18,2)` range, non-negative unless the column allows it. | `test_numeric_edge_values` |
| X-5 | T | Partial load, or two loads at once | Single transaction, advisory lock on company and feed, errors capped at 1,000 rows. Unknown-plant errors never reveal another company's codes. | `test_load_is_all_or_nothing_concurrent` |

### 5.4 PDF generation (STAGE-14)

| ID | STRIDE | Attack | Required control | Proof |
|---|---|---|---|---|
| P-1 | I | Data containing a tag or URL makes WeasyPrint fetch `file://`, the metadata address or an internal host | Pass a custom `url_fetcher` that refuses everything except an in-memory map of our own logo, font and CSS. WeasyPrint 70 has `URLFetcher(allowed_protocols=..., allow_redirects=...)`; its defaults permit fetching. | `test_pdf_fetcher_blocks_file_http_metadata` |
| P-2 | E | Edited letter template runs code (Jinja2 stored in a table that Platform can write) | Keep Jinja2 source in the repository. The `letter_templates` table stores text blocks with named placeholders, substituted from an allow-list, not compiled. If database templates must stay: `ImmutableSandboxedEnvironment`, `StrictUndefined`, plain-dict context, second-person approval. | `test_template_attribute_escape_blocked` |
| P-3 | T | HTML in an incident description changes the letter | `select_autoescape(default=True, default_for_string=True)`. Ban `\|safe` and `Markup` in CI. | `test_html_in_every_field_is_text` |
| P-4 | D | Huge register blocks the API | Render in the worker, at most 200 pages, 60 s, 2 at a time per company. | `test_pdf_limits` |
| P-5 | I | Hidden data in the PDF | Stored through RLS like any document. Title is generic, no template path or host name in metadata. | `test_pdf_metadata` |

### 5.5 Template submissions (STAGE-10)

| ID | STRIDE | Attack | Required control | Proof |
|---|---|---|---|---|
| M-1 | I | **The submitter is revealed by the storage key.** Keys are `g/<group>/c/<company>/...`, and the key is visible in every signed URL | On approval copy the file to `shared/templates/<uuid>` under a new document row owned by platform. Never sign the original for another company. | `test_template_url_has_no_company_id` |
| M-2 | I | Submitter revealed by file metadata, file name, tracked changes, API fields or notification | Remove document properties, comments and tracked changes; generate the file name. Other companies get a response model without submitter, `created_by` or submission time. Publish only the cleaned copy, after a fresh scan. | `test_template_metadata_stripped`, `test_template_response_fields` |
| M-3 | T | One tenant plants malware that reaches every tenant | Files F-1 to F-5. Reject macros, external template links (`attachedTemplate`), embedded objects, PDF JavaScript and launch actions. A person must approve. | `test_docx_remote_template_rejected`, `test_pdf_js_rejected` |
| M-4 | E | Company marks its own template approved | Company may insert only `pending`. Status changes need tier `platform`, by policy. | `test_company_cannot_approve_in_sql` |
| M-5 | I | Filled-in form with personal data is published | PII scan covers text, form fields, headers and metadata. A hit blocks one-click approval and needs a recorded reason. Image-only PDFs count as "cannot check". | `test_scanned_pdf_flagged` |

## 6. Email

### 6.1 Inbound (STAGE-13, STAGE-15)

| ID | STRIDE | Attack | Required control | Proof |
|---|---|---|---|---|
| E-1 | S | Anyone who learns the claim address posts as the insurer | Token of at least 128 bits. The address only files the message; it proves nothing about the sender. Show "Unverified sender" unless DMARC passes **and** the address is a claim contact. Mail never changes a stage, query, deadline or contact by itself. | `test_spoofed_sender_marked`, `test_inbound_never_changes_claim_state` |
| E-2 | T | Message filed on another company's claim using a token, `Message-ID` or subject | SES route: token from the envelope recipient only. Connected mailbox: match inside that connection's company only, under its context. Subject token alone goes to a review list. | `test_inbound_cannot_cross_company` |
| E-3 | E | HTML or script in mail runs in the workspace | Store and show plain text only. No remote images. Links are shown as text with the real address. | `test_html_mail_rendered_as_text` |
| E-4 | D | MIME bomb or nested EML/MSG | Limits: 25 MB raw, 100 parts, depth 5, 50 attachments. Parse in the limited child process. Attachments go through quarantine. After 3 failures, to the DLQ. | `test_mime_bomb_bounded` |
| E-5 | D | Mail loops and floods | Never auto-reply. Ignore `Auto-Submitted`. Cap per claim per hour. | `test_autoreply_ignored` |
| E-6 | I | Raw mail kept for ever, or unknown mail read by staff | Raw object expires in 30 days **[+]**. Unknown token: delete, count, do not store the body. | `test_unknown_token_leaves_nothing` |

### 6.2 Outbound and connected mailboxes (STAGE-13)

| ID | STRIDE | Attack | Required control | Proof |
|---|---|---|---|---|
| C-1 | E/I | **SSRF:** admin enters `169.254.170.2` (ECS credentials), an RDS address or a host that resolves inside the VPC | See the box below | `test_smtp_host_blocklist` (all forms listed), `test_dns_rebinding_uses_pinned_ip` |
| C-2 | S | OAuth callback forged, or a mailbox attached to the wrong company | `state`: 32 bytes, hashed, single use, 10 minutes, bound to user, company, provider and browser session. PKCE S256. Fixed callback per provider. Read the mailbox address from the provider. | `test_oauth_state_bound_and_single_use`, `test_provider_mixup` |
| C-3 | I | Stolen token or password | Secrets Manager only, one secret per connection, name holds the connection ID. Only the worker role reads, limited by prefix. API can create and replace, never read. No secret in a response, error or audit row. | `test_connection_response_has_no_secret`, IAM policy check in checkov |
| C-4 | I | Broad mailbox access abused (Graph and Gmail read scopes open the whole mailbox) | Minimum scopes, documented. Query by our `Message-ID`s; never list or store others. UI tells the admin to connect a dedicated claims mailbox. Full body is fetched only after a match. | `test_unmatched_mail_never_fetched` |
| C-5 | T | Header injection through names or subject | Build with `email.message.EmailMessage` and `policy.SMTP`. Reject CR, LF and NUL in every header field. | `test_crlf_in_each_header_field` |
| C-6 | I | TLS stripped, or STARTTLS refused | Verified certificates, TLS 1.2 or newer. No "ignore certificate" option. STARTTLS is required, never optional. | `test_plain_smtp_refused`, `test_self_signed_refused` |
| C-7 | E | Connection lives on after Disconnect | Revoke at the provider, delete the secret, stop jobs. Same on company end. | `test_disconnect_revokes_and_deletes` |
| C-8 | T | Insure-IT used to send spam | Requires `claims.email`. Recipients are claim contacts or typed and confirmed. Daily cap per company **[+]**. Bounces and complaints stop sending. | `test_send_cap` |

> **SSRF requirement for user-supplied SMTP and IMAP hosts**
> 1. Only the **worker** connects, including for "Send test". The API queues a job.
> 2. Allow ports 465 and 587 (SMTP) and 993 (IMAP). Accept a DNS name only, not an IP address.
> 3. Resolve once. Reject if **any** answer is not public. `ipaddress.is_global` is **not enough** by itself: on the Python 3.12 used here it returns True for multicast `224.0.0.1` and for NAT64 `64:ff9b::a00:1`, which maps to `10.0.0.1`. Also reject `is_multicast`, `64:ff9b::/96`, `64:ff9b:1::/48`, `2002::/16`, `2001::/32` and the VPC range, and unwrap `ipv4_mapped` first.
> 4. Connect to the **checked IP**, with the host name used for SNI and certificate checking. Repeat the check on every connection. Do not resolve again.
> 5. Return only "Could not connect", "Sign-in refused" or "Certificate not valid". Never the banner, IP or timing. 10 s timeout, 5 tests per hour per company.
> 6. Network layer too: the worker security group allows 443, 465, 587 and 993 out, plus named internal security groups. Security groups **do not** filter the ECS metadata address, so step 3 is the control for that.

## 7. Worker and scheduled jobs (STAGE-5 onward)

| ID | STRIDE | Attack | Required control | Proof |
|---|---|---|---|---|
| W-1 | E | Forged or altered queue message runs a job for another tenant | Message holds job type and record ID only. Worker reads company from the database through a narrow definer function, then opens `tenant_session(worker=True)`. One message, one tenant. Only API and scheduler roles may send. | `test_message_tenant_fields_ignored` |
| W-2 | E | Scheduled job runs across tenants with a broad context | Dispatcher lists company IDs only and queues one job each. No `platform` tier for convenience. A definer function returns only IDs. | `test_daily_job_runs_per_company` |
| W-3 | T/E | Retention rights (D-007) misused as a general delete | Separate `app_retention` role or definer function, per table, which checks rule set, age and scope itself. Unset rule does nothing. Dry-run count is audited first. | `test_unset_retention_deletes_nothing`, `test_worker_still_has_no_delete` |
| W-4 | D | Poison message or duplicate delivery | Idempotent by job key. 5 tries, then DLQ with alarm. Visibility timeout above job limit. | `test_duplicate_delivery_one_effect` |
| W-5 | I | Personal data in queue, DLQ or logs | IDs only. Log allow-list formatter, not a block-list. Exceptions logged by type, with values removed (SQLAlchemy `hide_parameters=True`). | `test_canary_pii_absent_from_logs` on every job and route |
| W-6 | E | Parser exploit becomes control of AWS | Non-root, read-only filesystem, no shell in image, dropped capabilities, separate task role. **[+]** Parse untrusted files in a task with no access to mailbox secrets. | Trivy, checkov, container test |
| W-7 | R | Job acts with no named person | `actor_id` null, action prefix `job.`, request ID carried from the request that queued it. | `test_job_audit_has_request_id` |

## 8. Platform (STAGE-1, 4, 15)

| ID | Attack | Required control | Proof |
|---|---|---|---|
| H-1 | Script injection in the SPA steals the access token | CSP `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; font-src 'self'; connect-src 'self' <api> <files bucket>; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'`. The no-flash theme script must be an **external file** in `<head>`, because inline scripts are not allowed. No `dangerouslySetInnerHTML`. | Header tests, ESLint rule, e2e fails on any CSP report |
| H-2 | Faked `X-Forwarded-For` defeats rate limits | Uvicorn proxy headers trusted from the ALB subnets only. Use the address the ALB appended (rightmost), not the first. | `test_spoofed_xff_ignored` |
| H-3 | Cached company data | `Cache-Control: no-store` on every `/api` response | `test_no_store_everywhere` |
| H-4 | Long-lived database password stolen | RDS IAM authentication, or Secrets Manager rotation, one credential per role. The API task cannot read the `app_owner` credential. `verify-full` TLS with the RDS CA. | IAM review at STAGE-15, `test_db_tls_required` |
| H-5 | CI credentials stolen | GitHub OIDC role, limited to repository and branch. Actions pinned to commit hashes. No stored AWS keys. | Workflow lint |
| H-6 | API docs or debug left on | `/docs`, `/redoc`, `/openapi.json` off in production. `/readyz` gives no detail to the public. | `test_docs_disabled_in_production` |
| H-7 | S3 browser uploads blocked or opened too wide | Bucket CORS: app origin only, PUT and GET only | checkov, smoke test |

## 9. Spec rules I consider unsafe or contradictory

The build follows the spec until Kavya records a change. Nothing here has been changed in code.

| # | Rule | Problem | Recommendation |
|---|---|---|---|
| U-1 | §4.7 tiers "own tier and below" | The customer who grants support access cannot see what support did | Show support-session rows to the company and its group |
| U-2 | §7.7 `letter_templates` hold Jinja2 source; §4.5 says fixed templates | The two contradict. A stolen Platform account could run code in the worker, which can read mailbox secrets | Templates in the repository; editable text with placeholders only |
| U-3 | §4.4 key format, with §4.4 submitter anonymity | Signed URLs show the submitter's group and company IDs | Approved templates move to `shared/` (M-1) |
| U-4 | §4.4 "loses access the second the grant expires" with 5-minute URLs | Both cannot be true | Cap at 60 s or time left for platform; accept a remaining 60 s after early revocation |
| U-5 | §5 "name, email and phone exist only in `users` and `claim_contacts`" | §7.6 stores addresses in `email_messages` (from, to, cc, subject), `email_connections` and `secure_links`. Only the last is marked encrypted. Withdrawal would miss them | Encrypt these columns and include them in the withdrawal and retention jobs |
| U-6 | §4.1 90-day rotation and complexity rules | ASVS 5.0.0 V6.2.10 and V6.2.5 forbid both. Compliance at Level 2 cannot be claimed while they stand | Minimum 12 characters, breached-password check, change on suspicion. Otherwise record the exception |
| U-7 | §8.4 match by claim token in subject | A subject is copied and forwarded freely | Review list only (E-2) |
| U-8 | §4.5 "infected files are deleted" with §4.6 versioning on | A normal delete leaves the infected version in place | Delete by version (F-8) |
| U-9 | §16 30-day log retention | May be shorter than Indian rules require (section 10, point 6) | Adviser to confirm, then set one figure |
| U-10 | §4.1 pause and status checked only on refresh | Up to 15 more minutes of access after withdrawal or dismissal | Per-request check for user status (A-6). Pause may stay "from next sign-in" as §6.1 says, but §4.1 ends it at refresh: pick one |

## 10. DPDP points for a qualified adviser

This is a list of questions, not legal advice. The government sites were not reachable from the build workspace, so I could **not** check any clause against its official text. Statements below are from memory and must be verified.

1. **Consent by tick-box for employees and surveyors.** An admin ticks the box about someone else. Is that valid consent from that person, or should another ground (for example employment-related use) and a notice apply? This decides the consent screens and what withdrawal means.
2. **Roles.** Is AVY the data processor and the customer company the data fiduciary? For which data is AVY itself the fiduciary (accounts, security logs)? Contracts depend on it.
3. **"Former user <short id>"** may still be identifiable data, because claim history, audit rows and emails remain. Is that enough for erasure, and on what ground is the history kept?
4. **Notice text and languages**, grievance contact, and how people use access, correction, erasure and nomination rights. The spec has withdrawal but no access, correction or complaint screens.
5. **Retention periods** for policies, claims, consent records and failed sign-ins (seeded unset). Also erasure in 35-day backups.
6. **Security logs.** I recall a 180-day requirement in the CERT-In Directions of April 2022 and a one-year requirement in the DPDP Rules 2025. Confirm both, their start dates, and whether they apply, before the 30-day setting is deployed.
7. **Breach notice** duties and deadlines to the Board, affected people and CERT-In. The runbook needs them.
8. **Outside India:** a customer's Google or Microsoft mailbox and surveyors abroad may move data out of ap-south-1. Does the residency promise need an exception in the contract?
9. **Aadhaar, health or injury details** in incident text or surveyor files. Should they be refused, masked or given stricter handling?

## 11. Security settings

Values marked "Proposed" are not in the spec and need acceptance. This table is the single place for them.

| Setting | Value | Source |
|---|---|---|
| Access token | 15 minutes | Spec |
| Refresh session | Idle 8 hours, absolute 24 hours per family. Code has 7 days and does not say which kind | Proposed |
| Concurrent sessions | 5 per user; the oldest ends | Proposed |
| Password | 12 to 128 characters, breached-list check, no product, company or alias words | Proposed |
| Sign-in backoff | After 5 failures per account in 15 minutes: 1 s doubling to 15 minutes. Per IP: 20 per minute | Proposed |
| Invite / reset link | 72 hours / 30 minutes | Spec / Proposed |
| Link code | 6 digits, 10 minutes, 5 tries per link, 5 sends | Spec for digits and tries; rest Proposed |
| Upload size | 25 MB, photos 10 MB; 200 MB and 2,000 entries when expanded | Spec; rest Proposed |
| Patch time | Critical 7 days, high 30 days, others 90 days | Proposed |

### Outbound connections

| From | To | Why |
|---|---|---|
| API | PostgreSQL, S3, SQS, KMS, Secrets Manager (create and replace only) | Core |
| Worker | The same, clamd, SES, Google and Microsoft APIs | Jobs and mail |
| Worker | Customer SMTP and IMAP hosts, ports 465, 587, 993 | **User-supplied address**, see C-1 |
| clamav | ClamAV signature mirror, 443 | Updates |
| Browser | App, API, files bucket | No third-party scripts, fonts or analytics |

### Data classes

| Class | Examples | Rules |
|---|---|---|
| Secret | Passwords, TOTP seeds, tokens, keys, mailbox credentials | Hash, KMS or Secrets Manager. Never in logs, audit, URLs or responses |
| Personal | Names, emails, phones, incident text, mail headers and bodies, photos | Column or object encryption, masked in audit, consent or other ground, retention rule |
| Confidential | Policies, claims, values, documents | RLS, storage encryption, audited download, 5-minute URLs |
| Internal | Insurers, policy types, approved templates | Signed-in users only |

Farhan Qureshi, Security & Compliance Lead
