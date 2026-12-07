# Manager guide

Use UCAC Certifications to track expiries, manage staff records, and download reports.
The screenshots use fictional staff and show all optional features enabled.

## Sign in

1. Open the application address your administrator gave you.
2. Enter your approved email address and select **Email me a sign-in code**.

    ![Sign-in page with an Email field and the Email me a sign-in code button](images/sign-in.png)

3. Enter the eight letters and digits from the email on the **Sign-in code** page, then select **Sign in**.
   The code works once and expires 15 minutes after the first request.

If the message fails to arrive, check junk mail and follow the
[sign-in troubleshooting steps](./troubleshooting.md#sign-in-and-access).

## Add or update staff

1. Open **Staff** and select **Add a staff member**. To change a record, select the pencil
   button on that person's row.
2. Enter the person's preferred **Name**, their Lifesaving Society (LS) member ID, and
   their email if they should receive reminders. Use **LS ID #2/Member ID** when their
   awards are split across two Society profiles.
3. If they hold Canadian Red Cross awards, enter each number in its matching field.
   **Red Cross SFA #** is for Standard First Aid, and **Red Cross CPR-C #** is for
   Cardiopulmonary Resuscitation Level C. The app verifies the IDs and certificate
   numbers before saving.
4. Enter any third-party course completion dates under **Lifeguarding certification dates**.
   Saving an additional date lets it compete with scanned awards for that column. A
   purpose-issued award beats provisional credit. Otherwise, the later expiry wins.
   Clear a date field to remove your manual entry.
5. Select **Add staff member** or **Save**.

![Edit staff dialog showing member IDs, manual course dates, locker details, and the optional Criminal Record Check date](images/edit-staff.png)

- **Away** places the person in the Away section where applicable and pauses their reminders.
- **Society Name** shows the Society's spelling when it differs from **Name**. Select
  **Use this** to adopt it. Otherwise the app keeps the preferred name in views,
  downloads, and email.
- **First Aid Instructor** creates an instructor roster entry using a name and valid email.
  It has no Society lookup. This staff type is separate from the scanned instructor
  award columns on **Overview**.
- The trash button removes the person from the active roster after confirmation.
  Existing historical scan rows stay in storage according to the retention policy.

### Keep copies of certificates

When uploads are enabled, select **Certificate copies** on a staff row. Choose a file
under **Add a copy**, then select **Upload**. Select a filename to download it. The
trash button in the dialog permanently removes that file.

Use a PDF, PNG, JPEG, GIF, WebP, or HEIC file up to 10 MB. Enter dates through the roster
form. The app treats attachments as evidence and stores them separately from dates.

![Certificate copies dialog showing the file picker, supported formats, and Upload button](images/certificate-copies.png)

## Scan, review, and download

1. Open **Overview** and select **Run scan now**. If the local scanner is offline, ask
   the scanner operator to start it and keep its computer awake.
2. Wait for **Last scan** to show **complete**. The page checks the status while it is
   open. Check **Showing results from** to confirm the date of the scan behind the grid.
3. Read each date as an expiry under the Aquatic Centre's rules. Hover over a populated
   award cell to see its source title. Open **Diagnostics** for lookup errors, name
   mismatches, unmapped awards, provisional credits, and status disagreements.

![Certification Overview with download buttons, the expiry legend, coloured cells, and a pink lookup-error row](images/overview.png)

| Colour | Meaning |
| --- | --- |
| Red | Expired before today |
| Yellow | Expires today or within 30 days |
| Grey | No award on record for that column |
| Pink | Society lookup failed for this staff member |
| No highlight | The expiry is more than 30 days away |

**Download Excel** and **Download PDF** export the six core award columns. The Excel
workbook also includes a **Diagnostics** sheet. **First Aiders Excel** and
**First Aiders PDF** show names, Standard First Aid expiries, and CPR-C expiries.
These four downloads require a completed scan and exclude staff marked
**First Aid Instructor**. Their colours are evaluated against the scan date.
**Overview** evaluates the colours against today.

The **NLI** and **FAI** columns show scanned National Lifeguard Instructor and
Lifesaving First Aid Instructor/Examiner awards on **Overview**. They do not appear in
the certification exports or reminder schedule. If enabled, **CRC** tracks the Criminal
Record Check date entered on **Staff**, expires after three years, and can generate email
reminders. CRC dates stay out of the certification and locker downloads. See the
[validity periods](./configuration.md#certification-validity-periods) for the other columns.

## Track supervisor lockers

If **Lockers** is enabled, edit a staff member and select **Supervisor**. Under
**Locker information**, fill in the locker number, fit test date, cartridge issue
date, and boot size. Save the dates of the test and issue. **Lockers** shows the
calculated expiries two and five years later, respectively.

![Lockers page showing locker numbers, boot sizes, colour-coded expiries, the Away section, and Excel and PDF buttons](images/lockers.png)

Both locker downloads work before the first certification scan. Clearing an expiry's
source date stops its reminders. Clearing **Supervisor** hides the member from
**Lockers** and stops their locker reminders.

## Check email reminders

Open **Reminders** to see the next 60 days under **Scheduled over the next 60 days**
and recent deliveries under **Already sent**. The app schedules a message at 30, 14,
and 7 days before the expiry. The daily send hour on the page is Mountain time.
The schedule flags rows with no email address. Update the address on **Staff** if
the person should receive future reminders.

![Reminders page showing scheduled emails, a row that will be skipped because no email is on file, and the sent history section](images/reminders.png)

The page is read-only. Scanned awards use the latest completed scan. Manual dates,
enabled locker dates, and enabled criminal record check dates can appear in the
schedule before the first scan.

See the [FAQ](./faq.md) for more about dates and [troubleshooting](./troubleshooting.md)
for specific errors.
