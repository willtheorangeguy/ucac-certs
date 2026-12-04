# Configuration

Everything is configured through environment variables. There is no configuration file
format of the project's own — `--env-file` reads a small dotenv-style file and loads it
into the environment.

## Precedence

Highest wins:

**Command-line flag > existing environment variable > `--env-file` value > built-in default**

The middle two are the pair that surprises people. `--env-file` is implemented with
`os.environ.setdefault`, so a variable already present in the environment is **kept** and
the file's value is discarded. A stale exported `DATABASE_PATH` silently beats the one
written in `.env`.

!!! tip
    When a setting refuses to apply, check the real environment before editing the file:
    `printenv DATABASE_PATH` on macOS or Linux, `$env:DATABASE_PATH` in PowerShell.

## Environment variables

Names are used verbatim — there is no prefix scheme.

| Option | Type | Default | Description |
| --- | --- | --- | --- |
| `SESSION_SECRET` | string | *required* | Key for stored session and sign-in code digests. Minimum 32 characters. Rotating it signs everyone out. |
| `MANAGER_EMAILS` | list | *required* | Comma- or newline-separated addresses allowed to sign in. Compared case-insensitively. |
| `RESEND_API_KEY` | string | unset | Resend API key. Required outside explicit local development. |
| `DEV_LOG_CODES` | flag | `false` | Allow loopback-only development with sign-in codes in the local log when mail is disabled. |
| `MAIL_FROM` | string | `certifications@example.org` | Envelope sender. Must be an address on a domain verified with Resend. |
| `BASE_URL` | string | `http://127.0.0.1:8000` | Public origin. An `https` value is what marks the session cookie `Secure`. A trailing slash is stripped. |
| `DATABASE_PATH` | path | `data/lss.sqlite3` | SQLite file. Parent directories are created on startup. |
| `UPLOADS_PATH` | path | `uploads/` beside the database | Directory holding uploaded copies of certificates. Created on the first upload. |
| `ENABLE_FILE_UPLOADS` | flag | `false` | Enables certificate copy uploads, downloads, and removal. |
| `ENABLE_LOCKERS` | flag | `false` | Enables supervisor locker fields, the Lockers page and exports, and locker reminders. |
| `ENABLE_CRC` | flag | `false` | Enables manual criminal record check dates, three-year expiry on the web dashboard, and email reminders. |
| `SCAN_HOUR` | integer | `6` | Hour, 0–23, at which the Monday scan runs, in `America/Edmonton`. |
| `REMINDER_HOUR` | integer | `7` | Hour, 0–23, at which the daily reminder pass runs, in `America/Edmonton`. |
| `DISABLE_SCHEDULER` | flag | unset | Set to `1`, `true`, or `yes` to start the app without the background scheduler. |
| `SOCIETY_TRANSPORT` | string | `firefox` | One of `firefox`, `http`, or `worker`. Production uses `worker` to delegate Society navigation to a local computer. The CLI supports `firefox` and `http`. Invalid values stop startup. |
| `LOCAL_WORKER_TOKEN` | string | unset | Dedicated worker credential, at least 32 characters. Required for `worker` transport. Configure the same value in Fly secrets and the local worker's ignored `.env.worker`. This credential cannot sign in as a manager. |
| `WORKER_BASE_URL` | URL | unset | Local worker only: the production application origin. Requires HTTPS, except for localhost development. |
| `PORT` | integer | `8000` | Default for `--port`. The `--port` flag overrides it. |

To enable an optional feature, set its flag to `true` in `.env` and restart the app. With
Docker Compose, run `docker compose up -d` to apply the new environment. Disabling a
feature preserves existing files, locker details, check dates, and reminder history.

### Validation

Every setting is validated at startup, and a bad value stops the process with a one-line
message and exit code 2 rather than starting in a state that cannot work:

```text
Configuration error: SESSION_SECRET must be at least 32 characters.
```

```text
Configuration error: MANAGER_EMAILS contains an entry that is not an address.
```

```text
Configuration error: SCAN_HOUR must be between 0 and 23, not 99.
```

The hour settings are strict on purpose. The scheduler fires when the current hour equals
the configured one, so a value outside 0–23 would never match and the job would silently
never run — the worst outcome for a tool whose whole purpose is noticing expiries. An empty
value falls back to the default; anything non-numeric is refused.

## Settings that are not configurable

These are constants in the source. Changing one means editing the code, and each is
listed here so nobody hunts for an environment variable that does not exist.

| Behaviour | Value | Defined in |
| --- | --- | --- |
| Reminder ladder | 30, 14, and 7 days before expiry | `lss_report/web/settings.py` |
| Scan day | Monday | `lss_report/web/scheduler.py` |
| Scheduler tick | 60 seconds | `lss_report/web/scheduler.py` |
| Timezone | `America/Edmonton` | `lss_report/web/scans.py` |
| Sign-in code lifetime | 15 minutes, single use | `lss_report/web/settings.py` |
| Session lifetime | 30 days | `lss_report/web/settings.py` |
| Sign-in rate limit | 5 attempts per 15 minutes per client IP, counted separately for requests and guesses. Resends are limited to once per minute per live code and preserve its original expiry | `lss_report/web/auth.py` |
| "Expiring soon" threshold | 30 days | `lss_report/grid.py` |
| Society request spacing | 1.1 seconds, 2 retries; Firefox navigation timeout 30 seconds, challenge wait 15 seconds | `lss_report/browser.py` |

Firefox sessions run in worker threads, with at most one browser session per application
process. A staff verification attempted during a scan returns a busy error after two
seconds; retry when the scan finishes. Each scan reuses one session and closes it on
success or failure. Browser profiles, screenshots, and traces are not saved.

With `SOCIETY_TRANSPORT=worker`, the web server queues member-ID requests instead of
launching Firefox. A local scanner polls over HTTPS and returns identity pages; the
server validates the member ID and derives certification dates. Each request has a
150-second deadline and a single-use lease. Returned pages are deleted from the queue
after consumption or expiry. Member names, emails and the roster are not sent to the
scanner. The scanner must be running and its computer must be awake and online.

The dashboard displays scanner connectivity. A worker is considered online for 30
seconds after a poll, or while it has an unexpired claimed request. An offline scanner
fails lookups without replacing the latest completed scan. A roster identity change
during a scan discards that scan's results rather than attaching stale awards.

## Certification validity periods

The expiry of every cell is the certification date plus the validity period for its
column. These are policy, not configuration, and live in `lss_report/awards.py`.

| Column | Award | Valid for |
| --- | --- | --- |
| `NL` | National Lifeguard | 2 years |
| `SI` | Swim Instructor | 2 years |
| `LSI` | Lifesaving Instructor | 2 years |
| `FA` | Standard First Aid | 2 years |
| `CPR-C` | CPR Level C | 1 year |
| `O2` | O2 Administration | 2 years |

First aid is deliberately stricter than the certificate. The issuing body grants three
years; the Aquatic Centre honours two. Because the house policy for `FA` and `CPR-C` is
shorter than the Society's, those two columns are excluded from the cross-check that
compares a computed expiry against the Society's own current/expired flag — otherwise
every staff member would generate a false disagreement.

The other half of that policy is `ISSUER_VALIDITY_YEARS` in `lss_report/redcross.py`. The
Red Cross validator publishes an expiry and no course date, so that number is what recovers
the course date before the table above is applied. It describes the Red Cross's own
three-year term, not Aquatic Centre policy — change it only if the Red Cross changes how
long a card runs.

## Locker validity periods

Supervisor locker dates are entered by hand on the Staff page and stored in `staff`.
Their validity periods live in `lss_report/web/repository.py`:

| Field | Enter | Example | Computed expiry |
| --- | --- | --- | --- |
| `fit_test_date` | Date the mask fit test was passed | `2024-10-06` | `2026-10-06`, two years later |
| `cartridge_date` | Date the cartridge was issued | `2022-10-06` | `2027-10-06`, five years later |

The shared `add_years` helper moves February 29 to February 28 when the target year is not
leap. These dates use the same 30-day warning threshold and 30-, 14-, and 7-day reminder
ladder as certification dates. Locker reminders require an active Supervisor with an
email address, and run without a certification scan. Clearing either date stops its
reminders. Changing a date recalculates expiry and the reminder schedule immediately.

## Example configuration

A complete local development file:

```ini title=".env"
SESSION_SECRET=
# Generate a value with python -c "import secrets; print(secrets.token_urlsafe(48))"
DEV_LOG_CODES=true
MANAGER_EMAILS=manager@example.org

RESEND_API_KEY=
MAIL_FROM=certifications@example.org
BASE_URL=http://127.0.0.1:8000

DATABASE_PATH=data/lss.sqlite3
SCAN_HOUR=6
REMINDER_HOUR=7
```

With `RESEND_API_KEY` empty, sign-in codes are written to the log instead of emailed.
That is the intended local behaviour and the only way to sign in without a mail provider.

For production values, see [Deployment](deployment.md).

## Roster file format

`staff.json` is not configuration — the database is the roster of record — but the
`--seed` flag reads one for a one-time import, and `lss-report` reads one directly.

```json title="staff.json"
[
  { "name": "Robin Rivers", "memberCode": "RRV001" },
  { "name": "Sam Summers", "memberCode": "SSM002", "away": true }
]
```

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `name` | string | yes | Roster spelling. Used only as a cross-check; lookups key off the member ID. |
| `memberCode` | string | yes | Lifesaving Society member ID. Letters and digits only; upper-cased on load. |
| `away` | boolean | no | Moves the member into the "Away" section. Defaults to `false`. |

The file must be a non-empty array. Duplicate names and duplicate member codes are both
rejected. `staff.json` is gitignored because it carries staff personal information;
`staff.example.json` is the committed placeholder.

## Troubleshooting

| Symptom | Cause |
| --- | --- |
| `Configuration error: SESSION_SECRET is required.` | The variable is unset or empty. `--env-file` was possibly not passed. |
| Bounced back to the address form after typing a code | The `lss_pending` cookie expired. It lives as long as the code does, 15 minutes. Request a new code. |
| Signed in, then immediately signed out | The address was removed from `MANAGER_EMAILS`. Membership is re-checked on every request, not just at sign-in. |
| Everyone was signed out at once | `SESSION_SECRET` changed. Existing cookies no longer verify. |
| Reminders never send | `RESEND_API_KEY` is unset, or the staff have no email address on their roster entry. Both are silent by design. |
| The weekly scan never runs | `DISABLE_SCHEDULER` is set. An out-of-range `SCAN_HOUR` cannot cause this — it is refused at startup. |
| A scan shows as `failed` with "Interrupted by a restart." | The process was replaced while the scan was running, usually by a deploy. Run it again. |
| A scan fails with "Cloudflare browser verification" | The Society's Cloudflare protection returned a browser challenge. Confirm `SOCIETY_TRANSPORT=firefox`. If Firefox is also challenged, ask the Society for approved automated access; include the Cloudflare Ray ID and time of failure. |
| "Unable to start Firefox" | Install the browser matching the pinned Playwright package with `python -m playwright install --with-deps firefox`. Docker installs it during the image build. |

{{ support() }}
