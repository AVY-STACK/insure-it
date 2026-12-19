/**
 * The section 14 flows whose screens do not exist yet. Each lists its steps and what must be true.
 * To build one: replace `notBuilt` with real steps and change test.fixme to test. Removing fixme alone
 * makes the test fail, so a flow can never pass by being empty.
 */
import { test } from 'playwright/test';

const steps = (...list: string[]) => list.map((description, i) => ({ type: `step ${i + 1}`, description }));
const notBuilt = () => {
  throw new Error('This flow has steps but no test code yet.');
};

test.fixme(
  'AC-08-22 upload an inventory file with errors, then corrected',
  {
    annotation: steps(
      'Finance opens Data sources, picks Inventory and "Upload file", as-on date 30 Nov 2026',
      'Chooses a 10-row file with 2 bad rows: plant 4000 and a blank quantity; maps the columns',
      'PASS: the run is rejected, 0 of 10 rows load, and the old as-on date and record count are unchanged',
      'Downloads the error report. PASS: one line per error with row, column and reason',
      'Uploads the corrected file. PASS: the mapping is prefilled, 10 of 10 rows load, status is Synced and as on 30 Nov 2026',
    ),
  },
  notBuilt,
);

test.fixme(
  'AC-09-41 create a policy with quarterly premiums; the coverage check shows under-insured',
  {
    annotation: steps(
      'Load stock worth 5,10,00,000 for plant 1000 as on 30 Nov 2026',
      'Coordinator opens Policies, "Add policy": Fire, Insurer A, 1 Apr 2026 to 31 Mar 2027, premium 1,00,000, quarterly',
      'Adds a stock coverage line for plant 1000 with sum insured 5,00,00,000 and saves',
      'PASS: four instalments of ₹25,000 on 1 Apr, 1 Jul, 1 Oct 2026 and 1 Jan 2027',
      'PASS: the line shows Under-insured, gap 10,00,000, with as on 30 Nov 2026 beside the value',
      'Open the same policy URL as a user of another company. PASS: the not-found page',
    ),
  },
  notBuilt,
);

test.fixme(
  'AC-11-01, 02, 03 report an incident on a phone',
  {
    annotation: steps(
      'Phone project only. Reporter, assigned plant 1000, opens "Report incident"',
      'PASS: only plant 1000 is offered; the photo field has capture="environment"; no sideways scroll at 390 or 360 px',
      'Enters location, time, type Fire and a description, and adds 2 photos',
      'Submits. PASS: a success message with INC-<year>-001; Coordinator sees a notification',
      'Submits with no plant. PASS: an error beside the field and nothing is saved',
    ),
  },
  notBuilt,
);

test.fixme(
  'AC-12-33 open a claim and log a query',
  {
    annotation: steps(
      'Coordinator reviews the incident, picks the suggested policy and selects "Open claim"',
      'PASS: CLM-<year>-001 at stage Reported; stage tracker, three deadline cards, time on each side, checklist, snapshot card, letters, email history and settlement all show',
      'Logs a query from the surveyor with description, due date and owner',
      'PASS: it is Q1 and open, the side becomes "With us", and it shows on the phone claim status page',
      'Reporter opens the claim by URL. PASS: no edit controls, and a direct API edit gives 403',
    ),
  },
  notBuilt,
);

test.fixme(
  'AC-13-01, AC-13-08 send claim mail with a secure link',
  {
    annotation: steps(
      'Coordinator writes to the surveyor and attaches a file over 10 MB, so that it goes as a secure link',
      'PASS: the mail arrives from clm-<token>@<mail_domain>, named after the company, Coordinator in CC, and is in the claim email history',
      'A browser with no session opens the link. PASS: no file name shows before the code is accepted',
      'Enters a wrong code. PASS: refused. Enters the code mailed to the surveyor. PASS: the file downloads with the same bytes',
      'PASS: the code mail went to the surveyor only',
    ),
  },
  notBuilt,
);

test.fixme(
  'AC-12-18, AC-12-19 the document pack is approved by a different user',
  {
    annotation: steps(
      'Coordinator prepares the document pack. PASS: "Send" is not possible yet (API: 409, no mail leaves)',
      'A user who is both Coordinator and Management prepares a pack and tries to approve it. PASS: no approve button, and the API gives 403',
      'Management approves the first pack. PASS: approver and time show, and the pack can be sent',
      'Coordinator replaces a document. PASS: the approval is cleared',
    ),
  },
  notBuilt,
);

test.fixme(
  'AC-14-16 generate every PDF',
  {
    annotation: steps(
      'Generate: intimation of loss, claim cover letter, stock declaration, endorsement request, folio register, blank and pre-filled claim template',
      'PASS for each: the download starts with %PDF, has at least one page and text, and is listed as a document',
      'PASS: the cover letter names exactly the documents in the pack',
    ),
  },
  notBuilt,
);

test.fixme(
  'AC-14-15, AC-04-07, AC-04-08 the bell shows a new reminder',
  {
    annotation: steps(
      'Note the unread count, then run the reminder job for a policy that renews in 30 days',
      'PASS: within 60 seconds and without a reload the count goes up by one',
      'Selects the reminder. PASS: the policy opens and the count goes down by one',
      '"Mark all read". PASS: no count is shown',
    ),
  },
  notBuilt,
);

test.fixme(
  'AC-06-06, 08, 09, 13 a read-only support grant, then its end, blocks access',
  {
    annotation: steps(
      'Platform opens the company without a grant. PASS: not found',
      'Company Admin grants read_only with a reason, ending in 2 minutes',
      'Platform opens a policy. PASS: it shows, with "Support session: <company> · read only · ends <time>" on every page',
      'Platform tries to save a change. PASS: no save control, and the API refuses',
      'After the end time, with no new sign-in, Platform reloads. PASS: not found, and the banner is gone',
      'Repeat with a grant that is revoked early. PASS: the next request is refused',
    ),
  },
  notBuilt,
);

test.fixme(
  'AC-05-14, 15, 16 consent withdrawal',
  {
    annotation: steps(
      'A coordinator with a claim opens My privacy and selects "Withdraw". PASS: the panel says details are anonymised and claim history stays',
      'Cancels. PASS: nothing changed',
      'Confirms. PASS: signed out at once, and the old password and code are refused with the usual message',
      'PASS: the claim and its history remain and show "Former user <short id>"',
      'PASS: Company Admin has a notification to reassign the open tasks',
    ),
  },
  notBuilt,
);

/** Section 12, one entry per screen. The public pages that exist are scanned in auth-pages.spec.ts. */
const SCREENS: Record<string, string[]> = {
  public: ['Secure link', 'Surveyor upload'],
  company: [
    'Dashboard',
    'Policies list',
    'Policy detail',
    'Create or edit policy',
    'Incidents list',
    'Report incident',
    'Incident review',
    'Claims list',
    'Claim workspace',
    'Mobile claim status',
    'Template library',
    'Data sources',
    'Data sources upload flow',
    'Users and access: Users',
    'Users and access: Roles',
    'Users and access: Support access',
    'Users and access: Audit log',
    'Users and access: Email',
    'Users and access: Privacy and consent',
    'Edit user with consent',
    'My profile',
    'My privacy',
    'Company documents',
  ],
  group: ['Group overview', 'Companies', 'Group admins'],
  platform: [
    'Platform overview',
    'Groups and subscriptions',
    'Template approvals',
    'Support grants',
    'Insurers',
    'Policy types and timeline defaults',
    'Checklist items',
    'Letter templates',
    'Consent notices',
    'Retention rules',
    'Platform users',
    'Audit log',
  ],
};
for (const [area, screens] of Object.entries(SCREENS)) {
  for (const screen of screens) {
    test.fixme(
      `AC-14-40, AC-14-45 ${area}: ${screen}`,
      {
        annotation: steps(
          'Open with demo data. PASS: zero serious or critical axe issues in light and in dark',
          'Repeat with no rows (Professor Sure and a message), while loading, and on a 500 (error with retry)',
          'On a list: search, filter, sort, next page and Excel export work on the whole set',
          'On a phone: nothing under 44 px, no sideways scroll',
        ),
      },
      notBuilt,
    );
  }
}
