PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS staff (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    revision      INTEGER NOT NULL DEFAULT 1,
    society_name  TEXT,
    member_code   TEXT NOT NULL,
    -- Some staff have certifications split across two Society profiles.
    member_code_2 TEXT,
    email         TEXT,
    phone         TEXT,
    -- Existing values are Standard First Aid certificates. CPR-C may be issued as
    -- a separate certificate, so it has its own optional number.
    red_cross_number TEXT,
    red_cross_cpr_number TEXT,
    supervisor    INTEGER NOT NULL DEFAULT 0,
    first_aid_instructor INTEGER NOT NULL DEFAULT 0,
    crc_date      TEXT,
    locker_number TEXT,
    fit_test_date TEXT,
    cartridge_date TEXT,
    boot_size     TEXT,
    away          INTEGER NOT NULL DEFAULT 0,
    sms_consent_at TEXT,
    removed_at    TEXT,
    created_at    TEXT NOT NULL
);

-- Blank member codes are used for staff who only need contact details.
CREATE UNIQUE INDEX IF NOT EXISTS staff_active_nonblank_code
    ON staff (member_code) WHERE removed_at IS NULL AND member_code <> '';

-- A certification earned outside the two verifiable sources — a third-party course,
-- an employer-run recert — recorded by hand. It is an extra source rather than an
-- override: the better of the manual entry and the scanned award wins, so entering
-- an old date cannot hide a current award.
CREATE TABLE IF NOT EXISTS manual_cert (
    id                 INTEGER PRIMARY KEY,
    staff_id           INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    column_code        TEXT NOT NULL,
    certification_date TEXT NOT NULL,
    created_at         TEXT NOT NULL
);

-- One manual date per staff member per column: saving the edit panel replaces it.
CREATE UNIQUE INDEX IF NOT EXISTS manual_cert_once ON manual_cert (staff_id, column_code);

-- A scanned or photographed copy of a certificate, kept as evidence behind a roster
-- row. The bytes live in the uploads directory under a generated name; this table
-- holds what the manager needs to see -- their own file name, its kind and size --
-- and who put it there.
CREATE TABLE IF NOT EXISTS certificate_file (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id     INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    filename     TEXT NOT NULL,
    stored_name  TEXT NOT NULL UNIQUE,
    content_type TEXT NOT NULL,
    size_bytes   INTEGER NOT NULL,
    uploaded_by  TEXT NOT NULL,
    uploaded_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS certificate_file_staff ON certificate_file (staff_id);

CREATE TABLE IF NOT EXISTS scan (
    id           INTEGER PRIMARY KEY,
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    status       TEXT NOT NULL,
    triggered_by TEXT NOT NULL,
    detail       TEXT
);

-- Short-lived Society page requests for an outbound-polling local scanner.
-- HTML is removed as soon as the waiting request consumes it, or on expiry.
CREATE TABLE IF NOT EXISTS worker_job (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    member_code TEXT NOT NULL,
    status TEXT NOT NULL,
    lease_hash TEXT,
    created_at REAL NOT NULL,
    completed_at REAL,
    html TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS worker_presence (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    seen_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS scan_result (
    id           INTEGER PRIMARY KEY,
    scan_id      INTEGER NOT NULL REFERENCES scan(id) ON DELETE CASCADE,
    staff_id     INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    column_code  TEXT NOT NULL,
    expiry_date  TEXT,
    status       TEXT NOT NULL,
    source_award TEXT,
    provisional  INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS scan_result_scan ON scan_result (scan_id);

CREATE TABLE IF NOT EXISTS scan_note (
    id       INTEGER PRIMARY KEY,
    scan_id  INTEGER NOT NULL REFERENCES scan(id) ON DELETE CASCADE,
    kind     TEXT NOT NULL,
    detail   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS login_token (
    id         INTEGER PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    last_sent_at TEXT,
    email      TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at    TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS login_attempt (
    id         INTEGER PRIMARY KEY,
    identifier TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS login_attempt_lookup ON login_attempt (identifier, created_at);

CREATE TABLE IF NOT EXISTS notification_log (
    id          INTEGER PRIMARY KEY,
    staff_id    INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    column_code TEXT NOT NULL,
    expiry_date TEXT NOT NULL,
    threshold   INTEGER NOT NULL,
    channel     TEXT NOT NULL,
    sent_at     TEXT NOT NULL
);

-- The dedupe key: one reminder per staff member, award, expiry, ladder step and
-- channel. Re-running a scan, or adding a channel later, cannot replay old reminders.
-- staff.phone and staff.sms_consent_at are retained but unused; they hold data for a
-- possible future channel and dropping them would need a migration on a live database.
CREATE UNIQUE INDEX IF NOT EXISTS notification_once
    ON notification_log (staff_id, column_code, expiry_date, threshold, channel);

CREATE TABLE IF NOT EXISTS audit (
    id         INTEGER PRIMARY KEY,
    actor      TEXT NOT NULL,
    action     TEXT NOT NULL,
    target     TEXT,
    detail     TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS manager_session (
    digest TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

-- Commit file cleanup alongside the metadata change so a restart can finish it.
CREATE TABLE IF NOT EXISTS pending_file_delete (stored_name TEXT PRIMARY KEY);
CREATE TRIGGER IF NOT EXISTS enqueue_file_delete AFTER DELETE ON certificate_file
BEGIN
    INSERT OR IGNORE INTO pending_file_delete(stored_name) VALUES (OLD.stored_name);
END;
