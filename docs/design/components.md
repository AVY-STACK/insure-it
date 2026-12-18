# Shared components

Colours are token names from `web/src/theme/tokens.css`. Pairs must appear under "Allowed pairs" in `contrast.md`. Screen copy is in `screens.md`.

## Rules for every component

- Touch target at least 44 px (`min-h-touch`) at all widths. A smaller visual, such as a checkbox, gets a 44 px hit area.
- Focus ring comes from `tokens.css`. Never remove or restyle it. The nav and phone menu carry `data-surface="nav"`.
- No hover-only content. Anything shown on hover is also visible or shown on focus.
- Status is words plus colour, never colour alone.
- Icons beside text are `aria-hidden`. Icon-only buttons have an `aria-label` and a tooltip.
- Motion uses `--ii-duration`, which is 0 under `prefers-reduced-motion`. No looping animation; skeletons are static.
- Type: `title` for the page h1, `heading` for h2 and card titles, `body` for text and all inputs (16 px stops iOS zoom), `small` for table cells and help text, `caption` for chips and timestamps, `figure` for KPI values. Weights: 400, 500 (labels, buttons), 600 (headings, figures). Figures use tabular numerals.
- Breakpoints are the Tailwind defaults. Below `md` (768 px) is the phone layout, below `lg` (1024 px) the nav starts collapsed.

## Formatting

| Item | Rule | Example |
|---|---|---|
| Money in tables, forms, PDFs | `₹`, Indian grouping, paise only if not zero | `₹1,20,00,000` |
| Money on cards | Cr from 1,00,00,000 and L from 1,00,000, up to 2 decimals. Full value in a tooltip and in the accessible name | `₹1.2 Cr` |
| Date, time | IST | `18 Dec 2026`, `18 Dec 2026, 4:05 pm IST` |
| No value | `Not set`. Never a lone dash | |
| Data freshness | Beside every ERP figure | `As on 30 Nov 2026` |

## Theme

- `<html data-theme>` is always `light` or `dark`. `system` is resolved first.
- The CSP bans inline scripts, so a small same-origin script loads synchronously in `<head>`, before the stylesheet. It reads the last choice from `localStorage` (`system`, `light` or `dark`, nothing personal), falls back to `prefers-color-scheme` and sets the attribute.
- `user_preferences` is the record. After sign-in, if it differs from the local copy, update both. On `system`, follow live OS changes.
- The top bar button switches between light and dark and saves that choice. `System` is picked in My profile. Label: "Switch to dark mode" or "Switch to light mode".

## Button

| Variant | Colours | Use |
|---|---|---|
| Primary | `on-brand` on `brand`, hover `brand-hover` | The main action. One per view or dialog |
| Secondary | `brand` label, `control-border` edge, `surface` fill | Other actions |
| Quiet | `brand` label, no edge | Row and card actions |
| Destructive | `on-danger` on `danger-text`; hover underlines the label | Final confirm in a dialog only |

- Height 44 px, radius control, 500 weight, 16 px side padding. Full width on phones when it is the form's main action.
- **Busy:** keeps its width, shows a spinner, label becomes "Saving", "Sending" and so on, `aria-disabled="true"`, further clicks ignored, focus stays.
- **Disabled:** `text-muted` on `border`. Disable only where the spec says so (Save until consent is ticked) and show the reason as text beside it, linked by `aria-describedby`. Otherwise leave it enabled and validate on press.
- Missing permission: hide the action. Permission present but blocked (segregation of duties, unmet step): show disabled with the reason.
- Button label = what happens: "Save policy", not "Submit" or "OK". The success toast repeats the verb: "Policy saved".

## Field

- Order: label, optional help text, control, error. Labels are always visible; a placeholder never replaces one.
- Mark the fewer kind. Forms mostly required mark the others "(optional)".
- Edge `control-border`, fill `surface`, text `text`.
- **Error:** 2 px `danger-text` edge, icon and message in `danger-text`; `aria-invalid`, message linked by `aria-describedby`. Validate on blur once touched, and on submit. On submit, focus the first invalid field. With more than one error on a long form, show a summary above it with links to each field.
- **Read-only:** plain text, no edge. **Disabled:** `border` fill, `text-muted`, reason in help text.
- Money input: `₹` prefix, `inputmode="decimal"`, regroups on blur, accepts pasted commas.
- Alias input: converts to uppercase as typed, strips anything but letters and digits, max 10, `autocapitalize="characters"`.
- Date and time use the native input. Help text under time fields: "India time (IST)".
- Code input (TOTP, one-time code): one input, not six boxes; `inputmode="numeric"`, `autocomplete="one-time-code"`, max 6, paste works. Does not auto-submit.
- Related controls sit in a `fieldset` with a `legend`.

## Password field

- Field with a 44 px icon button inside the right edge. `type="button"`, stays in tab order after the input.
- Closed state: eye icon, `aria-label="Show password"`, `aria-pressed="false"`. Open state: crossed eye, `aria-label="Hide password"`, `aria-pressed="true"`.
- Toggling keeps the value, focus and caret. Returns to hidden on submit.
- `autocomplete` is `current-password` or `new-password`. Paste is never blocked.
- New-password use lists the rules under the field. Each rule turns from "Needed" to "Met" in words; the list is linked by `aria-describedby` and is not announced on every key.

## Select and combobox

- Native `select` for up to about 10 fixed options, including "Sign in as". Default edge, 44 px, own chevron.
- Combobox for long or searchable lists (insurer, owner, plant): ARIA combobox with listbox; arrows move, Enter picks, Esc closes, typing filters. No match: "No match for "{text}"."
- Multi-select shows checkboxes in the list and "3 plants" in the closed control. Removable chips sit below.
- Loading options: "Loading". Failed: "Could not load the list. Try again."

## Table and list

One component serves every list. Order: title and main action, search and filters, result line, table, pager.

- **Search:** one box, label visually hidden, placeholder names what is searched. Runs 300 ms after typing.
- **Filters:** selects in a row at desktop; on phones one "Filters" button with a count opens a full-height sheet with "Show results" and "Clear all". Filters, sort and search live in the URL, except search text that could be a person's name or email.
- **Result line:** "24 policies" when the API gives a total, otherwise "Showing 25". `role="status"`.
- **Sort:** header cells are buttons; `aria-sort` on the `th`. Only columns the API can sort.
- **Rows:** the first column is a link to the record. The whole row may also be clickable for a mouse but is not a tab stop. Numbers right aligned. Header sticks.
- **Row actions:** up to two visible quiet buttons, the rest in a menu labelled "Actions for {record}".
- **Pager:** the API is cursor based, so "Previous" and "Next" only, with no page numbers. After a page change, focus moves to the result line.
- **Export to Excel:** secondary button. Exports what the filters show. Toasts "Preparing your file", then "Excel file downloaded".
- **Phone:** each row becomes a card: record link and status chip on top, then up to four label and value pairs, then actions. No sideways page scroll. The permission grid and audit log scroll inside their own labelled, focusable region.
- **Loading:** header stays, 8 static skeleton rows in `border`, region `aria-busy="true"`, "Loading policies" for screen readers. On refetch, keep old rows.
- **Nothing yet:** empty state with Professor Sure. **Filters match nothing:** "No results match these filters." and "Clear filters"; no owl, because the list is not empty.
- **Error:** "Could not load policies. Check your connection and try again." with "Try again" and, when present, "Reference: {request ID}".

## Status chip

Pill, `caption` 500, `{status}-text` on `{status}-bg`. Not interactive, no truncation.

| Tone | Values |
|---|---|
| Success | Adequate; Synced; Paid; Met; Approved; Active; Available; Loaded; Connected |
| Warning | Near limit; Over-insured; Stale · 41 days; Due in 5 days; Pending review; Needs manual check; Paused; Invited; With us |
| Danger | Under-insured; Overdue by 2 days; Rejected; Virus found; Ended; Connection failed |
| Info | Open; Reported; Under review; Claim opened; With insurer; Checking for viruses; Requested |
| Neutral (`text-muted` on `ground`, `border` edge) | Closed; Closed, no claim; Archived; Inactive; Former user; Revoked; Expired; Not configured; No data |

## Card

`surface`, 1 px `border`, radius card, 24 px padding (16 px on phones), no shadow. h2 title, optional one action at the right. A clickable card has one real link as its title. Do not nest cards.

## KPI card

- Label (`small`, muted), value (`figure`, 600), one line of context (`small`). The whole card links to the filtered list when there is one.
- Accessible name is one sentence: "Open claims, 4. View open claims."
- **Loading:** skeleton for the value only. **Zero:** show `0`. **Failed:** "Could not load" and "Try again" in that card only. **No data:** "No data yet" with a link to the fix.
- Row of 4 at desktop, 2 by 2 on phones. Long money falls back to one column rather than shrinking text.

## Coverage bar

Progress bar of current value against sum insured: fill `brand` on `border`, or `danger-text` above 100%, capped at full width. Always with figures, chip and as-on date beside it. The bar is `aria-hidden`, since the text says it all.

## Stage tracker

Seven steps in a fixed order: Reported, Insurer notified, Survey, Documents, Assessment, Settlement, Closed.

- `ol` labelled "Claim stage". Done: `brand` disc with tick. Current: `brand` ring, 600 weight, `aria-current="step"`. Next: `control-border` ring. Hidden text adds "done", "current" or "not started".
- Desktop: horizontal, date under each done step. Phone: "Stage 3 of 7: Survey" with a bar, and "Show all stages" opening the vertical list.
- It is a display, not a control. "Change stage" is a separate button that opens a dialog.

## Deadline card

Three per claim: Intimation, Documents, Survey. Shows label, due date, words and chip, and a thin bar of time used.

| State | Text | Tone |
|---|---|---|
| Not set | "No time limit set on the policy" | Neutral |
| Under 50% used | "Due in 9 days" | Info |
| 50% or more used | "Due in 4 days" | Warning |
| 80% or more used, or due today | "Due in 1 day", "Due today" | Danger |
| Overdue | "Overdue by 2 days" | Danger |
| Met | "Met on 12 Dec 2026" | Success |

Thresholds are the reminder points in spec 8.6. The API returns state and due time; the browser does not work them out.

## Banners

Full width, in the page flow, `{status}-bg` fill, `text` text, `{status}-text` icon.

- **Support session** (Platform user in a grant): warning tone, above the top bar, sticky, cannot be dismissed. "Support session: {company} · Read only · ends 18 Dec 2026, 6:00 pm IST", with "Leave session". The mode is also read out by `role="status"` on entry.
- **Offline:** "You are offline. Changes will not save until you reconnect."
- Show at most the support banner plus one other.

## Dialog

- Native `dialog` with `showModal()`, or equal behaviour: focus trap, Esc closes, background inert, focus returns to the opener. Title is the accessible name.
- Widths 448 px for confirmations, 672 px for short forms. Phones: confirmations as a bottom sheet, forms full screen with the actions stuck at the bottom.
- Focus starts on the first field, or on the safe button in a destructive dialog.
- Title asks the question ("Pause Company A?"), body says what happens, buttons name the action ("Pause company", "Cancel").
- A dialog with typed input does not close on a backdrop click. Closing it with changes shows the unsaved-changes dialog.
- Anything longer than about six fields is a page.

**Unsaved changes** (in-app navigation, closing a dirty dialog, signing out): "Leave without saving?" / "Your changes on this page will be lost." / "Keep editing" (primary), "Leave without saving". A browser tab close uses the browser's own prompt.

## Toast

- For the result of an action the user just took, when the page does not already show it. Bottom right; on phones bottom, full width less 16 px.
- `surface`, `border`, `shadow-raised`, status icon, one sentence, at most one action. `role="status"`; it never takes focus.
- Success stays 6 seconds and pauses on hover or focus. Anything with an action, and every error, stays until closed. At most three.
- Form errors go on the field, not in a toast.
- Milestones (claim opened, incident reported, document pack approved, settlement confirmed) use the success panel with Professor Sure instead.

## File upload

Browser asks the API for a pre-signed PUT to quarantine, uploads, then polls the file row until the scan ends.

- A labelled button "Choose file" is the control; the drop area around it is extra. Below it: "PDF, PNG, JPG, HEIC, DOCX, XLSX, CSV, EML or MSG. Up to 25 MB." Photos: "Up to 10 MB each." Narrow the list where the screen does.
- Photos on phones: "Take photo" (`accept="image/*" capture="environment"`) and "Choose from gallery".

| State | Text | Action |
|---|---|---|
| Uploading | "Uploading, 40%" with a progress bar | Cancel |
| Checking | "Checking for viruses. You can carry on." | None. Not downloadable or sendable |
| Available | Name, size, "Uploaded 18 Dec 2026" | Download, plus what the screen allows |
| Virus found | "A virus was found in {file}. The file was deleted." | Choose another file |
| Wrong type | "{file} is not a type we accept." with the list | Choose another file |
| Type mismatch | "{file} does not match its file type. Save it again in the right format and retry." | Choose another file |
| Too large | "{file} is 31 MB. The limit is 25 MB." | Choose another file |
| Failed | "{file} did not upload. Check your connection and try again." | Try again |

- Each file is a list item. Progress has `role="progressbar"`; the end result is announced once by `role="status"`.
- Type and size are checked in the browser first, then again by the server, which decides.
- HEIC previews do not work in every browser. Show a file icon and name, never a broken image.
- Leaving during an upload triggers the unsaved-changes dialog. Leaving while checking is safe.

## Empty state with Professor Sure

- `professor-sure.svg` at 160 px high (120 px on phones), `alt=""` because the text says it all. Then one h2, one sentence and at most one button. Centred.
- The button appears only if the user may do it. If not, the sentence says who can.
- Sizes elsewhere: sign-in 240 px (hidden below 768 px, logo stays), success panel 120 px, dashboard tip 72 px.
- He is cheerful about good news and quiet about bad news. He never appears on errors, rejections, overdue items or losses.

## Consent box

Used on every form that creates or changes personal data: users, claim contacts.

- Shows the published notice text and version, then an unticked checkbox. Never ticked in advance.
- For users, hidden until a personal field (name, email, phone) changes. Save stays disabled with "Tick the consent box to save." beside it, and the box is announced by `role="status"` when it appears.
- Unticks itself if a personal field changes after ticking.
- **No notice published:** danger banner "Personal details cannot be saved yet. AVY has not published the consent notice." Save disabled.
- If the API rejects an out-of-date notice version: reload the notice, untick, and show "The consent notice was updated. Read it and tick again."

## Tabs

ARIA tabs. Arrow keys move, Enter or Space opens. The active tab has a `brand` label and 2 px underline. Each tab has its own URL. On phones the row scrolls inside itself; at six or more tabs it becomes a labelled select.

## Shell

- **Nav:** 240 px, collapses to 64 px icons with tooltips. Active item: `nav-active` fill, 3 px `amber` left bar, `aria-current="page"`. First focusable item on the page is "Skip to main content".
- **Phone:** top bar with logo, bell and "Open menu". Scope, theme and user menu move into the menu, which behaves as a dialog.
- **Company switcher (Group Admin):** combobox in the top bar; "All companies" returns to the group tier. Switching clears cached queries, and prompts first if a form is dirty.
- **Bell:** `aria-label="Notifications, 3 unread"`. Count badge is `on-accent` on `orange`, "99+" at most. The panel lists title, body, time and an "Unread" marker, with "Mark all as read". Opening an item marks it read and follows its link. A 60-second poll updates the count silently. Empty: "No notifications. All quiet." Error: "Could not load notifications. Try again."
- On each route change, set the page title ("{Page} · Insure-IT") and move focus to the h1.
