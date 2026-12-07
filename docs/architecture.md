# Architecture

Written for someone about to modify the code. The organising idea is that the Lifesaving
Society publishes award titles and certification dates but no expiry dates, so expiry is
computed here — and almost every design decision below follows from that.

## Overview

Society and Red Cross lookups happen during roster verification and scans. Reports read
SQLite; the daily reminder pass reads stored dates and sends email through Resend.
Supervisor lockers are entered by hand and need no scan.

```mermaid
graph LR
  S[Lifesaving Society<br>member directory] -->|Firefox navigation per member| C[FirefoxSocietyClient]
  X2[Red Cross<br>certificate validator] -->|one HTTPS GET per certificate| C2[RedCrossClient]
  C -->|award titles and dates| A[awards.columns_for<br>awards.expiry_for]
  C2 -->|award title and expiry| A
  A -->|Certification records| G[grid.build_grid]
  G -->|MemberRow per staff| D[(SQLite)]
  M[Manual dates<br>entered by hand] -->|save dates| D
  D -->|effective cells| W[Web dashboard]
  D -->|effective cells| X[Excel and PDF export]
  D -->|due thresholds| R[Reminder pass]
  R -->|one message per recipient| E[Resend]
```

Three sources feed one grid: the Society, the Red Cross, and dates entered by hand. They
are ranked against each other by the rule the grid already used within a single source —
a purpose-issued award beats a provisional credit, and otherwise the later expiry wins.

## Components

### Award mapping

`lss_report/awards.py` defines six core award columns and two dashboard-only instructor
columns with their validity periods. An ordered list of regular expressions maps an award
title onto zero or more columns. The first pattern that matches wins.

Order carries real meaning. Exclusions come first, so `Lifesaving CPR Instructor/Examiner`
is not read as a CPR-C certification and `2023 National Lifeguard Update` is not read as a
National Lifeguard certification. The accepted instructor titles, including National
Lifeguard Instructor and Lifesaving First Aid Instructor/Examiner, have rules above the
generic instructor exclusion.

A mapping can be marked **provisional**, meaning the award counts towards a column only as
a side effect. A CPR-C award credits first aid provisionally under Aquatic Centre policy; a
purpose-issued first aid award outranks it.

`columns_for` distinguishes three outcomes, and the difference matters downstream:

| Return | Meaning |
| --- | --- |
| `None` | The title matched no rule. It goes to diagnostics as an unmapped award. |
| `()` | Recognised, but not tracked on the grid — `Bronze Cross`, an exam clinic. |
| Non-empty | One or more `(column, provisional)` pairs. |

### The collector

`society_client` selects `FirefoxSocietyClient` by default. Each scan owns one browser
session on its worker thread, spaces lookups 1.1 seconds apart, and retries twice on
429 and transient 5xx responses within a 60-second lookup budget. Provider retry delays over ten seconds end the lookup. A redirect back to the
directory with an invalid-ID message becomes a per-row error. Browser challenges have
a bounded wait and produce an upstream error if verification does not finish.

Staff verification runs in the web framework's thread pool. A process-wide semaphore
limits browser sessions to one, and context managers release the browser and slot on
success or failure. The HTTP `SocietyClient` remains available through
`SOCIETY_TRANSPORT=http` for troubleshooting.

Production sets `SOCIETY_TRANSPORT=worker`. `RemoteSocietyClient` places short-lived
member-ID requests in SQLite. `lss_report.worker` polls from the local computer using
a scoped credential, navigates the fixed Society endpoint, and returns HTML using a
single-use lease. `parse_member_page` still runs on the server. Both manual and scheduled
scans, plus staff ID verification, use this path. Worker credentials cannot access
manager pages or exports. Offline workers, expired replies, and roster changes fail a
scan while preserving the latest completed results.

`parse_member_page` reads the identity block and each certification card. A member ID
mismatch is a hard error — the Society returned somebody else. A **name** mismatch is only
a warning, because the roster genuinely contains typos and blanking those rows would lose
real certification data.

Cards come in two shapes. A current card carries a `Certification Date`. Some expired cards
carry only an `Expired On` value, which is worked backwards through the column's validity
period so every column derives its expiry the same way.

### The Red Cross validator

`lss_report/redcross.py` is the second collector. The Red Cross validates one certificate
at a time — number plus the holder's last name — and renders the answer into a single
paragraph, so `parse_validation` reads that paragraph and nothing else. Three outcomes:

| Result | Meaning |
| --- | --- |
| A `RedCrossCertificate` | The pair validated. Carries the award title and the expiry. |
| `None` | `No Certificate found` — the number and last name do not go together. |
| `ParseError` | The page said something the parser does not recognise. |

The validator publishes an **expiry** where the Society publishes a **certification date**,
so the two are reconciled before either reaches the grid. A Red Cross first aid card runs
three years, which is exactly the period the Aquatic Centre declines to honour; taking the
published expiry at face value would silently grant staff a third year. `ISSUER_VALIDITY_YEARS`
works the expiry back to the course date, and each column then applies its own validity —
two years for `FA`, one for `CPR-C` — the same arithmetic used for an `Expired On` card.

A failed Red Cross lookup is a **warning**, not an error. Society awards and any other Red
Cross certificate are unaffected; the corresponding cell falls back to its other sources, and the reason lands in
Diagnostics under the `redcross` kind. An outage at the Red Cross cannot fail a scan.

### Preferred names

`MemberRecord.display_name` returns `configured_name`; `Staff.display_name` returns the
roster's `name`. Grid rows, HTML pages, all six download renderers, and reminder emails
use these preferred names. The Society name remains a separate value for warnings,
matching, and the Staff page's **Use this** action. A scan updates only `society_name`;
explicit adoption copies it to `name`.

Web exports read the current preferred name from the roster, even for an older scan.
Reminder history joins the current staff row. Scan errors are associated by member ID,
so changing a name cannot hide a recorded lookup failure. Red Cross scanning matches on
the Society profile's name when available, and add/edit verification uses the stored or
newly verified Society name instead of treating the preferred display name as a match key.

### Row building

`grid.build_grid` turns records into rows. Per column it picks the best award: a confirmed
mapping beats a provisional one, and otherwise the latest expiry wins, which is how an
original plus two recerts collapses into one cell.

Status thresholds, as of the scan date:

| Status | Condition |
| --- | --- |
| `EXPIRED` | Expiry is before today |
| `EXPIRING` | Expiry is within 30 days |
| `CURRENT` | Anything later |
| `MISSING` | No award on record for that column |

It also cross-checks each computed status against the Society's own `card--expired` class
and records disagreements. `FA` and `CPR-C` are excluded from that check, because house
policy is shorter than the Society's and every staff member would otherwise disagree.

### Renderers

`excel.py` and `pdf.py` are two renderers over the same `Grid`. `theme.py` holds the fill
colours sampled from the original hand-maintained form, so the generated sheet matches what
staff already read. PDFs use portrait letter pages. Large certification and locker tables
paginate; the first aider posting chart is scaled to fit one page.

### Supervisor locker reports

`lockers.py` defines `LockerReport`, `LockerRow`, and `LockerExpiry`, shared by the page and
both download renderers. The route reads active supervisors at request time, computes
expiry from `Staff.fit_test_date` and `Staff.cartridge_date`, and uses the current
`America/Edmonton` date. `LockerExpiry.for_date` delegates to `grid.status_for`, so the
page, Excel, and PDF share the same boundaries and `theme.STATUS_FILL` colours.

Lockers always have five columns. Workbook dates are real Excel dates, locker numbers
retain leading zeroes, and text beginning with `=` remains literal. PDF text is escaped,
large rosters paginate, and column headings repeat. Neither export requires a scan.

`ScanRepository._reminder_rows` adds fit test and cartridge expiries for active
supervisors to the effective certification cells. With no completed scan, manual
certifications and locker dates still feed `due` and `upcoming`. Both locker dates use
`notification_log` and the existing reminder ladder; the mail text asks staff to book a
new fit test or arrange a cartridge replacement.

### The web application

| Module | Responsibility |
| --- | --- |
| `settings.py` | Environment parsing and validation. Frozen dataclass; the manager allowlist lives here. |
| `db.py` | One shared `sqlite3` connection guarded by an `RLock`. |
| `files.py` | Uploaded copies of certificates: what is accepted, and where the bytes go. |
| `repository.py` | All SQL. `StaffRepository` owns the roster; `ScanRepository` owns scans, results, notes, and the reminder schedule. |
| `auth.py` | Sign-in code issue and redeem, rate limiting, revocable sessions and signed pending cookies. |
| `scans.py` | `verify_member_code` and `verify_red_cross_number` for roster entry, `run_scan`, and `ScanRunner` — the worker thread. |
| `notify.py` | The `Channel` protocol, the Resend email channel, and reminder deduplication. |
| `scheduler.py` | A daemon thread ticking once a minute, firing the weekly scan and the daily reminder pass. |
| `app.py` | Route definitions and dependency wiring. |
| `server.py` | The `lss-web` entry point: argument parsing, seeding, uvicorn. |

## Data flow

A scan is asynchronous. The HTTP request that starts it returns immediately, because 45
lookups at 1.1 seconds each take about a minute.

```mermaid
sequenceDiagram
  participant M as Manager
  participant A as FastAPI route
  participant T as Scan thread
  participant S as Society
  participant X as Red Cross
  participant D as SQLite
  M->>A: POST /scan
  A->>T: start(triggered_by)
  A-->>M: 303 redirect, immediately
  T->>D: INSERT scan, status running
  loop each roster member
    T->>S: GET member page
    S-->>T: awards and dates
    opt member has a certificate number
      T->>X: GET validate certificate
      X-->>T: award title and expiry
    end
  end
  T->>D: store rows and notes, status complete
  M->>A: GET / on reload
  A->>D: read latest complete scan
  A-->>M: rendered grid
```

Only one scan runs at a time — `ScanRunner` holds a lock and refuses to start a second.
The scheduler additionally claims the day in memory before starting, because the worker
thread writes its scan row asynchronously and the database guard alone can miss a fast
second tick.

### Database schema

On startup, `db.initialise` upgrades legacy public row IDs, applies `schema.sql`, and
runs `db.migrate`. The migration checks `PRAGMA table_info` against
`_ADDED_COLUMNS` and uses `ALTER TABLE` when a column is missing.

| Table | Holds |
| --- | --- |
| `staff` | Active and archived roster entries with identity, award lookup fields, role flags, locker details, and optional criminal record check date. `removed_at` marks archived rows. |
| `manual_cert` | Certification dates entered by hand, one per staff member per column. |
| `certificate_file` | An uploaded copy of a certificate: its own name, kind, size, uploader, and the generated name its bytes are stored under. |
| `pending_file_delete` | Generated storage names queued for cleanup when a file record is removed. |
| `scan` | One row per scan: start, finish, status, who triggered it. |
| `scan_result` | One row per staff member per column: expiry, status, source award, provisional flag. |
| `scan_note` | Diagnostics for a scan, keyed by kind: `error`, `name`, `unmapped`, `disagreement`, `redcross`. |
| `worker_job` | Temporary Society lookup requests, leases, and replies. |
| `worker_presence` | Timestamp of the latest worker poll. |
| `login_token` | Single-use sign-in codes, stored as a keyed digest, with an expiry. |
| `login_attempt` | Rate-limit ledger, keyed by address and by client IP. |
| `manager_session` | Server-side session digests, manager address, and expiry. |
| `notification_log` | Every reminder sent. Doubles as the deduplication key. |
| `audit` | Every roster change, with actor and timestamp. |

Three indexes carry design intent rather than performance:

```sql
CREATE UNIQUE INDEX staff_active_nonblank_code
    ON staff (member_code) WHERE removed_at IS NULL AND member_code <> '';
```

The index enforces uniqueness for nonblank primary member codes on active roster entries.
The repository also checks secondary codes for conflicts. A new entry may reuse a code
from an archived record.

```sql
CREATE UNIQUE INDEX notification_once
    ON notification_log (staff_id, column_code, expiry_date, threshold, channel);
```

One reminder per staff member, award, expiry, ladder step, and channel. Re-running a scan
cannot replay reminders, and neither can a restart.

```sql
CREATE UNIQUE INDEX manual_cert_once ON manual_cert (staff_id, column_code);
```

One hand-entered date per staff member per column. Saving the edit panel replaces what is
there rather than accumulating entries, which is what lets a blank field mean "clear it".

Manual dates are folded in on **read**, by `repository.effective_cells`, not written into
`scan_result`. The dashboard, the exports, and the reminder schedule all go through it, so
a date entered at 9am moves that afternoon's reminder without waiting for a scan, and
`scan_result` stays a faithful record of what the two verifiable sources actually said.

### Stored copies of certificates

The two verifiable sources answer whether a certification is current. Neither hands back
the card, so a copy — a scan, or a photograph taken on a phone — is uploaded by hand and
kept as the evidence behind the row.

The bytes go to a flat directory (`UPLOADS_PATH`, by default `uploads/` beside the
database) under a generated random name; `certificate_file` holds the rest. Files are kept
out of SQLite so that one volume backup covers both, and so serving a large PDF does not
read it through the database connection every request thread shares.

`files.py` decides what may be stored, and it decides from the file's own leading bytes.
The filename and the browser's content type are treated as claims, not evidence: they are
kept for display and ignored for everything else, so a script renamed `.pdf` is refused
rather than stored and later handed back to somebody's browser. The size limit is applied
while the bytes stream in, since a declared `Content-Length` is the caller's to understate.
On the way out, a copy is always an attachment with `X-Content-Type-Options: nosniff` — it
was uploaded by a manager but it is served from the application's own origin, and it is
not given the chance to run there.

## Directory layout

Only the paths that matter.

```text
lss_report/
├── awards.py          Award title to column mapping, validity, expiry arithmetic
├── scraper.py         Society HTTP client and page parser
├── redcross.py        Red Cross validator client and result parser
├── models.py          StaffMember, Certification, MemberRecord, CellStatus
├── grid.py            Row building, best-award selection, status thresholds
├── lockers.py         Supervisor report rows and shared expiry status
├── excel.py           Certification, first aider, and locker workbooks
├── pdf.py             Certification, first aider, and locker PDFs
├── theme.py           Fill colours sampled from the original form
├── config.py          Dotenv loading and staff.json validation
├── cli.py             lss-report, for maintenance and debugging
└── web/
    ├── app.py         Routes
    ├── server.py      lss-web entry point
    ├── files.py       Upload validation and on-disk storage of certificate copies
    ├── schema.sql     The ten tables
    └── templates/     Jinja pages
scripts/
├── extract_roster.py  Rebuilds staff.json from a certification form PDF
└── run-local.ps1      Venv, install, live scan, write report.pdf and report.xlsx
tests/                 Offline tests, including supervisor lockers and downloads
```

## Design decisions

**Expiry is computed, not read.** Verified against the live site: a member page publishes
Name, Member ID, award titles, and certification dates, and nothing else. An earlier
version tried to parse an expiry out of a card modal and returned `None` for every award in
production, which meant the "expiring soon" highlight had never once fired.

**Raw `sqlite3`, one connection, one lock.** The application is single-process and handles
a handful of requests a week. A connection pool or an ORM would be more machinery than the
workload justifies. The lock is not optional, though: request threads and the scan worker
share the connection, and a rollback in one thread would otherwise discard another thread's
uncommitted rows.

**A daemon thread instead of a scheduling library.** Two jobs on one always-on machine do
not justify the dependency. Both jobs are idempotent — a repeat scan on the same day is
skipped by date, and reminders are deduplicated in the database — so a mid-day restart
cannot double-fire.

**Always-on rather than scale-to-zero.** The scheduler needs a live process, and a Fly
volume attaches to exactly one machine at a time, so splitting the scheduler onto a second
machine is not available either. See [Deployment](deployment.md).

**Soft delete.** Removing a staff member sets `removed_at` and keeps their historical
`scan_result` rows, so a past report stays reproducible and their member code becomes free
again.

**One channel today, a protocol anyway.** `notify.Channel` is a `Protocol` with a single
implementation. The indirection costs almost nothing and means a second delivery channel
can be added without touching the scheduler or the deduplication logic.

{{ support() }}
