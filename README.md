# Lifesaving certification report

This project checks authorized staff records through the Lifesaving Society Alberta and
Northwest Territories verification page and produces a certification grid — one row per
staff member, one column per award type — as an Excel workbook and a PDF. It also produces
a workplace first aiders PDF and workbook containing only names, Standard First Aid
expiries, and CPR-C expiries.

**Documentation: [williamvdg.me/ucac-certs](https://williamvdg.me/ucac-certs/)**

## How expiry is determined

**The Society does not publish expiry dates.** A member page lists only the award title
and its certification date, so every expiry here is *computed* as certification date plus
a validity period. Some expired cards carry an "Expired On" value instead of a
certification date; those are worked backwards to a certification date so all columns
derive the same way. The Red Cross publishes the opposite — an expiry and no certification
date — and is worked backwards the same way; see [Red Cross first aid](#red-cross-first-aid).

| Column | Award | Valid for |
| --- | --- | --- |
| NL | National Lifeguard | 2 years |
| SI | Swim Instructor | 2 years |
| LSI | Lifesaving Instructor | 2 years |
| FA | Standard First Aid | 2 years |
| CPR-C | CPR Level C | 1 year |
| O2 | O2 Administration | 2 years |

First aid is deliberately stricter than the certificate: the issuing body grants three
years, the Aquatic Centre honours two. Because house policy for FA and CPR-C is shorter
than the Society's, those two columns are not cross-checked against the Society's own
current/expired flag — the other four are, and disagreements land in Diagnostics.

Where a member has several awards in one column (an original plus recerts), the latest
expiry wins. An award issued for a different purpose that still counts — first aid
credited from "Lifesaving CPR C & AED" — is marked provisional and loses to a
purpose-issued award.

### Red Cross first aid

Staff who hold first aid or CPR-C through the Canadian Red Cross have separate certificate
number boxes on their roster entry. Every scan validates each populated number against the
Red Cross's own [certificate validator](https://myrc.redcross.ca/en/ValidateCertificate/),
which keys off the certificate number together with the holder's last name.

The validator publishes only an expiry, three years out from the course. Those three years
are precisely the ones the Aquatic Centre declines to honour, so the published expiry is
never used as-is: it is worked back to the course date, and then `FA` expires two years
after it and `CPR-C` one. A card whose number or award type fails to validate is reported in Diagnostics
and leaves the Society's provisional credit in place; a Red Cross outage cannot fail a scan.

### Dates entered by hand

A certification earned outside both sources — a third-party course, an employer-run recert —
goes on the same panel, one date per column. Enter the date the course was passed; the
expiry is computed from it exactly as a scanned award's would be.

A manual date is an additional source rather than an override. It competes with what the
scan found on the usual terms — a purpose-issued award beats a provisional credit, otherwise
the later expiry wins — so an old date cannot hide a current award. It takes effect
immediately, on the dashboard, the exports, and the reminder schedule alike.

### Supervisor lockers

Set `ENABLE_LOCKERS=true` in `.env` and restart the app to enable locker tracking.
Select **Supervisor** in the staff add or edit form to include that member on the
**Lockers** tab. The form has three sections: staff details, lifeguarding certification
dates, and locker information. Enter the locker number, mask fit test date, cartridge
issue date, and boot size in the last section.

The Lockers table shows the name, locker number, fit test expiry, cartridge expiry, and
boot size. Like the Overview, expiry cells are red when expired, yellow when due within
30 days, and grey when no date is recorded. Away supervisors appear in a separate section.
Use **Download Excel** or **Download PDF** on the Lockers page to export the same five
columns and colours. Both downloads work before the first certification scan.

Fit tests expire two years after the test date; cartridges expire five years
after their issue date. For example, a fit test dated `2024-10-06` expires `2026-10-06`,
and a cartridge issued `2022-10-06` expires `2027-10-06`.

Active supervisors receive email reminders on the same 30-, 14-, and 7-day schedule as
certifications. These dates appear on the Reminders page and work before the first scan.
Saving a new date moves its reminder schedule immediately. Clearing a date stops its
reminders; clearing Supervisor hides the member from Lockers and stops locker reminders,
while keeping their locker details. Staff without an email address are skipped.

## Cell colours

| Colour | Meaning |
| --- | --- |
| Red `#FF6565` | Expired |
| Yellow `#FFD13F` | Expires within 30 days |
| Grey `#808080` | No award on record |
| Pink `#FFC7CE` | Member lookup failed — the row carries no data |

## The web application

The web app is the main entrypoint. Managers sign in, manage the roster, run scans, download
the Excel and PDF, and send reminders. **The database is the roster of record** — `staff.json`
is only a one-time seed.

```powershell
Copy-Item .env.example .env      # fill in SESSION_SECRET and MANAGER_EMAILS
.venv\Scripts\python.exe -m lss_report.web.server --env-file .env --seed staff.json
```

Then open http://127.0.0.1:8000. For local code delivery in the server log, set `DEV_LOG_CODES=true` and
`BASE_URL=http://127.0.0.1:8000` in the settings file before starting the server.

### Install from a Docker release

Download `env.example` and `docker-compose.yml` from the same
[GitHub release](https://github.com/willtheorangeguy/ucac-certs/releases). Copy
`env.example` to `.env` and configure a generated `SESSION_SECRET`, `MANAGER_EMAILS`,
`RESEND_API_KEY`, verified `MAIL_FROM`, and your HTTPS `BASE_URL`. The sample
already points to the exact image for that release.

```bash
docker compose up -d
```

Point your HTTPS reverse proxy at 127.0.0.1:8000 and open the configured public origin. Compose stores the roster and certificate uploads in the
`cert-data` volume. If the GHCR package is private, sign in with `docker login ghcr.io`
using a personal access token (classic) with `read:packages` before starting Compose.

### Sign-in

An 8-character alphanumeric code by email, no passwords. `MANAGER_EMAILS` is the entire security boundary:
only listed addresses can obtain a code. Codes are stored as a digest keyed with
`SESSION_SECRET`, single-use, and expire in 15 minutes. Requesting a code and guessing one
are each rate-limited to five attempts per fifteen minutes, per client IP.

The mail contains no link, deliberately. Institutional filters drop sign-in links to
unfamiliar hosts as phishing, and a code gives a link scanner nothing to follow.

### Roster

One panel does both jobs. **Add a staff member** opens it empty; the pencil on a row opens it
filled in. Its first row holds name and up to two LS#s; its second holds separate Red Cross
CPR-C and Standard First Aid certificate numbers plus email. The phone value remains in the
database for compatibility but is no longer shown. Away and Supervisor checkboxes share one row.
The three sections hold staff details, manual dates for the six certifications, and locker
information. The table uses checkmarks for Away and Supervisor and hides the phone column.

Each LS# is verified against the Society and each certificate number against the Red Cross
before anything is written, so a typo is caught at entry rather than appearing as an empty
row after the next scan. A scan combines awards from both Society profiles into the same
staff row. On an edit each check runs only if its own field changed, so a save
that touches neither reaches no network. Where the Society spells a name differently, the
roster screen offers to adopt its spelling. The **Name** entered in the staff dialog is
the preferred name throughout the pages, certification and locker downloads, and reminder
emails. The Society name stays available for comparison and certificate matching; a scan
never replaces the preferred name. Select **Use this** in **Society Name** to adopt that
spelling explicitly. Editing the preferred name updates displayed and exported rows
immediately, including reports built from an earlier scan.

Set `ENABLE_FILE_UPLOADS=true` in `.env` and restart the app to enable certificate copies.
The file button on a row holds scanned or photographed copies of that person's
certificates — a PDF or an image, up to 10 MB each. An upload is checked by its own leading
bytes rather than its name, stored on disk beside the database under a generated name, and
served back only as a download. Copies are evidence for whoever asks to see the card; they
are never read for certification dates.

The trash can removes a staff member. Removal is a soft delete — past scan results stay so
old reports remain reproducible, and the member code becomes free again for re-adding.

### Schedule

A plain daemon thread runs the scan weekly (Monday, `SCAN_HOUR`) and a reminder pass daily
(`REMINDER_HOUR`), both in `America/Edmonton`. Both are idempotent: a repeat scan on the same
day is skipped, and reminders are deduped in `notification_log`, so a restart cannot
double-fire. Set `DISABLE_SCHEDULER=1` to turn it off.

### Reminders

Email through Resend (3,000/month free, 100/day; one recipient per call because Resend counts
each recipient separately). Staff are reminded at 30, 14 and 7 days before expiry, once each.
Anyone without an email address on their roster entry is skipped.

Sending is entirely automatic — there is no manual send. The **Reminders** page is read-only:
the schedule for the next 60 days above, everything already sent below. It combines the
latest completed scan, manual certification dates, supervisor locker dates, and
`notification_log`. Manual and locker dates work before the first scan.

Delivery goes through a `Channel` protocol, so a second channel can be added later without
touching the scheduler or the dedupe logic.

## Deployment

One always-on Fly machine (`shared-cpu-1x`, 1 GB RAM) with a volume for SQLite.
Production delegates Society lookups to a local Windows scanner using headless Firefox
through Playwright. **Run scan now** starts the lookup on that computer and returns the
results to Fly over HTTPS. The scanner must be running, awake, and online. See
[local scanner setup](docs/deployment.md#local-scanner) for installation and sign-in startup.

Direct local reports also use Firefox. Docker installs the browser;
source installations also require `python -m playwright install firefox` (add
`--with-deps` on Linux). Scans reuse one browser session and release it when finished.
It stays always-on deliberately: the in-process scheduler needs a live process, and a Fly
volume attaches to only one machine, so scale-to-zero and a separate scheduler machine are
both ruled out.

```bash
fly launch --no-deploy               # uses the checked-in fly.toml
fly volumes create lss_data --size 1
fly secrets set SESSION_SECRET=... MANAGER_EMAILS=... RESEND_API_KEY=... \
                MAIL_FROM=... BASE_URL=https://<app>.fly.dev
fly deploy
fly volumes snapshots list <volume>  # confirm backups before the first real scan
```

`BASE_URL` marks the session cookie `Secure` when it is `https`. Seed the
roster once via `fly ssh console -C "lss-web --seed /data/staff.json"`, or just add staff
through the UI.

GitHub Actions runs tests on every push and deploys to Fly on `main` using a `FLY_API_TOKEN`
deploy token scoped to the app.

## Privacy

Staff PII under PIPEDA: names, Society member IDs, Red Cross certificate numbers, emails,
phone numbers, and uploaded copies of their certificates. Access is limited to the manager
allowlist, every roster change is written to an audit trail, and the SQLite volume — which
holds the uploads directory too — should be backed up and snapshotted.

## Command line

The CLI remains for maintenance and debugging. It reads `staff.json` directly, not the
database.

## Local setup and test run

Python 3.11 or newer is required.

```powershell
.\scripts\run-local.ps1
```

The script creates `.venv`, installs the application and test dependencies, performs the
live lookups, and writes `report.pdf` and `report.xlsx`. Subsequent runs can skip
installation with `-SkipInstall`. To run the tests independently:

```powershell
.venv\Scripts\python.exe -m pytest
```

The collector deliberately sends requests one at a time with a delay — a full roster takes
about a minute. Only use Member IDs that staff have supplied for verification, and stop
the run if the Society asks you to.

## Roster

`staff.json` is a JSON array of `name`, `memberCode`, and an optional `away` flag that
moves the member into the "Away" section. It is ignored by Git.

To rebuild it from a certification form PDF:

```powershell
.venv\Scripts\python.exe scripts\extract_roster.py "Cert Form June 2024.pdf" staff.json
```

Names are only a cross-check — lookups key off the Member ID. A name that differs from the
Society's record is reported as a warning, and the configured name is retained for display; a Member ID
that returns someone else is a hard error.

## Diagnostics

The workbook's second sheet lists anything needing a human:

- **Lookup error** — the Member ID was not found. Verify it against the Society.
- **Name warning** — the roster spelling differs from the Society's.
- **Unmapped award** — an award title matching no rule. If it should count towards a
  column, add it to `_RULES` in `lss_report/awards.py`.
- **Status disagreement** — our computed expiry contradicts the Society's own flag.
- **Provisional** — a first aid cell credited from a CPR award.
- **Red Cross** — a certificate number that did not validate, or the validator was
  unreachable. The Society's awards for that member are unaffected.

## CI

GitHub Actions runs the tests on push, and deploys on `main` once they pass — the deploy
workflow runs the suite itself and gates on it, and skips documentation-only commits. No
scraping, roster data, or credentials belong in the repository; the deployed server
performs all certification work.

## License

MIT — see [`LICENSE.md`](LICENSE.md).
