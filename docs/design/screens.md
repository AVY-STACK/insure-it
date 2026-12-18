# Screen build specs

Every screen in section 12 of `docs/INSURE-IT_BUILD_SPEC.md`. Components, formatting and generic states are in `components.md`. Copy in quotes is final; `{braces}` are values. **Q-n** points to the open questions at the end; the text there says what to build until it is answered.

## Defaults, stated once

- **1440:** 240 px nav, 64 px top bar, content max 1200 px, 32 px page padding, 24 px between cards. Forms max 720 px in one column, with short pairs side by side.
- **390:** one column, 16 px padding, 16 px between cards. The form's main button sits in a bar stuck to the bottom. Works at 360 px.
- **List screens** use the Table and list component: search, filters, sort, Previous and Next, Excel export, cards on phones. Entries below name only the specifics.
- **Page loading:** title at once, skeletons shaped like the content.
- **Page error:** "Could not load {thing}. Check your connection and try again." with "Try again".
- **Not found, or outside the user's access:** one message for both, so nothing leaks: "We could not find this page. It may have been removed, or you may not have access." with "Go to dashboard".
- **Save failed:** "Could not save. Your changes are still here. Try again."
- **Changed by someone else:** "Someone else changed this record. Reload to see the latest version." with "Reload".
- **Session ended:** back to Sign in with "Your session has ended. Sign in again."
- **Who sees it** names permissions from spec 6.2. Company Admin and Group Admin access is per Q-1.

---

# Public

All share a layout: 1440 is two halves, Professor Sure on `nav` at the left and the form (max 400 px) on `surface` at the right. 390 is the logo, then the form. The theme toggle is top right. No app navigation.

## P1 Sign in

- **Purpose:** one entry for all three tiers. **Who:** anyone.
- **Fields:** Sign in as (Company by default, Group, Platform); Company alias or Group alias (hidden for Platform; uppercases as typed, max 10); Email; Password with eye icon. Changing the tier clears the alias and password and keeps the email.
- **Copy:** h1 "Sign in to Insure-IT". Button "Sign in". Link "Forgot password?".
- **Code step:** h1 "Enter your code". "Open your authenticator app and enter the 6-digit code." Field "6-digit code". Button "Verify". Links "Use a recovery code" and "Back to sign in". Recovery view: field "Recovery code", "Each code works once.", link "Use your authenticator app".
- **Loading:** "Signing in", "Checking code".
- **Errors**
  - Any wrong detail, including an inactive user: "Sign-in details are not correct."
  - Wrong code: "That code is not correct. Try the newest code in your app."
  - Wrong recovery code: "That recovery code is not correct or has been used."
  - Rate limited: "Too many attempts. Try again in {time}."
  - Only after password and code both pass: "Access for your company is paused. Contact your Group Admin.", "Your company's subscription is not active. Contact your Group Admin.", "Your group is not active. Contact AVY support."
  - Network: "Could not reach Insure-IT. Check your connection and try again."
- **Next:** first sign-in goes to P2. A password older than 90 days goes to P3's new-password form with "Your password is more than 90 days old. Set a new one to continue." Nothing else opens until it is done.

## P2 MFA setup

- **Purpose:** set up the authenticator app and save recovery codes. **Who:** every user, first sign-in. Cannot be skipped.
- **Step 1:** h1 "Set up two-step sign-in". "Every Insure-IT account needs this. Scan the QR code with an authenticator app." QR code, then "Cannot scan it?" showing the key as text with "Copy key". Field "6-digit code". Button "Verify".
- **Step 2:** h1 "Save your recovery codes". "Use one if you lose your phone. Each works once, and we will not show them again." 10 codes, "Copy codes", "Download codes". Checkbox "I have saved my recovery codes". Button "Finish".
- **390:** the key with "Copy key" comes above the QR code, because the phone cannot scan its own screen.
- **Error:** "That code is not correct. Check that your phone's time is set automatically, then try again."
- **Done:** Professor Sure, "You are all set." Button "Go to dashboard".

## P3 Forgot and reset password

- **Request:** h1 "Reset your password". Fields: Sign in as, alias, Email, as in P1 (an email is unique only within a company or group). Button "Send reset link". Always answers "If those details match an account, we have sent a reset link to the email address."
- **New password:** New password, Confirm password, both with eye icon and the rules (Q-2). Button "Set password". Then "Password changed. Sign in with your new password."
- **Errors:** "This reset link has expired or has been used." with "Send a new link". "The passwords do not match." "Choose a password you have not used recently." only if the API returns it.

## P4 Accept invite

- **Purpose:** a new user sets a password. **Who:** holder of an unused invite under 72 hours old.
- **Copy:** h1 "Welcome to Insure-IT". "You have been invited to join {company or group}." Email shown read-only.
- **Fields:** New password, Confirm password. Button "Create account", then P2.
- **Errors:** "This invite has expired or has been used. Ask your admin for a new one." No retry button, since the user cannot fix it.

## P5 Secure link (code and download)

- **Purpose:** an insurer, surveyor or broker downloads claim documents. **Who:** the named recipient, no account. Up to 7 days.
- **Layout:** one centred card, max 480 px, no owl panel, all widths. No claim details before the code is accepted.
- **Step 1:** h1 "Documents from {company}". "We will send a 6-digit code to {masked email}." Button "Send code".
- **Step 2:** field "6-digit code", button "Open documents", link "Send a new code".
- **Step 3:** files with name, size and "Download" each. "This link works until {date and time}."
- **Errors:** "That code is not correct. You have {n} attempts left." After 5: "Too many wrong codes. This link is now closed. Ask {company} for a new one." Expired or revoked: "This link is no longer available. Ask the sender for a new one." Before a code, all dead links get that same message without the company name.

## P6 Surveyor upload

- **Purpose:** a surveyor adds files to one claim. Upload only: no claim data and no existing files. **Who:** as P5. Same steps 1 and 2, h1 "Send documents to {company}".
- **Step 3:** File upload component, several files. Button "Send files", off until at least one file has uploaded: "Add at least one file." Then "Files sent. {company} can use them once the virus check is done."
- **390:** adds "Take photo".
- **Errors:** as P5 and the upload component. If the link expires midway: "This link expired before {file} finished. Ask {company} for a new one."

---

# Company

Nav order: Dashboard, Policies, Incidents, Claims, Templates, Data sources, Company documents, Users and access. Items without permission are hidden.

## C1 Company dashboard

- **Purpose:** are we insured correctly, and what needs doing now? **Who:** `reports.view`. Others land on C5 (plant reporters) or the first screen they may open.
- **1440:** owl tip across the top; 4 KPI cards; coverage by plant (two thirds) with upcoming deadlines (one third); open claims below.
- **390:** tip, KPIs 2 by 2, deadlines, open claims, coverage.
- **KPI cards:** Active policies. Sum insured against current value (both figures, as-on date). Open claims. Deadlines in 7 days.
- **Tip:** the single highest-priority item from the API, with a link. Ordering is Q-3. With none: "All in order today. Nice and safe!"
- **Coverage by plant:** Plant, Sum insured, Current value, Result, As on. Links to the policy's coverage.
- **Open claims:** Claim no., Plant, Stage, With. **Upcoming deadlines:** what, claim or policy, due, chip.
- **Empty:** new company: owl, "Welcome to Insure-IT", "Add your first policy to see your cover here.", "Add policy". Card level: "No open claims. Nice and safe!", "No deadlines in the next 7 days.", "Upload asset and stock data to check your cover." with "Go to Data sources".
- **Error:** per card, so one failure never blanks the page.

## C2 Policies list

- **Who:** `policies.view`.
- **Columns:** Policy no., Type, Insurer, Plants, Period, Sum insured, Renewal, Coverage, Status. **Filters:** type, insurer, plant, status (Q-4). **Sort:** renewal (default, soonest first), policy no., sum insured. **Search:** "Search by policy no. or broker".
- **Actions:** "Add policy" (`policies.edit`); "Export to Excel"; "Folio register" (`reports.view`).
- **Folio register dialog:** Plant, Policy, Period from, Period to; sections, all ticked: Premiums paid and due, Claims and settlements, Endorsements and changes (Q-5), Renewal history. Button "Create PDF". While running: "Creating your PDF. You can carry on." Then "Folio register ready" with "Download".
- **390 card:** policy no., coverage chip, type and insurer, sum insured, renewal date.
- **Empty:** "No policies yet", "Add a policy to track its cover, premiums and renewal.", "Add policy". Without `policies.edit`: "Your insurance coordinator can add one."

## C3 Policy detail

- **Who:** `policies.view`. Each action needs its own permission.
- **Header:** policy no., type, insurer, status. Actions: "Edit policy" (`policies.edit`), "Create PDF" menu: Stock declaration (stock-basis policies), Endorsement request (only with a coverage gap).
- **Summary cards:** Sum insured; Current value with as-on date; Deductible; Renewal date.
- **1440:** tabs under the summary, all inside two-column cards. **390:** the same tabs as a select, one column.
- **Coverage:** Plant, Storage location, Asset class, Basis, Sum insured, Current value, Coverage bar, Result, As on. Results: Under-insured "Value is above the sum insured by {amount}."; Near limit "Value is at {n}% of the sum insured."; Adequate; Over-insured "Sum insured is {n}% of the value."; No data "No uploaded data for this plant.". Stale data shows its chip beside the result. Register-only types show "This policy type is not linked to ERP data, so cover is not checked."
- **Premiums:** No., Due date, Amount, Status, Paid on, Payment reference, Receipt. "Record payment" (`premiums.record`): Paid on, Payment reference, Receipt file. Button "Save payment".
- **Reminders:** type, due date, next send, "Mark as done" (Q-6). Once done: "Done on {date}".
- **Documents:** grouped by Schedule and wording, Endorsements, Premium receipts, Renewal notice. Name, version, date, scan status, "Download", "Upload new version" (`documents.upload`).
- **Claims:** Claim no., Incident date, Stage, Claimed, Settled.
- **Details:** broker, period, premium total, frequency, the three time limits, coordinator, insurer claims email.
- **Empty per tab:** "No coverage lines yet. Add them to check this policy's cover." "No premium schedule yet." "No reminders due." "No documents in this category." "No claims on this policy. Long may it last!"

## C4 Create or edit policy

- **Who:** `policies.edit`. A page with one form in five cards, not a wizard. 1440 adds a section list at the left.
1. **Policy:** Policy no.; Policy type; Insurer; Broker (optional); Period from; Period to; Renewal date; Coordinator; Insurer claims email (prefilled from the insurer). Under type: "Checks cover using {feeds} data." or "Register only. Cover is not checked."
2. **Amounts:** Sum insured; Deductible; Premium total; Premium frequency.
3. **Claim time limits:** Intimation days; Document days; Survey days. "Filled in from standard values. Check them against your policy wording." With no default, blank: "No standard value. Enter the days from your policy wording."
4. **Coverage** (hidden for register-only types): rows of Plant, Storage location (optional), Asset class (optional, asset basis only), Basis, Sum insured; "Add line", "Remove". Shows the running total against the policy sum insured. A difference is a warning, not a block: "Coverage lines add up to {a}. The policy sum insured is {b}."
5. **Premium schedule:** generated from frequency, period and total; due date and amount editable. If frequency or total changes later: "Rebuild the schedule? Your edits to unpaid instalments will be replaced." Paid rows are locked.
- **390:** coverage and schedule rows become cards.
- **Actions:** "Save policy", "Cancel". Leaving dirty: unsaved-changes dialog.
- **Errors:** "{Field} is required." "Period to must be after period from." "Enter a sum insured above ₹0." "Enter whole days, 1 or more." "Instalments add up to {a}. They must add up to the premium total of {b}." "Policy no. {x} already exists."
- **No insurers set up:** "No insurers are available yet. Ask AVY support to add yours."

## C5 Incidents list

- **Who:** `incidents.report` or `incidents.review`. Plant reporters get only their plants, from the API.
- **Columns:** Incident no., Date and time, Plant, Location, Type, Status. **Filters:** plant, type, status, date range. **Sort:** newest first. No description column, as it may name people. **Search:** "Search by incident no."
- **Actions:** "Report incident"; export. 390: "Report incident" fills the sticky bar.
- **Empty:** "No incidents reported", "A quiet day on the shop floor. Keep it that way!", "Report incident".

## C6 Report incident (phone first)

- **Purpose:** get an incident in within two minutes, one-handed. **Who:** `incidents.report`.
- **390 (and 360):** one column, one page, sticky "Report incident". Desktop is the same column, max 640 px.
- **Fields:** Plant (assigned only; preset when there is just one); Location (storage locations of that plant, Q-7); Date and time (defaults to now); Type as five large radio tiles: Fire, Water, Theft, Collapse, Other; What happened ("Describe the damage. Leave out people's names if you can."); Photos ("Take photo", "Choose from gallery").
- Photos start uploading at once. Submitting waits for uploads, not for virus checks.
- **Busy:** "Sending report". **Done:** owl, h1 "Incident {no.} reported", "Your insurance coordinator has been told. Stay safe." Buttons "View incident", "Report another".
- **Errors:** "Choose a plant." "Date and time cannot be in the future." "Choose a type." "Describe what happened." Photo failed: "1 photo did not upload. Try again or remove it." Network: "Could not send the report. Your details are still on this page. Try again."
- **No plants assigned:** "You have no plants assigned. Ask your Company Admin to add one."

## C7 Incident review

- **Who:** view with `incidents.report` or `incidents.review`; decide with `incidents.review`.
- **1440:** two thirds: details, photos, values at the time. One third, sticky: suggested policies, decision. **390:** details, photos, policies, values, with the decision in the sticky bar.
- **Values at the time:** "Frozen copy from data as on {date}." Book value and stock by category for the plant or location. Over 7 days old: warning "This data is {n} days older than the incident. A fresh upload as on {date} has been requested." with "Upload data" (`data.upload`). None: "There was no data for this plant before the incident. A fresh upload has been requested."
- **Policies:** suggested ones, each with insurer, sum insured, deductible. None: "No active policy covers this plant and location. You can still choose one."
- **Open claim dialog:** Policy (one), "Open claim". Then owl, "Claim {no.} opened", "Tell the insurer by {date}.", "Go to claim".
- **Close without claim dialog:** Reason (required), "Close incident".
- **After the decision:** "Claim {no.} opened by {name} on {date}" or "Closed without a claim on {date}. Reason: {reason}".

## C8 Claims list

- **Who:** `claims.work`, `claims.approve_submission`, `claims.confirm_settlement` or `reports.view`.
- **Columns:** Claim no., Insurer claim no., Incident date, Plant, Policy, Stage, With, Next deadline, Claimed. **Filters:** stage, with (us, insurer), plant, insurer. **Sort:** next deadline first. **Search:** "Search by claim no. or insurer claim no."
- **Actions:** export. Claims are opened from an incident, so there is no "Add". 390: cards open C10.
- **Empty:** "No open claims. Nice and safe!", "Claims you open from an incident show here."

## C9 Claim workspace

- **Who:** as C8. `claims.work` edits. Others read, and act only on their own step.
- **Header:** claim no., insurer claim no. (editable), policy, plant, incident link, "With us" or "With insurer" chip. Actions: "Change stage", "Send email" (`claims.email`).
- **1440:** stage tracker, three deadline cards and the side counter in one row, then tabs; right rail (320 px) with contacts, amounts and latest activity. **390:** opens C10, with "Open full claim" giving these tabs one under another.
- **Side counter:** "With us 12 days · With insurer 9 days". How it counts is Q-8.
- **Change stage dialog:** New stage, Note (optional), "Change stage". Allowed moves are Q-9. Closed needs an extra confirm: "Close this claim? Open queries: {n}."
- **Tabs**
  - **Queries:** No., Raised by, Raised on, Description, Due, Owner, Status, Days with us, Days with insurer. "Log query": Raised by (Insurer, Surveyor), Raised on, Description, Due on, Owner; button "Log query". Inside a query: change owner or due date, "Attach documents" (clean claim documents or a new upload), "Reply and close", which opens the composer with the documents attached. The query closes only once the mail is sent. Empty: "No queries logged. When the insurer or surveyor asks for something, log it here."
  - **Documents:** checklist rows: Document, Required or Optional, Stage, Template ("Download"), File, Status, "Upload". Then "Other claim documents" by category. Progress: "7 of 10 required documents ready".
  - **Submission,** at the top of Documents: "Ready for approval" (`claims.work`), then "Prepared by {name} on {date}. Waiting for approval." Approver sees "Approve submission" with a confirm: "Approve this document pack? It can then be sent to the insurer." The preparer sees it disabled: "You prepared this pack, so someone else must approve it." Missing files: "3 required documents are missing: {names}." Done: owl, "Pack approved. It can now be sent to the insurer." Sending back and later changes are Q-10.
  - **Values at the time:** the frozen snapshot, as C7. "These values do not change when new data is uploaded."
  - **Letters:** Intimation of loss, Claim cover letter, with "Create PDF"; pre-filled templates where mapped; earlier PDFs with date and "Download".
  - **Email:** thread list: direction, from or to, subject, time, linked query, status. Opens in place as plain text, never rendered as HTML. "The insurer can reply to {claim address}." or, if send-only, "Replies: via connected mailbox". Empty: "No emails yet. Mail you send from this claim shows here."
  - **Settlement:** Amount claimed, Amount assessed, Amount settled. "Confirm settlement" (`claims.confirm_settlement`): Amount, Date, Payment reference. Done: owl, "Settlement of {amount} confirmed." Others: "Finance confirms the settlement."
  - **History:** stage changes with who, when and note.
- **Email composer** (672 px dialog, full screen on phones): To (claim contacts), CC (coordinator, preset), Subject, Message, Query (optional), Attachments. Over 10 MB each or 20 MB in total: "These files are too large to attach. {Recipient} will get a secure link instead. It needs a code and works for {n} days." Link life: 1 to 7 days. One link per recipient. Files still being checked cannot be picked: "Checking for viruses". The pack before approval: "The document pack needs approval before it can be sent." Busy "Sending", done "Email sent to {n} people", failed "The email was not sent. Your message is still here. Try again."
- **Contacts:** role, name, email, phone. "Add contact" and "Edit" include the consent box. "Request files from surveyor" creates the P6 link: surveyor contact, link life 1 to 7 days, "Send link". Then "Link sent to {name}. It works until {date}." Live links are listed with "Revoke". Empty: "No contacts yet. Add the insurer's email to send the first letter."

## C10 Mobile claim status

- **Purpose:** see where a claim stands and send papers from the floor. **Who:** as C9. Default claim view below 768 px.
- **Order:** claim no. and chip; "Stage 3 of 7: Survey"; "Your query" card (number, text, due date, "2 of 4 documents added", Q-11); deadlines as three compact rows; latest activity (5 items); "Open full claim".
- **Sticky:** "Scan papers" (`claims.work`) opens the camera, adds pages to the open query, shows each file's state. More than one open query: "Which query are these for?" Done: "{n} files added to {Q1}."
- **Empty:** "No query is assigned to you." "No activity yet." Scan papers with no open query: hidden.
- **At 1440:** not linked. The URL shows the same column, max 480 px.

## C11 Template library

- **Who:** all company users read. Uploading is Q-12.
- **Tabs:** Approved, Our submissions.
- **Approved columns:** Document, Policy type, Insurer ("All insurers" for the master), Version, Approved on. **Filters:** insurer, policy type. Actions "Download", "Upload newer version".
- **Upload dialog:** document shown read-only, File (PDF or DOCX), "Upload blank forms only. Do not include names, policy numbers or any filled-in details. Other companies will see the form, but not who sent it." Button "Send for approval". Then "Sent for approval. We will tell you the result."
- **Our submissions:** Document, Version, Sent on, Status, Note. Rejected rows show the reviewer's note in full.
- **Empty:** "No templates yet", "Approved claim forms will show here." Submissions: "You have not sent any templates."

## C12 Data sources

- **Who:** `data.upload` acts; Company Admin manages. Feeds: Organisation (plants and storage locations), Assets, Inventory.
- **Feed table (cards on phones):** Feed, Plants ("All plants" or names), Source "File upload", Last update, As on, Records, Status (`Synced`, or `Stale · {n} days` from 35 days). Actions "Upload file", "Blank template", "Current data". No API option is shown, as it is not built.
- **Upload flow,** its own page, steps in an `ol`:
  1. **File:** Feed (preset), Plant scope, As-on date, File ("XLSX or CSV, up to 25 MB").
  2. **Match columns:** each portal field with a select of the file's columns and the first 3 values; saved matches prefilled: "We used your last column match. Check it." Required fields unmatched: "Match a column to {field}." Button "Check file".
  3. **Check:** "Checking {n} rows". Leaving is safe; a notification follows.
  4. **Result.** Clean: "All {n} rows are valid. Nothing has been loaded yet." Button "Load data". Then owl, "{n} records loaded, as on {date}." Not clean: "{n} of {total} rows have errors. Nothing was loaded." First 50 errors (Row, Column, Problem), "Download error report", "Upload corrected file".
- **Problem text:** "{Column} is missing." "Plant {code} is not set up." "Storage location {code} is not set up in plant {code}." "{value} is not a number." "{value} is not a date." "Same item and location as row {n}."
- **File errors:** "This file uses an old template. Download the current one and try again." with the button. "Files with macros are not accepted. Save it as XLSX." "This file has no rows."
- **History:** Feed, As on, Uploaded by, When, Rows, Status, error report. Empty: "No uploads yet."
- **Empty:** owl, "No data yet", "Start with Organisation, so we know your plants and storage locations.", "Upload file".
- Editing plants and storage locations by hand is Q-13.

## C13 Users and access

- **Who:** Company Admin for all tabs. Six tabs, a select on phones.
- **Users:** Name, Email, Roles, Plants, Status. Filters: role, plant, status. "Add user" opens C14. Row menu: "Edit", "Send invite again" (invited only), "Deactivate", "Withdraw consent". Phone numbers stay off the list and out of the export. Last admin: "This is the only active admin. Add another before you remove this one." Above the table, "Allowed email domains": chips, "Add domain". None set: "Add an allowed email domain before you add users." Generic: "{domain} is a public email service. Use your company domain." Removing a domain in use is Q-14.
- **Roles:** 1440: grid with permissions down, roles across, checkboxes, sticky first column. 390: pick one role, then a checkbox list. "Add role" (name), "Save roles", "Discard". `incidents.report` shows "Assigned plants only". A role in use on delete: "{n} people have this role. Give them another role first."
- **Support access:** grants with Mode, From, Ends, Reason, Granted by, Status. "Give access": Mode (Read only, Read and edit), Ends (max 30 days ahead), Reason. Warning for edit: "AVY support will be able to change your data until this ends." Button "Give access". "End access now" with a confirm. Empty: "No support access given. AVY cannot see your data."
- **Audit log:** When, Who, Support marker, Action, Record, IP address. Filters: date range, person, action, record type. Opening a row shows before and after with personal fields masked. Never editable. Empty with filters only.
- **Email:** "Insure-IT address" (default, "Working" or send-only text), or a connected mailbox: Microsoft 365, Google Workspace, Other (SMTP and IMAP). Other: sending address, SMTP host and port, IMAP host and port, username, password ("We will not show this again."). "Connect", "Send test", "Disconnect" ("Claim mail will go from the Insure-IT address again."). Results: "Test email sent to {address}." or "The test failed: {reason}." Expired: "{provider} disconnected us. Connect again to keep receiving replies." Not set up on the platform: chip `Not configured`, "This option is not available yet."
- **Privacy and consent:** Person, Purpose, Notice version, Given on, Withdrawn on. "Withdraw consent" for someone else uses the C16 panel plus Reason (optional) and "You are doing this for {name}."

## C14 Edit user with consent

- **Who:** Company Admin. Also used for new users, and by G3 and A11 with fewer fields.
- **Fields:** Name, Email, Phone, Roles (several), Plants (required for Plant reporter). Consent box per `components.md`. Phone is optional or required per Q-15.
- **After first sign-in:** personal fields are read-only: "Locked after first sign-in." "Correct details" unlocks them for a Company Admin: "This change is recorded in the audit log." and brings up the consent box.
- **Actions:** new: "Add user", then "Invite sent to {email}. It works for 72 hours." Edit: "Save changes".
- **Errors:** "Use an email address from {domains}." "This email already has an account in this company." "Choose at least one role." "Choose at least one plant."

## C15 My profile

- **Who:** every signed-in user, all tiers.
- **Cards:** Details (name, email, phone, read-only: "Ask your admin to correct these."); Roles and plants (read-only); Password ("Change password": Current, New, Confirm; "Last changed {date}. Change it by {date}."); Two-step sign-in (status; regenerating codes is Q-16); Appearance radios: "Match my device", "Light", "Dark", saved at once; "Email me notifications" switch: "You will still see them in Insure-IT."
- **Errors:** "Your current password is not correct." Failed theme or switch save: revert and toast "Could not save your choice. Try again."

## C16 My privacy

- **Who:** every signed-in user, all tiers.
- **Cards:** Your consents (Purpose, Notice version, Given on, "Read notice", "Withdraw"); Consent history.
- **Withdraw panel,** for "run insurance claims": h2 "Withdraw consent?" Then a list: "Your name, email and phone will be replaced with an anonymous ID." "Your sign-in will close straight away." "Policies and claims you worked on will stay, without your details." "This cannot be undone." Type WITHDRAW to confirm. Buttons "Withdraw consent" (destructive), "Keep my account". Then signed out: "Your consent has been withdrawn and your account is closed."
- **Last admin:** "You are the only active admin. Add another before you withdraw."
- **Empty history:** "No changes to your consents."

## C17 Company documents

- **Who:** `documents.upload` adds. Who may view is Q-17.
- **Columns:** Category, Name, Version, Expiry, Status, Uploaded on. **Filters:** category, expiring in 60 days, expired. **Sort:** soonest expiry first. Categories: Fire NOC, Factory licence, Pollution consent, Valuation reports, Other statutory certificates.
- **Upload dialog:** Category, File, Expiry date (if the category tracks expiry). "We will remind you 60, 30, 15 and 7 days before it expires." Button "Upload document". Row actions: "Download", "Upload new version", "Edit expiry".
- **Empty:** "No company documents yet", "Keep your Fire NOC, licences and consents here, and I will remind you before they expire.", "Upload document".

---

# Group

Nav: Overview, Companies, Group admins. Choosing a company in the switcher opens the company screens with the company nav. The top bar then reads "{Group} › {Company}".

## G1 Group overview

- **Who:** Group Admin.
- **1440:** KPI row (Companies, Total sum insured, Coverage gaps, Open claims); companies table; below, company access and support grants side by side. **390:** the same order in one column.
- **Companies table:** Company, Plants, Policies, Sum insured, Coverage gaps, Open claims, Renewals in 60 days, Data freshness. A name opens that company.
- **Support grants:** as C13, plus Scope ("Whole group" or one company) in "Give access".
- **Empty:** "No companies yet", "Add your first company to get started.", "Add company". Grants: "No support access given. AVY cannot see your companies' data."

## G2 Companies

- **Who:** Group Admin.
- **Columns:** Company, Alias, ERP type, Subscription (Requested, Active until {date}, Ended, None), Access (On, Paused). **Filters:** subscription, access.
- **Add company:** Name; Alias ("Letters and digits, up to 10. This cannot be changed later."); ERP type; first Company Admin (Name, Email, Phone, consent box) and that company's allowed email domain, since an empty list blocks users. Confirm: "Create {name} with alias {ALIAS}? The alias cannot be changed." Then "Company created. Request a subscription so people can sign in."
- **Request subscription:** confirm "Ask AVY to activate {company}?", "Send request". Then chip Requested.
- **Pause:** Reason (required). "People in {company} will lose access at their next sign-in or within 15 minutes. Nothing is deleted." Buttons "Pause company", "Cancel". **Unpause:** "Give {company} access again?", "Unpause company".
- **Errors:** "Alias {X} is already taken." "Use letters and digits only."
- **Empty:** as G1.

## G3 Group admins

- **Who:** Group Admin. Read-only until Q-18 is answered.
- **Columns:** Name, Email, Status, Last-admin note. Text: "AVY adds and removes Group Admins. Contact AVY support to make a change."
- **Empty:** not possible, since the viewer is one.

---

# Platform

Nav: Overview, Groups and subscriptions, Template approvals, Support grants; under "Setup": Insurers, Policy types, Checklist items, Letter templates, Consent notices, Retention rules; then Platform users, Audit log. **Who:** Platform Admin for all. No company business data outside a grant.

## A1 Platform overview

- **1440:** warnings first, then Groups and subscriptions (ending in 30 days first, Warning chip), Template approvals, Active support grants. **390:** one column.
- **Warnings:** "Retention periods are not set for {n} record types." with "Set retention rules". "No consent notice is published. Companies cannot save personal details." with "Publish a notice".
- **Empty per card:** "No subscriptions ending in the next 30 days." "No templates waiting." "No active support grants."

## A2 Groups and subscriptions

- **Groups:** Name, Alias, Status, Companies. "Add group": Name, Alias, first Group Admin (Name, Email, Phone, consent box). Same alias confirm as G2.
- **Subscriptions:** Group, Company, Status, Starts, Ends, Requested by. Filters: status, ending in 30 days. Actions: "Activate" (Starts today, Ends +1 year, both editable), "Renew" (new end date), "End" ("People in {company} will lose access within 15 minutes.").
- **Company Admins** are made by the Group Admin, or here only inside a read-and-edit grant (D-008).
- **Empty:** "No groups yet", "Add a group to bring your first customer on board.", "Add group". Subscriptions: "No subscription requests."

## A3 Template approvals

- **Queue columns:** Document, Policy type, Insurer, Sent on, Checks, Status. Submitting company: shown to Platform only, never elsewhere.
- **1440:** queue at the left, review panel at the right. **390:** the review is its own page.
- **Review:** "Download file", "Download current version", checks: File type, Virus check, Personal data ("None found" or "Needs manual check: {n} possible {emails, phone numbers, PAN, GSTIN}"). Matched values are not shown. Note (required to reject). "Approve", "Reject".
- **Approve confirm:** "Make this the current version? Every company using {insurer} and {type} will be told. Version {n} will be archived." If flagged, first tick "I have read the whole file and it has no personal data."
- **Done:** "Version {n} approved." or "Submission rejected. The company has been told."
- **Empty:** "Nothing to approve", "New forms sent by companies will show here."

## A4 Support grants

- **Columns:** Group, Company, Mode, Ends, Reason, Granted by, Status. Platform cannot create or extend a grant. "Open company" on active ones starts the session and banner.
- **Ended during use:** every page becomes "This support session has ended. Ask the company for access if you still need it." with "Back to platform". In read-only mode, edit actions are hidden.
- **Empty:** "No support grants", "Customers give access from their own account."

## A5 Insurers

- **Columns:** Name, IRDAI reg. no., Default claims email. "Add insurer", "Edit", "Remove" (soft delete): "Remove {name}? Existing policies keep it. New ones cannot use it."
- **Empty:** "No insurers yet", "Companies need at least one to add a policy.", "Add insurer".

## A6 Policy types and timeline defaults

- **Policy types:** Code, Name, Feeds (Organisation, Assets, Inventory), Register only. Choosing Register only clears and hides Feeds.
- **Timeline defaults:** Policy type, Insurer, Intimation days, Document days, Survey days. "Companies see these as a starting point and enter the final values." Duplicate: "There is already a default for this type and insurer."
- **Empty:** types are seeded. Defaults: "No timeline defaults yet. Companies will enter the days themselves."

## A7 Checklist items

- **Columns:** Policy type, Insurer ("All insurers" for the master), Document, Required, Stage, Template version. **Filters:** type, insurer. "Add item" uses the same fields.
- **Empty:** "No checklist items yet", "Add the documents each type of claim needs.", "Add item".

## A8 Letter templates

- **Columns:** Letter (the five types), Current version, Updated. Open: source in a monospace area, "Preview PDF" with sample values, "Save as new version". Older versions are read-only. 390: view and preview only, "Open on a larger screen to edit."
- **Errors:** "The template has an error on line {n}: {message}." Nothing saves.
- **Empty:** not possible, as all five are seeded.

## A9 Consent notices

- **Columns:** Version, Purpose, Effective from, Status (Draft, Current, Earlier). "New version": Purpose, Text, Effective from. "Publish" confirm: "Publish version {n}? People will be shown this text from {date}. It cannot be edited after that."
- **Seeded v1:** "To be approved by AVY legal." with a Draft chip. It cannot be published while it still holds that placeholder text: "Replace the placeholder text before you publish."
- Published state has no field in section 7.7 (Q-19).

## A10 Retention rules

- **Columns:** Record type, Years, At the end (Anonymise, Delete), Set by. Unset rows show "Not set" and sort first. Years and action save together.
- **Save confirm:** "Apply this rule? From the next daily run, {record type} records older than {n} years will be {anonymised or deleted}. This cannot be undone."
- **Banner while any is unset:** as A1. "Nothing is removed for record types that are not set."

## A11 Platform users

- **Columns:** Name, Email, Status. "Add platform user" and "Edit" use C14 without Roles and Plants. "Deactivate", with the last-admin rule.
- **Empty:** not possible, since the viewer is one.

## A12 Audit log

- As the C13 audit tab, plus Tier, Group and Company filters and columns. Actions in a support session carry a "Support" chip.
- **Empty with filters only.**

---

# Open questions

Each has an interim build rule, so nobody is blocked. None is a decision.

| # | Question | Build until answered |
|---|---|---|
| Q-1 | Do Company and Group Admins hold every permission in 6.2, including approving submissions and confirming settlements? The spec gives them policies and claims editing only | Admins view everything in scope and edit what 4.3 states. Approve and confirm need the permission through a role |
| Q-2 | What are the exact password rules? 4.1 says "complexity rules enforced" without listing them | Show the list the API returns. No rules in the front end |
| Q-3 | How is the "highest-priority item" for the dashboard tip ranked? | API decides. Proposed: overdue, then due soonest, then under-insured |
| Q-4 | What values can policy status take? | No status is typed by the user. API returns the list |
| Q-5 | Where do "endorsements and changes" come from? There is no endorsement table | Documents in the Endorsements category plus audited policy changes |
| Q-6 | Who may mark a reminder done? | `policies.edit` for renewals, `premiums.record` for premiums, `documents.upload` for expiry |
| Q-7 | Is the storage location required on an incident? Damage may be outside any store | Optional, with "Not in a listed location" |
| Q-8 | When does a query count as "with insurer"? It is only open or closed, and sending closes it | Show the API's figures. The front end does not calculate |
| Q-9 | Can a claim skip stages or move back? | The dialog offers only the stages the API returns |
| Q-10 | Can an approver send a pack back with a reason, and does changing a document cancel the approval? No fields exist for either | No "Send back" button. Security view needed: an approval that survives changes weakens segregation of duties |
| Q-11 | What is query progress measured against? A query has attached documents but no required count | "{n} documents added", without "of" |
| Q-12 | Which permission covers sending a newer template? | `documents.upload` |
| Q-13 | Section 6.1 gives Company Admins plants and storage locations, but section 12 has no screen for them | Load them through the Organisation feed only |
| Q-14 | What happens to users whose email domain is removed from the list? | Block removal while in use: "{n} people use this domain." |
| Q-15 | Is phone required for a user and for a claim contact? | Optional, as the less-data choice |
| Q-16 | How does someone who has lost both phone and recovery codes get back in? No reset exists | No reset button. "Ask your admin" is not shown, as admins cannot help yet |
| Q-17 | Who may view documents? There is only `documents.upload` | Policy documents follow `policies.view`; claim documents follow claim access; company documents follow `documents.upload` |
| Q-18 | 6.1 says only the Platform creates Group Admins, but section 12 gives the Group a "Group admins" screen | Read-only list |
| Q-19 | How is a consent notice marked as published? There is only `effective_from` | Needs a field or a rule from Vikram before A9 is built |
| Q-20 | Who is the "plant head" to notify of an incident? No such role or field exists | Notify the policy coordinator and holders of `incidents.review` |
| Q-21 | Where is the company logo for letters uploaded? There is no field or screen | Letters show the company name in text |
| Q-22 | Admin tiers can restore deleted records, but there is no screen for it | Not shown. API only |
| Q-23 | Where does a Group Admin see the audit log? Section 12 lists it for Company and Platform only | Through the company switcher, one company at a time |
| Q-24 | When a Company Admin adds a person, does the admin's tick count as that person's consent, or must the person confirm at P4? This is a DPDP question for AVY legal | The admin ticks, recorded as `given_by` the admin |
| Q-25 | Who sets `company_checklist_overrides`? No screen is listed | Shown as required or optional. Not editable |
