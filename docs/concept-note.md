# Insurance claims portal concept note

Dec 14, 2026 · @Sachin

## Summary

Avy proposes Insure-IT, a SaaS portal for Indian manufacturing companies that holds their industrial insurance policies, links them to live ERP data, and runs the claim from incident to settlement. The buyer is the manufacturing company itself, not the insurer or broker. We start with SAP and keep the core ERP-agnostic, with file upload as a parallel route for ERPs that cannot be connected.

The portal answers two questions every plant head and CFO faces: are we correctly insured today, and if something goes wrong at a plant, can we file and win the claim fast?

**Brand.** The product is Insure-IT. Its mascot is Professor Sure, an owl in a hard hat, glasses and hi-vis vest. He appears on the sign-in page, as the logo mark, and in helper messages such as reminders and confirmations.

## The problem

Manufacturers carry several policies (fire, stock, marine, machinery breakdown, loss of profits), but these usually live as PDFs with finance or the broker. Nobody checks them against actual asset and stock values.

- **Under- or over-insurance goes unnoticed.** Stock and asset values move every month; sums insured are set once a year.
- **Claims start slowly.** After a fire or flood, teams spend weeks pulling stock values, asset registers and invoices that already sit in the ERP.
- **Deadlines get missed.** Intimation and document timelines differ by policy and insurer, and are tracked on email and memory.
- **The back-and-forth is untracked.** Insurers and surveyors raise repeated queries; there is no single record of what was asked, sent, and when.

## Proposed solution

One portal, owned and used by the manufacturing company, with three jobs:

1. **Policy register** — every policy with its type, insurer, sum insured, deductible, period and claim timelines, mapped to the plants, storage locations and asset classes it covers.
2. **Coverage check** — live asset and stock values from the ERP compared with sums insured, flagging under- or over-insurance by plant.
3. **Claim assist** — incident reporting, an ERP snapshot as on the incident date, document checklists and templates, deadline tracking, query tracking, and email to the insurer sent and logged from the portal.

**Why the company and not the insurer:** the company owns both the risk and the ERP data, and feels the pain of a slow or rejected claim. Insurers have little reason to buy a tool that strengthens the claimant's file.

## Policy types and ERP data feeds

The policy type chosen when a policy is created decides which ERP feeds apply. Six feeds cover the ERP-linked policies.

| Policy type | ERP data used | Feeds |
| --- | --- | --- |
| Fire and allied perils | Asset values, stock values by plant and storage location | Org master, Fixed assets, Inventory |
| Stock floater / declaration | Monthly stock valuation (RM, WIP, FG) | Org master, Inventory |
| Marine cargo and transit | Purchase orders, goods receipts, deliveries, billing, import/export documents | Logistics |
| Machinery breakdown, electronic equipment | Asset register, maintenance and breakdown history | Fixed assets, Maintenance |
| Loss of profits / business interruption | Gross profit, sales, fixed costs, production | Financials |
| Goods in process | WIP values from production orders | Inventory |

Product liability and recall link only partly (batch and customer traceability). Workmen's compensation and group health need HR or payroll data and stay register-only for now.

Each feed runs in two modes: a **scheduled sync** that keeps sums insured and declarations current, and an **as-on-date snapshot** frozen at the incident for the claim.

**Two ways in: API or file upload.** Every feed can be filled either through an ERP connector (SAP first) or by uploading a file, for companies on Tally, Busy, Oracle or any ERP where integration is not possible, and for SAP customers before their API link is approved.

- **Standard templates per feed** (Excel/CSV) with fixed columns: plant, storage location, category, quantity, value, as-on date.
- **Saved column mapping**, so a company’s own ERP export can be uploaded every month without reformatting.
- **Validation before load**: unknown plant codes, missing values and duplicates are reported row by row; nothing loads until the file is clean.
- **Logged like a sync run**: who uploaded, when, as-on date and record count, so the audit trail is the same as for the API.
- **Chosen per feed, not per company**: assets can come from SAP while stock comes by upload.

For upload-only feeds, values are as current as the last upload. The portal sends monthly reminders and flags stale data on the coverage check. At an incident it uses the latest upload before the incident date and asks for a fresh as-on-date upload for the claim. Settlement is confirmed manually where there is no API.

## Key capabilities

**Roles and hierarchy.** Same tiers as AVY Engage: platform admin, group admin, company admin, then company users by role. Each company configures who reports incidents, who verifies, who files with the insurer, and the escalation steps, per plant. Full setup under Users, access and security.

**Shared template library.** A master checklist of claim documents exists per policy type, with insurer-specific overrides. Admins upload the actual blank forms against it, so users download them from the portal. When any customer uploads a newer version of an insurer's form, it becomes available to all customers after platform admin approval. Only blank templates are allowed, older versions are archived, and affected companies are alerted.

**Incident reporting.** Built standalone now, designed to map onto BEAM Safety later. An incident records plant, location, date and time, type and photos; the portal suggests which active policies apply and takes the ERP snapshot.

**Deadlines.** Each policy carries intimation, document and survey timelines. The platform suggests defaults; the admin enters the final values from the policy wording when creating the policy. Reminders escalate through the configured hierarchy.

**Claim lifecycle and queries.** The insurer and surveyor have no login. The coordinator records each insurer-side step (surveyor appointed, survey done, assessment, settlement) with documents as proof. Every insurer request is a tracked query with due date and owner, and the portal counts days spent on each side.

**Email from the portal.** Each claim stores insurer, surveyor and broker emails. Documents are sent from a claim-specific address, so replies return into the claim. As an option, a company can connect its own Google Workspace, Microsoft 365 or other mail service (SMTP/IMAP): mail then goes from the company’s own domain and replies are read back into the claim. Large files go as expiring, recipient-locked download links. Every send, reply and download is logged.

**Settlement.** The settlement amount is matched to the incoming payment in SAP.

**Notifications and themes.** A notification bell on every page shows reminders, deadlines and claim updates in the portal, alongside email. Light and dark mode follow the device setting by default, and each user’s choice is remembered.

## Users, access and security

The portal is a separate application built on the AVY Engage pattern: the same admin tiers and row-level security (RLS) at every tier, with its own database and logins. Engage’s audit-log and soft-delete rules carry over.

| Tier | Created by | Sees | Can do |
| --- | --- | --- | --- |
| Platform Admin (AVY) | Seeded at launch | Groups, companies, subscriptions; company data only during a support grant | Creates groups, activates subscriptions, approves shared templates; edits company data only if the grant allows |
| Group Admin | Platform Admin | All companies in its group: policies, claims, documents, dashboards | Creates companies and Company Admins; views and edits policies and claims of its companies; grants support access |
| Company Admin | Platform or Group Admin | Own company | Sets up plants, users, roles and policies; grants support access |
| Company users | Company Admin | What their roles allow; plant reporters see only their plants | Work by role |

Company roles are built by the Company Admin from a fixed permission catalogue. The starting set:

- **Insurance coordinator:** policies, claims, queries and emails to the insurer
- **Plant reporter:** reports incidents for assigned plants only
- **Finance:** premiums, stock declarations, settlement confirmation
- **Management:** approves claim submissions and renewals; dashboards

**Time-limited support access.** Platform support sees no company data by default. A Group Admin (for its companies) or a Company Admin (for its own company) grants access, choosing read-only or read-and-edit and an end date up to 30 days ahead. Access ends automatically at expiry, can be revoked early, and every action during it is logged as support.

**Hosting.** AWS, Mumbai region only: data and uploaded documents stay in India.

## Security and standards

Insure-IT follows the AVY Engage rules on its own stack: React front end, Python FastAPI back end, Postgres with row-level security (RLS), hosted in AWS Mumbai.

**Carried over from Engage (all apply)**

- Multi-factor sign-in for all users; 15-minute access tokens, with company status checked on every refresh
- One sign-in page with a “Sign in as” dropdown (Company by default, Group, Platform), the alias where needed, and an eye icon to show the password
- Allowed email-domain list per company; generic mail domains blocked
- Soft delete only; audit log on every change, visible by tier
- One deliberate exception: Insure-IT serves a different purpose from Engage, so the Group Admin may view and edit its companies’ policies and claims (in Engage, admins never transact)

**Row-level security**

- Every table carries group and company IDs; RLS decides access in the database, not only in the app
- Support access is checked inside the RLS policy against an active grant and its end time
- Plant reporters are limited to their plants by RLS
- The shared template library has its own policy: all read approved blank forms; only the Platform Admin approves
- Automated tests try to read every table and file as another tenant; any success fails the build

**Files and email**

- Files kept by group and company in a private, encrypted AWS bucket; downloads only by short-lived links issued after the database check
- Allowed file types and size limits; virus scan before a file can be used; Excel uploads read without formulas or macros
- PDFs built from fixed server templates, never from user-edited HTML
- Claim email addresses use random tokens; secure download links expire, need a one-time code, and are rate-limited
- ERP credentials in AWS Secrets Manager; each sync runs as a least-privilege service user

**Code standards and VAPT readiness**

- Strict TypeScript, linting and formatting enforced in CI
- Dependency and secret scanning on every commit
- OWASP ASVS level 2 checklist mapped to each build step’s done criteria
- Every change through the GitHub repo; no direct database edits

**Data protection (DPDP Act)**

- **Encrypted in the database:** personal data (names, emails, phone numbers, claim contacts) is encrypted at column level, on top of storage encryption, with keys in AWS KMS
- **Consent on save:** whenever a user or company record holding personal data is created or changed, a consent box must be ticked; the portal records who consented, to which notice version, for what purpose, and when
- **Consent withdrawal:** a person can withdraw consent from their profile or through the Company Admin; the withdrawal is recorded, processing for that purpose stops, and their name, email and phone are anonymised, while claim and policy history stays for the insurer and for legal retention
- **Retention:** each record type has a retention period; insurance records are kept for the legally required years, then personal data in them is anonymised
- **Minimal data:** name, email and phone held only in the users table; other records refer to user IDs

## Documents, PDFs and reminders

**Document vault.** Every policy, claim and company keeps its attachments in one place, so nobody searches mail or shared drives. Categories are fixed by the platform (proposed list, to confirm):

| Attached to | Categories |
| --- | --- |
| Policy | Schedule and wording, endorsements, premium receipts, renewal notice |
| Claim | Claim form, surveyor reports, insurer letters, photos, supporting invoices, settlement letter |
| Company | Fire NOC, factory licence, pollution consent, valuation reports, other statutory certificates |

Company documents can carry an expiry date, which feeds the reminders below.

**PDF outputs.**

- **Claim templates**, blank or pre-filled with the claim’s data
- **Insurance letters**, on the company’s logo: intimation of loss, claim cover letter listing enclosed documents, stock declaration (values from SAP or upload), endorsement request
- **Insurance folio register**, per company, filtered by plant and period: premiums paid and due, claims and settlements, endorsements and changes, renewal history

**Policy type, premiums and reminders.** Each policy is marked with its type, renewal date and premium frequency (annual, half-yearly, quarterly or monthly), which builds an instalment schedule. Reminders go by email and in-portal at 60, 30, 15 and 7 days before each renewal, premium instalment and company document expiry, and repeat until marked done.

## Architecture principles

- **Multi-tenant SaaS.** Every record belongs to one company; the template library is the only cross-customer data, and holds blank forms only. RLS enforces platform, group and company scope in the database. Hosted on AWS, Mumbai region.
- **ERP-agnostic core.** The portal keeps its own neutral model for plants, assets, stock, documents and financials. SAP is the first connector; Tally, Oracle and others plug in later without changing the core. File upload fills the same model wherever no connector exists.
- **Frozen snapshots.** Incident snapshots are copies, so later ERP syncs never change the values on a claim.
- **Shared email domain, unique addresses.** Each claim gets an address built from a random token, so inbound replies route to exactly one tenant and claim. Customers can instead connect Google Workspace, Microsoft 365 or another mail service (SMTP/IMAP); access tokens are kept in AWS Secrets Manager and can be revoked by the Company Admin.
- **BEAM-ready.** The incident model is designed to map onto BEAM Safety when the two are integrated.
- **Full audit trail.** Every status change, document, email and download is logged.

## Phasing

1. **Phase 1 — fire and stock.** Users and access setup, policy register with premium schedules and reminders, document vault, PDF letters and folio register, template library, incident reporting, full claim and query workflow, email from the portal. Feeds by file upload first: organisation master, fixed assets, inventory valuation. The connector slot for APIs is built in. Delivers the coverage check for fire and stock policies, which nearly every manufacturer holds.
2. **Phase 2 — wider cover.** SAP API connectors for the phase 1 feeds, then logistics, maintenance and financials feeds, adding marine, machinery breakdown and loss of profits. Settlement matching to SAP payments.
3. **Later.** A second ERP connector, BEAM Safety integration, and dashboards for loss history and claims ratio by plant.

Phase 1 is written up as a single build specification for Claude Code (INSURE-IT\_BUILD\_SPEC.md), covering build, tests and AWS deployment in one run.

## Open questions for partners

- [ ] Pricing model: per company, per plant, or per policy?
- [ ] Which second ERP to target after SAP?
- [ ] Pilot customers: which existing Avy clients could run phase 1?
- [ ] Should insurers or brokers get any later role, such as a direct API?
- [ ] Build team, timeline and budget for phase 1.

* [ ] Retention period for claim, policy and user records under the DPDP Act.
* [ ] Confirm the fixed document categories.

- [ ] Check that AWS email receiving is available in the Mumbai region, so insurer replies also stay in India.

## Appendix: data model

Entities marked (P) are platform-level masters; all others belong to one company.

### 1. Tenancy and access

| Entity | Key fields | Links to |
| --- | --- | --- |
| Group | group ID, name, alias, status | Companies |
| Company | company ID, name, alias, ERP type, subscription status | Group |
| Plant | plant ID, ERP plant code, name, address | Company |
| Storage location | ID, ERP code, name | Plant |
| User | user ID, name, email, tier (platform / group / company), status | Group or Company |
| Role (company) | name, permissions from the fixed catalogue | Company |
| Role assignment | user, role, plants (for plant reporters), escalation level | User, Role, Plant |
| Support access grant | granted by, scope (group or company), mode (read-only / read-and-edit), start, end, revoked at | Group or Company |

### 2. Policy register

| Entity | Key fields | Links to |
| --- | --- | --- |
| Policy type (P) | code, name, ERP feeds needed | Checklist items |
| Insurer (P) | name, IRDAI reg. no, default claims email | Policies, Templates |
| Timeline default (P) | policy type, insurer, suggested intimation / document / survey days | Policy type, Insurer |
| Policy | policy no, type, insurer, broker, period, renewal date, sum insured, deductible, premium, premium frequency, final intimation / document / survey days | Company, Insurer |
| Policy coverage | policy, plant / storage location / asset class, basis (stock or asset), sum insured | Policy, Plant |

### 3. ERP data

| Entity | Key fields | Links to |
| --- | --- | --- |
| ERP connection | ERP type, source per feed (API / file upload), endpoint, credentials ref, sync schedule | Company |
| Upload template (P) | feed, version, column definitions, sample file | Feed |
| Column mapping | feed, source column, portal field, saved by | ERP connection, Upload template |
| Sync run | feed, source (API / upload), file, uploaded by, as-on date, records, status, errors | ERP connection |
| Asset | ERP asset no, class, description, acquisition value, book value | Plant |
| Stock valuation | storage location, category (RM / WIP / FG), quantity, value, as-on date | Plant |
| Incident snapshot | feed, as-on date, source sync run, frozen asset and stock values | Incident |

### 4. Template library

| Entity | Key fields | Links to |
| --- | --- | --- |
| Checklist item (P) | policy type, insurer (blank = master), document name, mandatory flag, claim stage | Policy type, Insurer |
| Template (P) | checklist item, insurer, current approved version | Checklist item |
| Template version (P) | version no, file, uploaded by company, status (pending / approved / archived), approved by, date | Template |

### 5. Incident and claim

| Entity | Key fields | Links to |
| --- | --- | --- |
| Incident | plant, storage location, date and time, type, description, photos, reported by, status, BEAM ref (future) | Plant, User |
| Incident–policy link | suggested or confirmed | Incident, Policy |
| Claim | insurer claim no, claim email token, amount claimed / assessed / settled, status | Incident, Policy |
| Claim contact | role (insurer / surveyor / broker), name, email | Claim |
| Claim status history | from status, to status, date, changed by | Claim |
| Claim deadline | type (intimation / documents / survey), due date, met date, reminder level | Claim |
| Claim document | checklist item, file, version, uploaded by, date | Claim, Checklist item |

### 6. Query tracking

| Entity | Key fields | Links to |
| --- | --- | --- |
| Query | raised by, raised date, description, due date, owner, status, days with us, days with insurer | Claim |
| Query document | document supplied in response | Query, Claim document |

### 7. Communication and settlement

| Entity | Key fields | Links to |
| --- | --- | --- |
| Email message | direction (in / out), from, to, CC, subject, body, timestamp | Claim, Query |
| Secure link | token, documents, recipient email, expiry, OTP lock, download log | Email message |
| Settlement | amount, date, ERP payment doc ref, match status | Claim |
| Audit log | entity, action, user, timestamp | All |

### 8. Documents, reminders and PDFs

| Entity | Key fields | Links to |
| --- | --- | --- |
| Document category (P) | attached to (policy / claim / company), name, expiry tracked | Documents |
| Document | category, file, version, expiry date, uploaded by, date | Policy, Claim or Company |
| Premium instalment | policy, frequency, instalment no, due date, amount, paid date, payment ref | Policy |
| Reminder | type (renewal / premium / document expiry), due date, lead days, channel, sent at, done at | Policy, Premium instalment or Document |
| Letter template (P) | type (intimation / claim cover / stock declaration / endorsement), layout version | Generated PDF |
| Generated PDF | type (template / letter / folio register), filters, generated by, date, file | Claim, Policy or Company |
| Consent notice (P) | version, purpose, text, effective date | Consent records |
| Consent record | person, notice version, purpose, given at, record changed, withdrawn at, withdrawal route | User or claim contact, Consent notice |
| Retention rule (P) | record type, retention years, action at end (anonymise / delete) | All record types |
| Email connection | company, provider (Insure-IT / Google / Microsoft 365 / SMTP-IMAP), sending address, token ref, status, connected by | Company, Email message |
