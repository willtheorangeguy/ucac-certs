import json
from datetime import date

import pytest

from lss_report.web.repository import DuplicateMemberCode, StaffRepository


@pytest.fixture
def staff(database) -> StaffRepository:
    return StaffRepository(database)


def test_add_normalises_and_records_an_audit_entry(staff, database):
    member = staff.add(name="  Robin   Rivers ", member_code=" rrv001 ", actor="manager@example.org")
    assert member.name == "Robin Rivers"
    assert member.member_code == "RRV001"
    audit = database.query("SELECT * FROM audit")
    assert audit[0]["action"] == "staff.add"
    assert audit[0]["actor"] == "manager@example.org"


def test_duplicate_active_member_code_is_refused(staff):
    staff.add(name="Robin Rivers", member_code="RRV001")
    with pytest.raises(DuplicateMemberCode):
        staff.add(name="Someone Else", member_code="rrv001")


def test_second_member_code_round_trips_and_is_unique_across_both_boxes(staff):
    member = staff.add(
        name="Robin Rivers", member_code="RRV001", member_code_2=" alt002 "
    )
    assert member.member_code_2 == "ALT002"
    assert member.member_codes == ("RRV001", "ALT002")

    with pytest.raises(DuplicateMemberCode):
        staff.add(name="Someone Else", member_code="ALT002")
    with pytest.raises(DuplicateMemberCode):
        staff.add(name="Another Person", member_code="NEW003", member_code_2="RRV001")


def test_removed_member_disappears_from_the_roster_but_can_be_re_added(staff):
    member = staff.add(name="Robin Rivers", member_code="RRV001")
    staff.remove(member.id, actor="manager@example.org")
    assert staff.active() == []
    # The unique index is partial, so the same code is free again.
    again = staff.add(name="Robin Rivers", member_code="RRV001")
    assert again.id != member.id


def test_remove_is_a_soft_delete_so_history_survives(staff, database):
    member = staff.add(name="Robin Rivers", member_code="RRV001")
    staff.remove(member.id, actor="manager@example.org")
    row = database.query_one("SELECT removed_at FROM staff WHERE id = ?", (member.id,))
    assert row["removed_at"] is not None


def test_update_only_touches_permitted_fields(staff):
    member = staff.add(name="Robin Rivers", member_code="RRV001")
    staff.update(member.id, actor="manager@example.org", email="robin@example.org", id=999)
    refreshed = staff.get(member.id)
    assert refreshed.email == "robin@example.org"
    assert refreshed.id == member.id


def test_roster_sorts_away_staff_last(staff):
    staff.add(name="Zoe Active", member_code="AAA111")
    staff.add(name="Aaron Away", member_code="BBB222", away=True)
    assert [member.name for member in staff.active()] == ["Zoe Active", "Aaron Away"]


def test_seed_imports_once_then_never_again(staff, tmp_path):
    path = tmp_path / "staff.json"
    path.write_text(
        json.dumps([{"name": "Robin Rivers", "memberCode": "RRV001", "away": True}]), encoding="utf-8"
    )
    assert staff.seed_from_file(path) == 1
    assert staff.seed_from_file(path) == 0
    assert staff.active()[0].away is True


def test_a_scan_left_running_is_closed_out(database):
    from lss_report.web.repository import ScanRepository

    scans = ScanRepository(database)
    scan_id = scans.start(triggered_by="manager@example.org")

    assert scans.abandon_running() == 1

    latest = scans.latest()
    assert latest["status"] == "failed"
    assert latest["finished_at"] is not None
    assert "restart" in latest["detail"]
    assert scans.latest_complete_id() is None
    # Idempotent: a second pass finds nothing left to close.
    assert scans.abandon_running() == 0


def test_closing_out_running_scans_leaves_completed_ones_alone(database):
    from lss_report.web.repository import ScanRepository

    scans = ScanRepository(database)
    finished = scans.start(triggered_by="manager@example.org")
    with database.write() as connection:
        connection.execute(
            "UPDATE scan SET status = 'complete', finished_at = '2026-01-01T00:00:00'"
            " WHERE id = ?",
            (finished,),
        )

    assert scans.abandon_running() == 0
    assert scans.latest_complete_id() == finished


def test_red_cross_number_round_trips_through_the_roster(staff):
    member = staff.add(name="Robin Rivers", member_code="RRV001")
    staff.update(member.id, actor="manager@example.org", red_cross_number="103575156")
    assert staff.get(member.id).red_cross_number == "103575156"
    assert staff.get(member.id).as_member().red_cross_number == "103575156"


def test_separate_red_cross_cpr_number_round_trips_through_the_roster(staff):
    member = staff.add(
        name="Robin Rivers",
        member_code="RRV001",
        red_cross_number="103575156",
        red_cross_cpr_number="204686267",
    )
    assert member.red_cross_fa_number == "103575156"
    assert member.red_cross_cpr_number == "204686267"


def test_a_member_code_already_on_the_roster_cannot_be_moved_onto_another_row(staff):
    first = staff.add(name="Robin Rivers", member_code="RRV001")
    second = staff.add(name="Sam Summers", member_code="SSM002")
    with pytest.raises(DuplicateMemberCode):
        staff.update(second.id, actor="manager@example.org", member_code="rrv001")
    assert staff.get(first.id).member_code == "RRV001"


def test_a_manual_date_is_stored_once_per_column_and_can_be_cleared(staff):
    member = staff.add(name="Robin Rivers", member_code="RRV001")
    staff.set_manual_cert(member.id, "FA", date(2025, 3, 1), actor="manager@example.org")
    staff.set_manual_cert(member.id, "FA", date(2025, 4, 1), actor="manager@example.org")
    assert staff.manual_certs(member.id) == {"FA": "2025-04-01"}

    staff.set_manual_cert(member.id, "FA", None, actor="manager@example.org")
    assert staff.manual_certs(member.id) == {}


def test_a_manual_date_for_an_untracked_column_is_refused(staff):
    member = staff.add(name="Robin Rivers", member_code="RRV001")
    with pytest.raises(ValueError):
        staff.set_manual_cert(member.id, "XX", date(2025, 3, 1), actor="manager@example.org")


def test_a_database_predating_the_red_cross_column_gains_it(tmp_path):
    import sqlite3

    from lss_report.web.db import Database

    path = tmp_path / "old.sqlite3"
    old = sqlite3.connect(path)
    old.row_factory = sqlite3.Row
    old.execute(
        "CREATE TABLE staff (id INTEGER PRIMARY KEY, name TEXT NOT NULL, society_name TEXT,"
        " member_code TEXT NOT NULL, email TEXT, phone TEXT, away INTEGER NOT NULL DEFAULT 0,"
        " sms_consent_at TEXT, removed_at TEXT, created_at TEXT NOT NULL)"
    )
    old.execute(
        "INSERT INTO staff (name, member_code, created_at) VALUES ('Robin Rivers', 'RRV001', '')"
    )
    old.execute(
        "CREATE UNIQUE INDEX staff_active_code ON staff (member_code) WHERE removed_at IS NULL"
    )
    old.commit()
    old.close()

    # CREATE TABLE IF NOT EXISTS leaves the older table alone, so opening the database
    # has to add the column itself rather than relying on the schema file.
    database = Database(path)
    try:
        assert StaffRepository(database).active()[0].red_cross_number is None
        assert StaffRepository(database).active()[0].red_cross_cpr_number is None
        assert StaffRepository(database).active()[0].member_code_2 is None
        assert StaffRepository(database).active()[0].supervisor is False
        assert StaffRepository(database).active()[0].fit_test_expiry is None
        assert StaffRepository(database).active()[0].cartridge_expiry is None
        assert StaffRepository(database).active()[0].locker_number is None
        assert StaffRepository(database).active()[0].boot_size is None
        roster = StaffRepository(database)
        assert roster.active()[0].first_aid_instructor is False
        assert roster.active()[0].crc_date is None
        roster.add(name="Instructor One", member_code="", first_aid_instructor=True)
        roster.add(name="Instructor Two", member_code="", first_aid_instructor=True)
    finally:
        database.close()


def test_locker_details_round_trip_and_calendar_expiries(staff):
    member = staff.add(
        name="Robin Rivers", member_code="RRV001", supervisor=True,
        locker_number="007", fit_test_date="2024-02-29",
        cartridge_date="2024-02-29", boot_size="9.5",
    )
    assert member.supervisor is True
    assert member.locker_number == "007"
    assert member.fit_test_expiry == date(2026, 2, 28)
    assert member.cartridge_expiry == date(2029, 2, 28)
    assert member.boot_size == "9.5"
    staff.update(member.id, actor="manager", supervisor=False, fit_test_date=None)
    updated = staff.get(member.id)
    assert updated.supervisor is False
    assert updated.fit_test_expiry is None
    assert updated.locker_number == "007"


def test_retention_purge_expires_only_old_archive(staff, settings, database, monkeypatch):
    import io
    from lss_report.web import server
    from lss_report.web.files import FileStore

    monkeypatch.setattr(server, "load_settings", lambda: settings)
    old = staff.add(name="Former employee", member_code="OLD")
    recent = staff.add(name="Recent employee", member_code="NEW")
    stored = FileStore(settings.uploads_path).save(io.BytesIO(b"%PDF-sample"))
    staff.add_file(old.id, filename="card.pdf", stored_name=stored.stored_name,
                   content_type="application/pdf", size_bytes=stored.size, actor="manager")
    staff.remove(old.id, actor="manager")
    staff.remove(recent.id, actor="manager")
    with database.write() as connection:
        connection.execute("UPDATE staff SET removed_at='2000-01-01' WHERE id=?", (old.id,))
    assert server.main(["--purge-older-than-days", "30"]) == 0
    assert staff.get(old.id) is None
    assert staff.get(recent.id)
    assert not (settings.uploads_path / stored.stored_name).exists()


def test_migrated_public_ids_survive_purge_and_restart(tmp_path):
    import sqlite3
    from lss_report.web.db import Database, SCHEMA

    path = tmp_path / "old.sqlite3"
    with sqlite3.connect(path) as old:
        old.executescript(SCHEMA.read_text().replace("PRIMARY KEY AUTOINCREMENT", "PRIMARY KEY"))
        old.execute("INSERT INTO staff(id,name,member_code,created_at) VALUES (7,'Old','OLD','')")
        old.execute("INSERT INTO certificate_file VALUES (9,7,'card.pdf','card.pdf','application/pdf',5,'manager','')")
    old.close()
    db = Database(path)
    try:
        assert StaffRepository(db).file(9).staff_id == 7
        with db.write() as conn:
            conn.execute("DELETE FROM staff WHERE id=7")
        assert db.query_one("SELECT stored_name FROM pending_file_delete")[0] == "card.pdf"
    finally:
        db.close()
    db = Database(path)
    try:
        repo = StaffRepository(db)
        new = repo.add(name="New", member_code="NEW")
        file = repo.add_file(new.id, filename="new.pdf", stored_name="new.pdf",
                             content_type="application/pdf", size_bytes=5, actor="manager")
        assert new.id > 7 and file.id > 9
        assert repo.get(7) is None and repo.file(9) is None
    finally:
        db.close()
