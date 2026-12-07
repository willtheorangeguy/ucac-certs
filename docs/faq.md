# FAQ

Questions about why the tool behaves the way it does. Error messages with a fix are in
[Troubleshooting](./troubleshooting.md).

## The dates

???+ question "Where do the expiry dates come from? I can't find them on the Society's site."

    The app adds the [column's validity period](./configuration.md#certification-validity-periods)
    to the course date. If the Society lists an **Expired On** date instead of a
    certification date, the app works back to the original date first. An unmapped
    award contributes no expiry.

??? question "Why does a first aid date here not match my certificate?"

    Deliberately. The issuing body grants first aid for three years; the Aquatic Centre
    honours two. The grid shows the date the Aquatic Centre stops accepting the
    certification, which is a year earlier than the one printed on the card.

    This holds for a Red Cross card too, and it is the reason the Red Cross expiry is not
    used as printed: the validator publishes an expiry three years out, that expiry is
    worked back to the course date, and the two-year house policy is applied to it.

    It is one number in `lss_report/awards.py` if the policy changes, and one in
    `lss_report/redcross.py` if the Red Cross changes how long a card runs.

??? question "Why is a cell grey instead of red?"

    Grey means no award on record for that column at all, which is different from an award
    that has lapsed. A red cell is a certification the tool found and computed as expired;
    a grey cell is one it never found.

    For first aid, check the roster entry has a Red Cross certificate number on it. Without
    one there is nothing to validate, and the cell falls back to a provisional credit from a
    CPR award, or shows grey.

??? question "Someone's first aid is through a course neither the Society nor the Red Cross knows about."

    Open the pencil on their roster row and put the date the course was passed into that
    column. The expiry is computed from it the same way a scanned award's is.

    It is an extra source rather than an override, so it only shows where it beats what the
    scan found. That is deliberate: a stale hand-entered date cannot hide a current award.
    Clearing the field removes the entry.

??? question "A Red Cross certificate number is on the roster but the cell is still grey."

    Check **Diagnostics** for a `redcross` note. Either the number and the last name do not
    go together — the validator matches on both — or the validator was unreachable when the
    scan ran.

    Neither case affects the rest of the row. The Society's awards are collected
    independently, and a Red Cross outage cannot fail a scan.

??? question "What does a status disagreement on the Diagnostics page mean?"

    The computed expiry says one thing and the Society's own current-or-expired flag says
    another. Every disagreement is worth reading, because the check has caught real
    mapping bugs — an award titled "2023 National Lifeguard Update" being read as a
    National Lifeguard certification, for one.

    First aid and CPR-C are excluded from the check. House policy is shorter than the
    Society's for both, so they are *expected* to disagree and including them would bury
    the real signal under dozens of false ones.

## Scans

??? question "Why does a scan take a minute?"

    The Society lookups are spaced 1.1 seconds apart. A second Society ID needs another
    lookup, and each Red Cross certificate number adds a separate check.

    The tool reads two third parties' websites on behalf of staff who have supplied their
    member IDs and certificate numbers for verification. Going slowly is the courtesy that
    keeps that reasonable. If either body asks you to stop, stop.

??? question "The page came straight back — did the scan actually run?"

    **Overview** returns immediately while the scan runs in the background. Watch
    **Last scan** for progress and **Showing results from** for the date of the grid.

    Only one scan runs at a time. Pressing the button again while one is running does
    nothing.

??? question "Can I run a scan more than once a day?"

    Manually, yes, as often as you like. The scheduled Monday scan is what is limited to
    once a day — a repeat on the same date is skipped, so a restart cannot cause a second
    one.

    The dashboard reads the most recent completed scan. A failed scan leaves the
    previous successful grid available.

## Reminders

??? question "Why didn't someone get their reminder?"

    Check whether the person is marked **Away**, whether their roster entry has an
    email address, and whether the reminder appears under **Already sent**. The
    operator can verify the scheduler and Resend in
    [Troubleshooting](./troubleshooting.md#reminders).

??? question "Can I resend a reminder, or send one early?"

    No. The **Reminders** page is read-only: the schedule for the next 60 days above,
    everything already sent below. Sending is entirely automatic, at 30, 14, and 7 days
    before expiry.

    That is a deliberate simplification, not an oversight. A manual send button would need
    its own answer to the deduplication question, and the automatic ladder covers the real
    need.

??? question "How far ahead does the reminder schedule look?"

    The forward schedule looks 60 days ahead and lists a row for each ladder step that
    falls inside that window. A certification expiring in 40 days has its 30-day reminder
    scheduled 10 days from now, so it should appear.

    If it doesn't, the likely cause is that the schedule is drawn from the most recent
    completed scan. A certification renewed since the last scan, or a person added since,
    won't appear until the next scan runs.

    Manual certification dates, enabled supervisor locker dates, and enabled criminal
    record check dates update the schedule when saved. They work before the first scan.

## The roster

??? question "Can I use a preferred name instead of the Lifesaving Society name?"

    Yes. Enter it in **Name** when adding or editing the member on **Staff**. That name
    appears in pages, dialogs, reminder emails, and every Excel and PDF download. The
    Society spelling is stored separately for comparison and certificate matching.
    Scans never overwrite the preferred name.

    To use the Society spelling instead, select **Use this** in the **Society Name**
    column. That explicitly changes the preferred name. Both edits and adoption take
    effect on the next view or download without waiting for another scan.

??? question "I removed the wrong person. Can I undo it?"

    The interface has no restore button. Removal archives the roster record and keeps
    its historical scan data until retention cleanup. New downloads use the active roster.

    Re-adding them works and their member code is free again — but it creates a new roster
    entry, and the old scan results stay attached to the old one.

??? question "Why does adding a staff member take a couple of seconds?"

    Each member ID is checked against the Society before the row is saved. A typo is
    rejected immediately with `Member ID was not found.` rather than surfacing as a blank
    row after the next scan, which is how four bad IDs went unnoticed in an earlier
    version of this tool.

    Each Red Cross certificate number is checked the same way, against the holder's last
    name and the award type for its box. Adding a member runs every required check; editing
    one runs only the checks whose field actually changed, so correcting an email is instant.

??? question "What can I upload as a copy of a certificate?"

    A PDF or an image — PNG, JPEG, GIF, WebP, or the HEIC a phone camera produces — up to
    10 MB. The file button on a roster row opens the copies kept for that person.

    The check is on the file's own leading bytes, not its name, so renaming something to
    `.pdf` does not get it past. A copy is evidence for whoever asks to see the card; it is
    never read for dates. Entering a date from a third-party course is still the manual
    date field in the edit panel.

??? question "Where do the uploaded copies actually live?"

    On disk, in an `uploads/` directory beside the database — on the Fly volume in
    production — under a generated random name, with the database holding the original file
    name and who uploaded it. A volume snapshot covers both; a database backup on its own
    does not.

    Deleting a copy is immediate and permanent. Removing a staff member is not: that is a
    soft delete, and their copies stay.

??? question "Why does the database still have a phone field if the panel does not?"

    An SMS channel was built and then removed. The `phone` and `sms_consent_at` columns
    remain in the schema for compatibility with existing databases.

    Nothing reads them. The delivery layer is a `Channel` protocol with one implementation,
    so a second channel can be added later without touching the scheduler or the
    deduplication logic.

## Lockers

??? question "Why isn't a staff member on the Lockers page?"

    Edit their entry on **Staff** and select **Supervisor**. Only active supervisors
    appear. Away supervisors remain on the page under an **Away** divider; removed staff
    do not appear in the page or either download.

??? question "Do I enter the fit test expiry or the test date?"

    Enter the date the test was passed, and the date the cartridge was issued. The app
    adds two years for a fit test and five years for a cartridge. For example, a test
    dated `2024-10-06` expires `2026-10-06`. A blank field means no date on record and
    appears grey. Today through 30 days ahead is yellow; a date before today is red.

??? question "Do locker downloads and reminders need a scan first?"

    No. **Download Excel** and **Download PDF** read the current supervisor roster, with
    the same five columns and expiry colours as the page. The PDF repeats its headings
    when the roster spans pages. Fit test and cartridge reminders use the same 30-, 14-,
    and 7-day ladder as certifications, even before a scan. An email address is required.

??? question "What happens when I clear Supervisor?"

    The member leaves the Lockers page and downloads, and locker reminders stop. Their
    locker details remain stored when submitted with the form. Clearing a fit test or
    cartridge date stops reminders for that item instead.

## Access

??? question "Why was I signed out?"

    Manager membership is re-checked on every request, not just at sign-in. If your address
    was removed from `MANAGER_EMAILS`, your existing cookie stops working immediately.

    If *everyone* was signed out at once, `SESSION_SECRET` changed. Stored session digests depend on that key.

??? question "Why is there no password?"

    There is no password to leak, reuse, or reset. Sign-in is a single-use 8-character alphanumeric code,
    valid for 15 minutes, sent to an address on the manager allowlist. That allowlist is the
    entire security boundary — anyone on it can sign in, and nobody else can.

    It used to be a link in the email. Institutional mail filters treat a link to an
    unfamiliar host as phishing and drop the message, so a code replaced it: there is
    nothing in the mail for a scanner to follow. Redeeming a code is rate limited exactly as requesting one is — five tries per fifteen
    minutes, per client IP.

{{ support() }}
