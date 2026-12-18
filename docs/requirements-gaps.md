# Requirements gaps

Status: Draft v0.1, 18 Dec 2026. Owner: Rohan (business analyst).
Compared: build spec v1.0, concept note of 14 Dec 2026, and DECISIONS.md D-001 to D-008.

How to use this: the build follows each **Default** unless Sachin changes it. Where the spec and the concept note differ, the spec wins. Where spec sections differ, sections 3 to 5 win (spec section 0, rule 6). Schema changes named here are proposals for Vikram; none has been made.

- **C** = real conflict: two statements cannot both be followed, or the spec asks for something its own data model cannot hold.
- **S** = silence: nothing is contradicted, but a developer has to choose.
- **Change later** = low (code or configuration), medium (migration plus screens), high (migration, customer data to re-enter, or access rules to redo).
- **Adviser** = involves Indian insurance or data protection law. Nothing here states what the law requires; a qualified adviser must confirm.

Both lists run from most to least consequential.

---

## A. Conflicts

### C-01 Nobody can be created until the consent notice is published (§5, §13, §15)
Every user save needs consent to a notice version, but notice v1 is seeded as unapproved placeholder text. Read strictly, this also blocks Group Admins, further platform users and the seeded first Platform Admin. Users are also built in STAGE-3, before consent in STAGE-5.
- **Default:** block all personal-data saves at every tier until a notice is published, with a clear error. The only exception is the seeded Platform Admin, who records their own consent once the notice is published. A published notice cannot be edited; a change is a new version. Build the consent tables in STAGE-3. The demo seed publishes a notice marked as demo text.
- **Change later:** low for the rule. The legal text itself blocks go-live.
- **Sachin to confirm:** Yes, and name who supplies the text. Adviser.

### C-02 The coverage line cannot describe two of the three launch policy types (§7.2, §8.2)
- *Goods in process:* this covers WIP only, but `policy_coverage` has no stock category, so the check would compare it with all stock and wrongly show Under-insured.
- *Stock floater:* one sum insured is shared across locations, but the check compares each line on its own.
- *Asset lines:* a storage location can be chosen, but `assets` holds only a plant, so nothing would match.

- **Default:** add a nullable `stock_category` to the line, fixed to WIP for goods in process. Allow the line's sum insured to be blank; blank lines are added together and compared with the policy's sum insured. Reject a storage location on asset lines and an asset class on stock lines.
- **Change later:** high. Customers would have to re-enter coverage lines, and past results would change.
- **Sachin to confirm:** Yes. Adviser (how floater cover should be measured).

### C-03 The intimation deadline must exist before the claim it belongs to (§7.5, §8.3)
Submitting an incident must create the intimation deadline, but `claim_deadlines` needs a claim, and the claim is opened only after review. At that point policies are only suggested, and each can have different days.
- **Default:** a deadline carries `incident_id` and `policy_id`, with `claim_id` nullable. Create one per suggested policy, attach it when the claim opens, and cancel it if that policy is not used. If no policy matches, alert the reviewers instead of silently creating nothing.
- **Change later:** high. It touches keys, reminders and access rules.
- **Sachin to confirm:** No.

### C-04 Withdrawing consent can remove the last admin (§5, §6.1)
Withdrawal must close the person's sign-in, yet the last active admin cannot be removed.
- **Default:** withdrawal wins, because section 5 outranks section 6. The tier above is notified at once to appoint a replacement. The last Platform Admin has no tier above, so that withdrawal is recorded immediately and completed when a second Platform Admin is active. Ordinary removal or deactivation of a last admin stays blocked.
- **Change later:** low.
- **Sachin to confirm:** Yes. Adviser (whether completion may be deferred for the last Platform Admin).

### C-05 "Personal data only in two tables" does not match the data model (§5, §7.2, §7.6)
The spec says names, emails and phones exist only in `users` and `claim_contacts`. But `email_messages` has from, to and cc; `secure_links` has the recipient's email; `policies.broker` and the claims-email fields can name a person. Anonymising someone would leave these copies, and copies inside email bodies, letters and uploaded files.
- **Default:** encrypt the email addresses in `email_messages` and link them to the user or contact where they match. Withdrawal blanks the matching copies too. Email bodies and files on a claim are kept as claim history, and the withdrawal screen says so. Labels ask for role mailboxes and a broker firm name, not a person.
- **Change later:** high. It means re-encrypting stored messages.
- **Sachin to confirm:** Yes. Adviser (whether keeping bodies and files is acceptable).

### C-06 Retention "delete" against "soft delete only" (§4.3, §4.5, §4.6, §5)
Section 4.3 exempts only "the anonymisation job", while retention rules offer `delete`. S3 versioning and 35-day database backups also keep copies after a deletion. D-007 already withholds DELETE from the app roles.
- **Default:** treat the retention job as the exempt job. Only it can hard-delete, through narrow rights, and it removes every S3 version. It skips any record that a retained record still points to. Infected uploads are also removed in all versions. Backups expire at 35 days and the privacy text says so. Audit rows are never deleted.
- **Change later:** low before rules are set. Deleted data cannot be recovered afterwards.
- **Sachin to confirm:** Yes. Adviser.

### C-07 Seeded roles cannot do tasks the screens give them (§6.2, §8.3)
A plant reporter must attach incident photos but lacks `documents.upload`. The owner of a query is expected to use "Scan papers" but may hold neither `documents.upload` nor `claims.work`.
- **Default:** `incidents.report` includes photos on an incident the user is reporting. A query owner may view and upload to that one query. Closing and sending still need the claim permissions.
- **Change later:** medium.
- **Sachin to confirm:** No.

### C-08 The first Company Admin cannot be added (§4.1, §6.1)
An empty allowed-domain list blocks adding users, but the Company Admin is the person who maintains that list.
- **Default:** whoever creates the company must enter at least one allowed domain. Removing a domain affects only new users and email changes, not existing sign-ins.
- **Change later:** low.
- **Sachin to confirm:** No.

### C-09 An approved template sits in the submitting company's private folder (§4.4, §8.5)
Files live at `g/<group>/c/<company>/…` and follow that company's access rules. Other companies therefore could not download an approved template, or its address would reveal who submitted it. Row-level security also hides rows, not the `submitted_by_company_id` column.
- **Default:** on approval, copy the file to a shared template prefix with a new ID. Companies read approved versions through a view without the submitter column. The automated check flags author details inside the file for the platform reviewer. Platform can also upload first versions itself.
- **Change later:** high. A leak of the submitter cannot be undone.
- **Sachin to confirm:** No.

### C-10 The folio register needs history that no table holds (§7.2, §8.7)
It must show "endorsements and changes" and "renewal history", but there is no endorsement record and no link from a renewed policy to the previous one.
- **Default:** a renewal is a new policy with `renewed_from_policy_id`. An endorsement is a document in the Endorsements category plus the audited change to the policy. The register lists both. There is no separate endorsement table.
- **Change later:** medium. Earlier renewals would need linking by hand.
- **Sachin to confirm:** No.

### C-11 Escalation steps per plant were dropped (§7.1, §8.6; concept note "Roles and hierarchy", "Deadlines")
The concept note lets each company set escalation per plant and stores an escalation level. The spec has only `claim_deadlines.reminder_level` and no one to escalate to.
- **Default:** a fixed ladder for claim deadlines. At 50%: the policy coordinator. At 80%: also the plant head and holders of `incidents.review`. On the due day and while overdue: also the Company Admins.
- **Change later:** medium (a level on `user_plants` and a settings screen).
- **Sachin to confirm:** Yes.

### C-12 When does a pause take effect? (§4.1, §6.1)
Section 6.1 says "from next sign-in". Section 4.1 ends the session at the next token refresh.
- **Default:** section 4.1 wins. Access ends within 15 minutes, and the pause screen says so.
- **Change later:** low.
- **Sachin to confirm:** No.

### C-13 Customers cannot see what support did (§4.7, §4.8)
Support actions are audited, but viewers see only "their own tier and below". Platform is above them, so the admin who granted access never sees what was done with it.
- **Default:** keep section 4.7 as written; only Platform sees support actions. Recommended change: also show support-session rows to the admins of the company concerned.
- **Change later:** low. One access rule; the rows are already recorded.
- **Sachin to confirm:** Yes.

### C-14 "No data leaves Mumbai" against connected mailboxes (§2, §8.4)
Claim mail sent through Google, Microsoft or a customer's own server is stored wherever that provider keeps it. Mail to any insurer also leaves the platform.
- **Default:** the rule covers what Insure-IT stores and processes. The connect screen warns that the provider decides where its copy is kept.
- **Change later:** low in code. Sales and contract wording is harder to withdraw.
- **Sachin to confirm:** Yes (the wording promised to customers). Adviser.

### C-15 Platform creating Company Admins (§4.4, §6.1)
Section 6.1 allows it, while section 4.4 gives Platform no write access to a company without a read-write grant.
- **Default:** already decided in D-008. The Group Admin creates them; Platform can do so only during a read-write grant. Platform onboarding is therefore: create the group, then the Group Admin, then hand over.
- **Change later:** low.
- **Sachin to confirm:** Yes, because it changes how AVY onboards customers.

### C-16 Template approval must notify companies Platform cannot see (§4.4, §8.5)
Approval notifies every company whose policies use that insurer and type, but Platform cannot read policies without a grant.
- **Default:** approval queues a job. The worker checks each company in that company's own context and writes the notices. Platform is shown neither names nor a count.
- **Change later:** low.
- **Sachin to confirm:** No.

### C-17 Management approves renewals in one document only (§6.2; concept note "Users, access and security")
The concept note has Management approving claim submissions *and renewals*. The spec has no renewal approval.
- **Default:** follow the spec. Holders of `policies.edit` record renewals, and Management receives the renewal reminders.
- **Change later:** medium (a permission, a status and a screen).
- **Sachin to confirm:** Yes.

### C-18 Every list must search and sort, but names are encrypted (§5, §12)
The database cannot search or sort an encrypted name, and only exact email lookup is provided.
- **Default:** for the user and claim-contact lists only, the API decrypts the rows already in scope and then searches and sorts them. No plain-text index is added.
- **Change later:** medium, if one company has thousands of users.
- **Sachin to confirm:** No.

### C-19 Columns the spec relies on but does not list (§7, §13, §17)
`incidents.beam_ref` (section 17) and the `is_demo` flag (section 13) are missing from section 7.
- **Default:** add both. `is_demo` goes on groups and companies only.
- **Change later:** low.
- **Sachin to confirm:** No.

---

## B. Silences

### S-01 What admins may do, and who may see claims (§4.3, §6.1, §6.2)
The permission grid covers the four company roles only. It does not say which of these permissions a Company Admin or Group Admin holds, and the fixed catalogue has no permission for viewing incidents or claims.
- **Default:**
  - *Company Admin:* `policies.view`, `policies.edit`, `documents.upload`, `data.upload`, `reports.view`, and read-only claims. For claim work they need a company role as well.
  - *Group Admin:* the same except `data.upload`, plus `incidents.review` and `claims.work`.
  - *Neither admin tier* gets `claims.approve_submission`, `claims.confirm_settlement` or `premiums.record` by default.
  - *Viewing claims* comes with any `claims.*` permission, `incidents.review` or `reports.view`. Plant reporters see incidents and claim status for their plants.
- **Change later:** medium. Widening is easy; narrowing after go-live takes rights away from customers.
- **Sachin to confirm:** Yes.

### S-02 Book value may hide under-insurance (§8.2)
The asset check uses book value, which falls each year with depreciation. If the policy is meant to pay to rebuild or replace, the check can show Adequate or Over-insured when cover is too low. This goes to the product's main promise.
- **Default:** keep book value as specified. Label every asset result "Compared with book value", show acquisition value beside it, and never word Over-insured as advice to reduce cover.
- **Change later:** high. A replacement value needs a new upload template, and customers must supply the figures.
- **Sachin to confirm:** Yes. Adviser (valuation basis, and the effect of under-insurance on a claim).

### S-03 Whose consent is it? (§5, §8.9)
An admin ticks the box for someone else. The user may not have seen the notice, and a surveyor or insurer contact never signs in at all.
- **Default:** store the admin's tick as the admin's statement (`given_by` = the admin). Show each user the notice when they accept the invite and record their own consent there. For claim contacts only the admin's or coordinator's statement exists, and the Company Admin records any withdrawal. Version 1 has one purpose, "run insurance claims".
- **Change later:** high. Consent that was never properly collected cannot be created afterwards.
- **Sachin to confirm:** Yes. Adviser (whether this is valid, and whether consent is the right basis for contacts).

### S-04 Is the plant limit on the user or on the role? (§4.4, §6.2)
Users can hold several roles and companies can build their own, but nothing marks a role as plant-limited. It is also unclear which policies a plant reporter sees.
- **Default:** add `plant_scoped` to roles, set for Plant reporter. A user is limited only if all their roles are plant-scoped; with no plant assigned they see none. They see a policy only if it covers one of their plants.
- **Change later:** high. It is built into the database access rules and tests.
- **Sachin to confirm:** No.

### S-05 What exactly needs approval before sending? (§4.3, §8.3)
The "document pack" needs a second person's approval, but the coordinator can already email documents from the claim or in reply to a query. Without a definition, the approval can be bypassed.
- **Default:** "Submit claim pack" is a separate action and is the only way to send the checklist pack or meet the documents deadline. Changing the pack after approval cancels the approval. The loss intimation and query replies need no approval. An ordinary email can still carry claim documents; it is logged but not blocked.
- **Change later:** medium.
- **Sachin to confirm:** Yes (whether query replies may go unapproved).

### S-06 When each claim clock starts and stops (§7.5)
The spec does give one formula, incident time plus policy days, for all three deadlines. A survey or document period may instead run from notifying the insurer or from the surveyor's request. The spec also does not say when a deadline is met.
- **Default:** use the formula as written, in calendar days, due at the end of that day in India time. Show "counted from the incident", and let `claims.work` change a due date with an audited reason. Met when: the insurer is notified; the approved pack is sent; the survey is recorded as done. No days on the policy means no deadline.
- **Change later:** medium (a start event per deadline type).
- **Sachin to confirm:** Yes. Adviser.

### S-07 Several policies on one location, or hit by one incident (§7.5, §8.2, §8.3)
If two policies share the cover, each line is compared with the full value and both can show Under-insured. One incident may also need several claims, while "Open claim" picks a single policy.
- **Default:** keep the specified line-by-line status, mark overlapping lines "Also covered by …", and show the combined sum insured. A plant's status is its worst line. The reviewer may open one claim per confirmed policy on the same incident.
- **Change later:** medium.
- **Sachin to confirm:** Yes. Adviser (how overlapping policies share a loss).

### S-08 Coverage thresholds, zero values and old data (§8.2)
The boundaries work out as below, with no overlaps. Note the effect: a plant insured for exactly its value shows Near limit, and Adequate is a narrow band.

| Value as % of sum insured | Status |
|---|---|
| Over 100% | Under-insured |
| 90% to 100%, both included | Near limit |
| 80% to just under 90% | Adequate (80% is where sum insured is exactly 125% of value) |
| Under 80% | Over-insured |

- **Default:** use these bands on unrounded decimals. Missing data or a total of zero or less shows "No current value", not Over-insured. Old data still gets a status with a stale flag. Age is counted from the as-on date; 35 days is stale. Sum insured must be above zero. Register-only policies are not checked. The thresholds live in one place in the back end.
- **Change later:** low.
- **Sachin to confirm:** Yes (whether exactly insured should read Near limit).

### S-09 Does a new upload replace or add? (§7.3, §8.1)
The spec does not say what happens to items missing from a new file, to a file older than the current one, or when both the admin and the organisation file maintain plants.
- **Default:** each load is a complete picture for its feed, plants and as-on date. Earlier loads are kept. "Current" is the latest as-on date, then the latest load, so an older file never overwrites newer figures. The organisation file adds or updates plants and locations by ERP code and never removes them.
- **Change later:** high. Earlier uploads cannot be reinterpreted reliably.
- **Sachin to confirm:** No.

### S-10 A subscription ends or a company is paused during a claim (§4.1, §6.1)
Company users lose access, but claim deadlines, insurer replies and outsiders' links continue.
- **Default:** block company sign-in as specified. The Group Admin keeps access. Incoming mail is still stored and deadline reminders still go out. No data is removed. There is no grace period; Platform sees subscriptions ending within 30 days.
- **Change later:** low in code, but it is a commercial commitment.
- **Sachin to confirm:** Yes (grace period, and export of data on exit).

### S-11 Rejected or withdrawn claims, and moving backwards (§7.5)
The last stages are settlement and closed, with no way to show that the insurer rejected the claim or the company withdrew it.
- **Default:** add `close_outcome` (`settled`, `rejected`, `withdrawn`), required with a note at closing. Stages can be skipped or moved back with a note. `amount_settled` is the total of confirmed settlements, so part payments work.
- **Change later:** medium. Closed claims would need classifying by hand.
- **Sachin to confirm:** No.

### S-12 "Plant head" and "coordinator" are notified but not defined (§8.3)
No role or field identifies the plant head. The coordinator is set per policy, but at incident time no policy has been chosen.
- **Default:** add a nullable `plant_head_user_id` on plants; if empty, notify the Company Admins. Notify the coordinators of all suggested policies; if there are none, notify holders of `incidents.review`.
- **Change later:** low.
- **Sachin to confirm:** No.

### S-13 Policy status, and which policies were active (§7.2, §8.3)
`policies.status` has no values, and "active" could mean today or on the incident date.
- **Default:** store `draft`, `active`, `cancelled`; work out `expired` from the end date. Suggest policies whose period includes the incident date, first and last day included, even if they have since expired.
- **Change later:** medium.
- **Sachin to confirm:** No.

### S-14 When a retention period starts (§5)
Years are configurable, but not the starting point, nor what happens to open or disputed claims.
- **Default:** claims count from closing, policies from the end of the period, users from deactivation, other records from creation. Open claims and everything attached to them are skipped. While rules are unset nothing is removed, and the Platform warning stays.
- **Change later:** low until the first rule is set; impossible to reverse afterwards.
- **Sachin to confirm:** Yes (the years, which the concept note also leaves open). Adviser.

### S-15 Correcting a locked name or email (§4.1, §8.9)
An admin can correct locked details, but the user has no way to ask, and an email change could redirect someone's account.
- **Default:** My privacy gets "Request a correction", which notifies the Company Admin (or the equivalent admin for other tiers). The admin's change needs consent and passes the domain rules. A new email takes effect only once confirmed from that address, and open sessions end.
- **Change later:** low.
- **Sachin to confirm:** No. Adviser (response times and what else a person may request).

### S-16 Log retention and breach handling (§4.1, §16)
System logs are kept 30 days and failed sign-ins 60 days. Indian cyber-security or data protection rules may expect longer. The spec has no breach-notification process or named privacy contact.
- **Default:** keep the specified periods, as settings that can be changed without a release. The runbook and consent notice carry a marked placeholder for the breach process and contact.
- **Change later:** low, but logs already expired cannot be recovered.
- **Sachin to confirm:** Yes. Adviser, before go-live.

### S-17 Who gets reminders, and how often they repeat (§8.6)
No recipients are named for premiums, renewals or expiring documents, and "repeats until done" has no interval.
- **Default:**
  - *Premiums:* holders of `premiums.record` and the policy coordinator.
  - *Renewals:* the policy coordinator and holders of `claims.approve_submission` (Management).
  - *Company documents:* holders of `documents.upload`.
  - *If nobody qualifies:* the Company Admins.
  - *Timing:* the four lead times, the due day, then weekly. Claim deadlines repeat daily once overdue.
  - *Done:* when the premium is paid, the policy renewed or a new document version added, or when a recipient marks it done.
- **Change later:** low.
- **Sachin to confirm:** No.

### S-18 Closing an incident without a claim (§6.2, §7.5)
Roles can be renamed or rebuilt, so "coordinator or Management" is not a usable rule. Reopening is not mentioned.
- **Default:** `incidents.review` decides, whatever the role is called, and may close an incident they reported themselves. A reason is required, the reporter is notified and deadlines stop. The same permission can reopen it, with the original deadline dates restored.
- **Change later:** low.
- **Sachin to confirm:** No.

### S-19 Invited users who have not signed in (§4.1, §6.1)
The spec does not cover re-sending, correcting the address, or whether an invited admin counts towards the last-admin rule.
- **Default:** re-sending cancels the old link. Changing the email before first sign-in does the same and sends a new one. Invited users cannot reset a password and do not count as active admins. Email is unique within a company, or within a group or platform for those tiers, ignoring deleted users. Invites can be accepted before a subscription is active, but sign-in waits for activation.
- **Change later:** low.
- **Sachin to confirm:** No.

### S-20 Email-domain rules above company level (§4.1, §7.1)
The allowed list belongs to a company, so nothing covers Group Admins or platform users.
- **Default:** block generic domains such as gmail.com at every tier, including the seeded `platform_admin_email`. Apply the allowed list to company users only.
- **Change later:** low.
- **Sachin to confirm:** No, but `platform_admin_email` must not be a generic address.

### S-21 Lost phone and no recovery codes (§4.1)
Multi-factor sign-in is compulsory and no reset is described.
- **Default:** an admin in the same scope or the tier above can reset it, audited. The user's sessions end and they set it up again at next sign-in. Nobody can reset their own. A sole Platform Admin would need a documented server procedure, so appoint two at launch.
- **Change later:** low.
- **Sachin to confirm:** No.

### S-22 Upload limits against email limits (§4.5, §8.4)
The limits do not conflict: 25 MB is per upload, 10 and 20 MB decide attachment or link. But attachments grow by about a third when emailed, so a 20 MB total may be refused by the insurer's server. Nothing covers the number of files per claim, or incoming files that break the rules.
- **Default:** measure the 20 MB total after encoding. Exactly 10 MB still attaches. No cap on files per claim. An incoming email is always kept; an attachment that is too large, infected or of a blocked type is dropped and noted on the message.
- **Change later:** low.
- **Sachin to confirm:** No.

### S-23 Counting time on each side (§7.5, §8.3)
The side is derived from open queries, but the spec does not cover several open queries at once, or the time when none is open.
- **Default:** `with_us` while any query is open; otherwise `with_insurer` from notification until closing; `none` before and after. For one query, our days run from raised to closed, and the insurer's from closed to the next query or stage change. The claim total counts each calendar day once.
- **Change later:** low, because it is calculated from stored dates.
- **Sachin to confirm:** No.

### S-24 A fresh upload after the incident, against a frozen snapshot (§7.3, §8.3)
The snapshot must never change, yet a fresh upload is requested when the data is over 7 days old.
- **Default:** keep the original and add a second snapshot from the fresh file, if its as-on date is on or before the incident date and later than the first. The claim shows the newer one and keeps both. Only the affected plant's data is copied. Reminders go to holders of `data.upload`.
- **Change later:** medium.
- **Sachin to confirm:** No.

### S-25 One-time codes on secure links (§4.5)
The code's lifetime, and what happens after five wrong attempts, are not given.
- **Default:** codes last 10 minutes. Five wrong attempts in total revoke the link, requesting a new code does not reset the count, and the coordinator must send a new link.
- **Change later:** low.
- **Sachin to confirm:** No.

### S-26 Company logo and pre-filled templates (§7, §8.7)
Letters use the company's logo, but there is nowhere to store it. "Mapped fields" in claim templates are not defined.
- **Default:** add a logo (PNG or JPG) to the company, and print the company name if there is none. Pre-fill only PDF forms whose field names match a fixed published list; all others download blank.
- **Change later:** low.
- **Sachin to confirm:** No.

### S-27 Year in incident and claim numbers (§7.5)
`YYYY` could be the calendar year or the April to March financial year.
- **Default:** calendar year in India time, restarting at 001 per company and growing past 999. Numbers are never reused.
- **Change later:** medium. Numbers already quoted to insurers cannot change.
- **Sachin to confirm:** No.

---

## C. Questions for a qualified adviser

| Topic | Items |
|---|---|
| Data protection: notice text, valid consent, withdrawal, retained copies, correction, retention periods, breach duties, log periods | C-01, C-04, C-05, C-06, C-14, S-03, S-14, S-15, S-16 |
| Insurance: floater measurement, valuation basis, claim timelines, overlapping policies | C-02, S-02, S-06, S-07 |
