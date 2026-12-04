import pytest
from fastapi.testclient import TestClient

from lss_report.awards import CPR_C, FIRST_AID
from lss_report.web.app import create_app
from lss_report.web.auth import PENDING_COOKIE, SESSION_COOKIE, Auth
from lss_report.web.repository import StaffRepository
from lss_report.web.scans import Verification

PROTECTED = [
    "/",
    "/staff",
    "/lockers",
    "/lockers.xlsx",
    "/lockers.pdf",
    "/reminders",
    "/diagnostics",
    "/export.xlsx",
    "/export.pdf",
    "/workplace-first-aiders.xlsx",
    "/workplace-first-aiders.pdf",
    "/staff/1/files/1",
]


@pytest.fixture
def client(settings, database):
    app = create_app(settings, database)
    with TestClient(app, headers={"Origin": settings.base_url}, follow_redirects=False) as test_client:
        yield test_client


@pytest.fixture
def signed_in(client, database, settings):
    client.cookies.set(SESSION_COOKIE, Auth(database, settings).create_session("manager@example.org"))
    return client


@pytest.mark.parametrize("path", PROTECTED)
def test_every_page_requires_a_session(client, path):
    response = client.get(path)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_login_responds_identically_for_managers_and_strangers(client):
    manager = client.post("/login", data={"email": "manager@example.org"})
    stranger = client.post("/login", data={"email": "stranger@example.org"})
    assert manager.headers["location"] == "/login?sent=1"
    assert stranger.headers["location"] == "/login?sent=1"


def test_stranger_never_gets_a_code(client, database):
    client.post("/login", data={"email": "stranger@example.org"})
    assert database.query("SELECT id FROM login_token") == []


def test_the_code_form_signs_a_manager_in(client, database, settings):
    auth = Auth(database, settings)
    code = auth.issue_login_code("manager@example.org", client="testclient")
    client.cookies.set(PENDING_COOKIE, auth.create_pending("manager@example.org"))
    response = client.post("/verify", data={"code": code})
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert SESSION_COOKIE in response.headers["set-cookie"]


def test_signed_in_manager_sees_the_dashboard(signed_in):
    response = signed_in.get("/")
    assert response.status_code == 200
    assert "Certification Overview" in response.text


def test_adding_staff_verifies_the_member_id_first(signed_in, database, monkeypatch):
    calls = []

    def fake_verify(code, name, **kwargs):
        import asyncio

        # Sync Playwright must never run on FastAPI's asyncio event loop.
        with pytest.raises(RuntimeError):
            asyncio.get_running_loop()
        calls.append(code)
        return Verification(ok=True, society_name="Robin A Rivers")

    monkeypatch.setattr("lss_report.web.app.verify_member_code", fake_verify)
    response = signed_in.post("/staff", data={"name": "Robin Rivers", "member_code": "rrv001"})
    assert response.status_code == 303
    assert calls == ["RRV001"]
    member = StaffRepository(database).active()[0]
    assert member.member_code == "RRV001"
    assert member.society_name == "Robin A Rivers"


def test_first_aid_instructors_only_need_contact_details(signed_in, database, monkeypatch):
    from bs4 import BeautifulSoup

    def unexpected_lookup(*args, **kwargs):
        pytest.fail("First Aid Instructor changes should not look up certificates")

    monkeypatch.setattr("lss_report.web.app.verify_member_code", unexpected_lookup)
    monkeypatch.setattr("lss_report.web.app.verify_red_cross_number", unexpected_lookup)
    contact = {"first_aid_instructor": "true", "name": "Robin Rivers"}
    assert signed_in.post("/staff", data=contact).status_code == 422
    for name, email in (("Robin Rivers", "robin@example.org"), ("Amrit Tiu", "amrit@example.org")):
        response = signed_in.post("/staff", data={**contact, "name": name, "email": email})
        assert response.headers["location"] == "/staff"

    roster = StaffRepository(database)
    amrit, robin = roster.active()
    assert all(member.first_aid_instructor and not member.member_code for member in (amrit, robin))
    response = signed_in.post(
        f"/staff/{robin.id}/edit", data={**contact, "email": "robin.new@example.org"}
    )
    assert response.headers["location"] == "/staff"

    page = BeautifulSoup(signed_in.get("/staff").text, "html.parser")
    section = page.find("h2", string="First Aid Instructors").parent
    assert "robin.new@example.org" in section.get_text()
    edit = page.select_one(f"#edit-{robin.id}")
    assert edit.select_one('input[name="first_aid_instructor"]').has_attr("checked")
    assert edit.select_one('input[name="member_code"]').has_attr("disabled")
    assert edit.select_one('input[name="email"]').has_attr("required")


@pytest.mark.parametrize("instructor", [False, True])
def test_crc_is_optional_and_can_be_saved_or_cleared(signed_in, database, monkeypatch, instructor):
    from bs4 import BeautifulSoup

    calls = []

    def verify(code, name, **kwargs):
        calls.append(code)
        return Verification(ok=True, society_name=name)

    monkeypatch.setattr("lss_report.web.app.verify_member_code", verify)
    form = {"name": "Robin Rivers", "email": "robin@example.org"}
    form.update({"first_aid_instructor": "true"} if instructor else {"member_code": "RRV001"})
    assert signed_in.post("/staff", data=form).headers["location"] == "/staff"
    roster = StaffRepository(database)
    [member] = roster.active()
    assert member.crc_date is None

    edit_url = f"/staff/{member.id}/edit"
    assert signed_in.post(edit_url, data={**form, "crc_date": "2024-02-29"}).headers["location"] == "/staff"
    assert roster.get(member.id).crc_date == "2024-02-29"
    overview = BeautifulSoup(signed_in.get("/").text, "html.parser")
    assert [th.get_text(strip=True) for th in overview.select("thead th")][-2:] == ["CRC", "LS#"]
    assert overview.select_one("tbody tr").find_all("td")[-2].get_text(strip=True) == "2027-02-28"

    page = BeautifulSoup(signed_in.get("/staff").text, "html.parser")
    for dialog_id in ("add-staff", f"edit-{member.id}"):
        dialog = page.select_one(f"#{dialog_id}")
        assert dialog.find_all("h3")[-1].get_text(strip=True) == "Criminal Record Check"
        check = dialog.select_one('input[name="crc_date"]')
        assert check["value"] == ("" if dialog_id == "add-staff" else "2024-02-29")
        assert not check.has_attr("required")
        assert not check.find_parent("fieldset")

    for invalid in ("2026-02-30", "9999-01-01"):
        assert "CRC date" in signed_in.post(edit_url, data={**form, "crc_date": invalid}).text
        assert roster.get(member.id).crc_date == "2024-02-29"
    assert signed_in.post(edit_url, data=form).headers["location"] == "/staff"
    assert roster.get(member.id).crc_date == "2024-02-29"
    assert signed_in.post(edit_url, data={**form, "crc_date": ""}).headers["location"] == "/staff"
    assert roster.get(member.id).crc_date is None
    assert calls == ([] if instructor else ["RRV001"])


def test_disabling_crc_hides_it_and_preserves_the_saved_date(database, settings):
    from dataclasses import replace

    roster = StaffRepository(database)
    member = roster.add(name="Robin Rivers", member_code="RRV001", crc_date="2024-02-29")
    config = replace(settings, crc_enabled=False)
    app = create_app(config, database)
    with TestClient(app, headers={"Origin": settings.base_url}, follow_redirects=False) as client:
        client.cookies.set(SESSION_COOKIE, Auth(database, config).create_session("manager@example.org"))
        assert "Criminal Record Check" not in client.get("/staff").text
        assert "2027-02-28" not in client.get("/").text
        response = client.post(f"/staff/{member.id}/edit", data={"crc_date": "2025-06-01"})
        assert response.headers["location"] == "/staff"
    assert roster.get(member.id).crc_date == "2024-02-29"


def test_adding_staff_verifies_and_saves_a_second_member_id(
    signed_in, database, monkeypatch
):
    calls = []

    def fake_verify(code, name, **kwargs):
        calls.append(code)
        return Verification(ok=True, society_name="Robin Rivers")

    monkeypatch.setattr("lss_report.web.app.verify_member_code", fake_verify)
    signed_in.post(
        "/staff",
        data={
            "name": "Robin Rivers",
            "member_code": "rrv001",
            "member_code_2": "alt002",
        },
    )

    member = StaffRepository(database).active()[0]
    assert calls == ["RRV001", "ALT002"]
    assert member.member_code_2 == "ALT002"


def test_a_bad_member_id_is_refused_and_not_stored(signed_in, database, monkeypatch):
    monkeypatch.setattr(
        "lss_report.web.app.verify_member_code",
        lambda code, name, **kwargs: Verification(ok=False, error="Member ID was not found."),
    )
    response = signed_in.post("/staff", data={"name": "Ghost", "member_code": "ZZZZZZ"})
    assert response.status_code == 422
    assert "Member ID was not found" in response.text
    assert StaffRepository(database).active() == []


def test_non_alphanumeric_member_id_is_rejected_without_a_lookup(signed_in, database, monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError("should not reach the Society")

    monkeypatch.setattr("lss_report.web.app.verify_member_code", explode)
    signed_in.post("/staff", data={"name": "Ghost", "member_code": "AB-123"})
    assert StaffRepository(database).active() == []


def test_removing_staff_takes_them_off_the_roster(signed_in, database, monkeypatch):
    monkeypatch.setattr(
        "lss_report.web.app.verify_member_code",
        lambda code, name, **kwargs: Verification(ok=True, society_name="Robin Rivers"),
    )
    signed_in.post("/staff", data={"name": "Robin Rivers", "member_code": "RRV001"})
    member = StaffRepository(database).active()[0]
    signed_in.post(f"/staff/{member.id}/remove", data={"revision": member.revision})
    assert StaffRepository(database).active() == []


def test_export_without_a_scan_is_a_clean_404(signed_in):
    assert signed_in.get("/export.xlsx").status_code == 404


def test_healthz_needs_no_session(client):
    assert client.get("/healthz").json() == {"ok": True}


def test_startup_closes_out_a_scan_that_a_restart_interrupted(settings, database):
    from lss_report.web.repository import ScanRepository

    scans = ScanRepository(database)
    scans.start(triggered_by="manager@example.org")

    # Standing the app up is what reconciles the row, so the dashboard cannot report a
    # scan permanently in progress after a deploy took its thread with it.
    with TestClient(create_app(settings, database), headers={"Origin": settings.base_url}, follow_redirects=False):
        pass

    assert scans.latest()["status"] == "failed"


@pytest.fixture
def member(signed_in, database, monkeypatch):
    monkeypatch.setattr(
        "lss_report.web.app.verify_member_code",
        lambda code, name, **kwargs: Verification(ok=True, society_name="Robin Rivers"),
    )
    signed_in.post("/staff", data={"name": "Robin Rivers", "member_code": "RRV001"})
    return StaffRepository(database).active()[0]


def test_editing_a_member_saves_their_details(signed_in, database, member):
    signed_in.post(
        f"/staff/{member.id}/edit",
        data={
            "name": "Robin Rivers",
            "member_code": "RRV001",
            "email": "robin@example.org",
            "phone": "403-555-0100",
            "away": "true",
        },
    )
    refreshed = StaffRepository(database).get(member.id)
    assert refreshed.email == "robin@example.org"
    assert refreshed.phone == "403-555-0100"
    assert refreshed.away is True


def test_an_unchanged_member_id_is_not_looked_up_again(signed_in, database, member, monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError("should not reach the Society")

    monkeypatch.setattr("lss_report.web.app.verify_member_code", explode)
    response = signed_in.post(
        f"/staff/{member.id}/edit",
        data={"name": "Robin Rivers", "member_code": "RRV001", "email": "robin@example.org"},
    )
    assert response.status_code == 303
    assert StaffRepository(database).get(member.id).email == "robin@example.org"


def test_a_red_cross_number_is_validated_before_it_is_saved(signed_in, database, member, monkeypatch):
    calls = []

    def fake_verify(number, name, **kwargs):
        calls.append((number, name))
        return Verification(ok=True)

    monkeypatch.setattr("lss_report.web.app.verify_red_cross_number", fake_verify)
    signed_in.post(
        f"/staff/{member.id}/edit",
        data={"name": "Robin Rivers", "member_code": "RRV001", "red_cross_number": "103575156"},
    )
    assert calls == [("103575156", "Robin Rivers")]
    assert StaffRepository(database).get(member.id).red_cross_number == "103575156"


def test_separate_red_cross_certificates_are_validated_for_their_boxes(
    signed_in, database, member, monkeypatch
):
    calls = []

    def fake_verify(number, name, **kwargs):
        calls.append((number, kwargs.get("expected_column")))
        return Verification(ok=True)

    monkeypatch.setattr("lss_report.web.app.verify_red_cross_number", fake_verify)
    signed_in.post(
        f"/staff/{member.id}/edit",
        data={
            "name": "Robin Rivers",
            "member_code": "RRV001",
            "red_cross_cpr_number": "204686267",
            "red_cross_fa_number": "103575156",
        },
    )

    refreshed = StaffRepository(database).get(member.id)
    assert calls == [("103575156", FIRST_AID), ("204686267", CPR_C)]
    assert refreshed.red_cross_fa_number == "103575156"
    assert refreshed.red_cross_cpr_number == "204686267"


def test_panel_save_without_phone_field_preserves_the_stored_phone(
    signed_in, database, member
):
    repo = StaffRepository(database)
    repo.update(member.id, actor="test", phone="403-555-0100")

    signed_in.post(
        f"/staff/{member.id}/edit",
        data={"name": "Robin Rivers", "member_code": "RRV001"},
    )

    assert repo.get(member.id).phone == "403-555-0100"


def test_a_red_cross_number_that_does_not_validate_is_refused(signed_in, database, member, monkeypatch):
    monkeypatch.setattr(
        "lss_report.web.app.verify_red_cross_number",
        lambda number, name, **kwargs: Verification(ok=False, error="No Red Cross certificate."),
    )
    response = signed_in.post(
        f"/staff/{member.id}/edit",
        data={"name": "Robin Rivers", "member_code": "RRV001", "red_cross_number": "999999999"},
    )
    assert "No Red Cross" in response.text
    assert StaffRepository(database).get(member.id).red_cross_number is None


def test_a_non_numeric_red_cross_number_is_rejected_without_a_lookup(signed_in, database, member, monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError("should not reach the Red Cross")

    monkeypatch.setattr("lss_report.web.app.verify_red_cross_number", explode)
    signed_in.post(
        f"/staff/{member.id}/edit",
        data={"name": "Robin Rivers", "member_code": "RRV001", "red_cross_number": "ABC-1"},
    )
    assert StaffRepository(database).get(member.id).red_cross_number is None


def test_manual_dates_are_saved_and_cleared_from_the_edit_panel(signed_in, database, member):
    repo = StaffRepository(database)
    signed_in.post(
        f"/staff/{member.id}/edit",
        data={"name": "Robin Rivers", "member_code": "RRV001", "manual_FA": "2025-03-01"},
    )
    assert repo.manual_certs(member.id) == {"FA": "2025-03-01"}

    # A column left blank clears the entry rather than leaving the old date behind.
    signed_in.post(
        f"/staff/{member.id}/edit",
        data={"name": "Robin Rivers", "member_code": "RRV001", "manual_FA": ""},
    )
    assert repo.manual_certs(member.id) == {}


def test_a_manual_date_that_is_not_a_date_is_refused(signed_in, database, member):
    response = signed_in.post(
        f"/staff/{member.id}/edit",
        data={"name": "Robin Rivers", "member_code": "RRV001", "manual_FA": "not-a-date"},
    )
    assert response.status_code == 422
    assert "must be a real date" in response.text
    assert StaffRepository(database).manual_certs(member.id) == {}


def test_adding_a_member_accepts_the_whole_panel(signed_in, database, monkeypatch):
    monkeypatch.setattr(
        "lss_report.web.app.verify_member_code",
        lambda code, name, **kwargs: Verification(ok=True, society_name="Amrit K Tiu"),
    )
    monkeypatch.setattr(
        "lss_report.web.app.verify_red_cross_number",
        lambda number, name, **kwargs: Verification(ok=True),
    )
    repo = StaffRepository(database)
    signed_in.post(
        "/staff",
        data={
            "name": "Amrit Tiu",
            "member_code": "RRV001",
            "red_cross_number": "103575156",
            "email": "amrit@example.org",
            "away": "true",
            "manual_O2": "2025-05-06",
        },
    )
    member = repo.active()[0]
    assert member.red_cross_number == "103575156"
    assert member.away is True
    assert repo.manual_certs(member.id) == {"O2": "2025-05-06"}


def test_a_bad_red_cross_number_stops_the_add_before_anything_is_written(signed_in, database, monkeypatch):
    monkeypatch.setattr(
        "lss_report.web.app.verify_member_code",
        lambda code, name, **kwargs: Verification(ok=True, society_name="Amrit Tiu"),
    )
    monkeypatch.setattr(
        "lss_report.web.app.verify_red_cross_number",
        lambda number, name, **kwargs: Verification(ok=False, error="No Red Cross certificate."),
    )
    response = signed_in.post(
        "/staff",
        data={"name": "Amrit Tiu", "member_code": "RRV001", "red_cross_number": "999999999"},
    )
    assert "No Red Cross" in response.text
    assert StaffRepository(database).active() == []


def test_a_bad_manual_date_stops_the_add_without_a_lookup(signed_in, database, monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError("should not reach the Society")

    monkeypatch.setattr("lss_report.web.app.verify_member_code", explode)
    signed_in.post(
        "/staff",
        data={"name": "Amrit Tiu", "member_code": "RRV001", "manual_FA": "not-a-date"},
    )
    assert StaffRepository(database).active() == []


def test_a_bad_manual_date_leaves_an_edit_entirely_unsaved(signed_in, database, member):
    repo = StaffRepository(database)
    signed_in.post(
        f"/staff/{member.id}/edit",
        data={
            "name": "Robin Rivers",
            "member_code": "RRV001",
            "email": "robin@example.org",
            "manual_FA": "not-a-date",
        },
    )
    # The email sits above the date fields in the panel; a bad date must not save it.
    assert repo.get(member.id).email is None


PDF_BYTES = b"%PDF-1.7\na scanned certificate"


def _upload(client, staff_id, name="nlspc.pdf", payload=PDF_BYTES, content_type="application/pdf"):
    return client.post(
        f"/staff/{staff_id}/files", files={"document": (name, payload, content_type)}
    )


def test_a_copy_can_be_uploaded_and_downloaded_again(signed_in, database, member, settings):
    assert _upload(signed_in, member.id).status_code == 303

    stored = StaffRepository(database).files(member.id)
    assert len(stored) == 1
    assert stored[0].filename == "nlspc.pdf"
    assert stored[0].content_type == "application/pdf"
    assert (settings.uploads_path / stored[0].stored_name).exists()

    download = signed_in.get(f"/staff/{member.id}/files/{stored[0].id}")
    assert download.status_code == 200
    assert download.content == PDF_BYTES
    # Served as a download and never sniffed, so an upload cannot run on this origin.
    assert download.headers["content-disposition"].startswith("attachment")
    assert download.headers["x-content-type-options"] == "nosniff"


def test_a_file_that_is_not_a_pdf_or_an_image_is_refused(signed_in, database, member, settings):
    response = _upload(
        signed_in, member.id, name="payload.pdf", payload=b"<script>alert(1)</script>"
    )
    assert response.status_code == 422
    assert "PDF" in response.text
    assert StaffRepository(database).files(member.id) == []
    assert list(settings.uploads_path.glob("*")) == []


def test_a_copy_cannot_be_read_under_another_members_url(signed_in, database, member, monkeypatch):
    monkeypatch.setattr(
        "lss_report.web.app.verify_member_code",
        lambda code, name, **kwargs: Verification(ok=True, society_name="Sam Shore"),
    )
    signed_in.post("/staff", data={"name": "Sam Shore", "member_code": "SSH002"})
    other = [m for m in StaffRepository(database).active() if m.id != member.id][0]

    _upload(signed_in, member.id)
    document = StaffRepository(database).files(member.id)[0]
    assert signed_in.get(f"/staff/{other.id}/files/{document.id}").status_code == 404


def test_deleting_a_copy_takes_the_file_with_it(signed_in, database, member, settings):
    _upload(signed_in, member.id)
    document = StaffRepository(database).files(member.id)[0]
    path = settings.uploads_path / document.stored_name

    assert signed_in.post(f"/staff/{member.id}/files/{document.id}/remove").status_code == 303
    assert StaffRepository(database).files(member.id) == []
    assert not path.exists()


def test_the_roster_lists_the_copies_a_member_has(signed_in, member):
    _upload(signed_in, member.id, name="bronze-cross.pdf")
    page = signed_in.get("/staff")
    assert "bronze-cross.pdf" in page.text
    assert "fa-file-circle-plus" in page.text


@pytest.mark.parametrize(
    ("uploads_enabled", "lockers_enabled"), [(False, False), (True, False), (False, True)]
)
def test_feature_flags_independently_control_staff_tools(
    signed_in, database, member, settings, monkeypatch, uploads_enabled, lockers_enabled
):
    from dataclasses import replace
    from datetime import datetime, timedelta

    from lss_report.awards import add_years
    from lss_report.web.scans import TIMEZONE

    roster = StaffRepository(database)
    today = datetime.now(TIMEZONE).date()
    certified = add_years(today + timedelta(days=30), -2)
    fit_test_date = certified.isoformat()
    roster.update(member.id, actor="test", supervisor=True, locker_number="007",
                  fit_test_date=fit_test_date)
    assert _upload(signed_in, member.id).status_code == 303
    [document] = roster.files(member.id)
    document_url = f"/staff/{member.id}/files/{document.id}"

    config = replace(settings, file_uploads_enabled=uploads_enabled, lockers_enabled=lockers_enabled)
    monkeypatch.setenv("DISABLE_SCHEDULER", "1")
    app = create_app(config, database)
    with TestClient(app, headers={"Origin": settings.base_url}, follow_redirects=False) as client:
        client.cookies.set(SESSION_COOKIE, Auth(database, config).create_session("manager@example.org"))
        page = client.get("/staff").text
        assert ("Certificate copies" in page) == uploads_enabled
        assert ("Locker information" in page) == lockers_enabled
        assert ('name="supervisor"' in page) == lockers_enabled
        assert ('href="/lockers"' in page) == lockers_enabled
        assert 'name="first_aid_instructor"' in page
        assert client.get(document_url).status_code == (200 if uploads_enabled else 404)
        if not uploads_enabled:
            assert _upload(client, member.id).status_code == 404
            assert client.post(f"{document_url}/remove").status_code == 404
            assert roster.files(member.id) == [document]
            assert (settings.uploads_path / document.stored_name).exists()

        for url in ("/lockers", "/lockers.xlsx", "/lockers.pdf"):
            assert client.get(url).status_code == (200 if lockers_enabled else 404)
        if not lockers_enabled:
            response = client.post(f"/staff/{member.id}/edit", data={
                "name": "Updated Name", "locker_number": "999", "fit_test_date": "invalid",
            })
            assert response.headers["location"] == "/staff"
            saved = roster.get(member.id)
            assert (saved.name, saved.supervisor, saved.locker_number, saved.fit_test_date) == (
                "Updated Name", True, "007", fit_test_date,
            )

        roster.set_manual_cert(member.id, "FA", certified, actor="test")
        preview = client.get("/reminders").text
        assert "FA &nbsp;" in preview
        assert ("Fit test &nbsp;" in preview) == lockers_enabled
        reminders = []
        monkeypatch.setattr(app.state.reminders, "send_due", lambda due: reminders.extend(due) or [])
        due_on = add_years(certified, 2) - timedelta(days=30)
        app.state.scheduler._send_reminders(due_on)
        assert {item["column_code"] for item in reminders} == (
            {"FA", "Fit test"} if lockers_enabled else {"FA"}
        )


def test_lockers_show_only_active_supervisors(signed_in, database):
    repo = StaffRepository(database)
    repo.add(name="Supervisor Person", member_code="SUP001", supervisor=True,
             locker_number="007", fit_test_date="2024-10-06",
             cartridge_date="2022-10-06", boot_size="10")
    repo.add(name="Regular Person", member_code="REG001")
    removed = repo.add(name="Removed Person", member_code="REM001", supervisor=True)
    repo.remove(removed.id, actor="manager")
    response = signed_in.get("/lockers")
    assert response.status_code == 200
    for text in ("Supervisor Person", "007", "2026-10-06", "2027-10-06"):
        assert text in response.text
    from bs4 import BeautifulSoup
    assert [cell.get_text(strip=True) for cell in BeautifulSoup(response.text, "html.parser").select("thead th")] == [
        "Name", "Locker Number", "Fit Test Expiry", "Cartridge Expiry", "Boot Size",
    ]
    assert "Regular Person" not in response.text
    assert "Removed Person" not in response.text


def test_locker_fields_saved_cleared_and_invalid_dates_rejected(signed_in, database):
    repo = StaffRepository(database)
    member = repo.add(name="Robin Rivers", member_code="RRV001")
    url = f"/staff/{member.id}/edit"
    fields = {"supervisor": "true", "locker_number": "007", "fit_test_date": "2024-02-29",
              "cartridge_date": "2022-10-06", "boot_size": "9.5"}
    assert signed_in.post(url, data=fields).headers["location"] == "/staff"
    saved = repo.get(member.id)
    assert saved.supervisor and saved.locker_number == "007"
    assert saved.fit_test_expiry.isoformat() == "2026-02-28"
    assert saved.cartridge_expiry.isoformat() == "2027-10-06"
    response = signed_in.post(url, data={**fields, "name": "Changed", "fit_test_date": "bad"})
    assert response.status_code == 422
    assert repo.get(member.id).name == "Robin Rivers"
    assert signed_in.post(url, data={}).headers["location"] == "/staff"
    saved = repo.get(member.id)
    assert not saved.supervisor
    assert saved.locker_number is saved.fit_test_date is saved.cartridge_date is saved.boot_size is None


def test_add_staff_saves_locker_fields(signed_in, database, monkeypatch):
    monkeypatch.setattr("lss_report.web.app.verify_member_code",
                        lambda *args: Verification(ok=True, society_name="Robin Rivers"))
    response = signed_in.post("/staff", data={"name": "Robin Rivers", "member_code": "RRV001",
        "supervisor": "true", "locker_number": "15", "fit_test_date": "2026-10-06",
        "cartridge_date": "2026-10-06", "boot_size": "11"})
    assert response.headers["location"] == "/staff"
    member = StaffRepository(database).active()[0]
    assert member.supervisor and member.boot_size == "11"
    assert member.fit_test_expiry.isoformat() == "2028-10-06"
    page = signed_in.get("/staff").text
    assert "Lifeguarding certification dates" in page
    assert "Locker information" in page
    assert "Certification dates entered by hand" not in page


def test_locker_reminder_schedule_visible_without_scan(signed_in, database, monkeypatch):
    class FixedDatetime:
        @staticmethod
        def now(tz):
            from datetime import datetime
            return datetime(2026, 9, 6, tzinfo=tz)
    monkeypatch.setattr("lss_report.web.app.datetime", FixedDatetime)
    StaffRepository(database).add(name="Robin Rivers", member_code="RRV001", supervisor=True,
        email="robin@example.org", fit_test_date="2024-10-06", cartridge_date="2021-10-06")
    page = signed_in.get("/reminders").text
    assert "Fit test" in page and "Cartridge" in page
    assert "2026-10-06" in page and "robin@example.org" in page


def test_lockers_use_overview_colours_and_warning_boundaries(signed_in, database, monkeypatch):
    from bs4 import BeautifulSoup
    from lss_report import theme
    from datetime import datetime

    class FixedDatetime:
        @staticmethod
        def now(tz):
            return datetime(2026, 10, 6, tzinfo=tz)

    monkeypatch.setattr("lss_report.web.app.datetime", FixedDatetime)
    repo = StaffRepository(database)
    repo.add(name="Expired and Soon", member_code="EXP001", supervisor=True,
             fit_test_date="2024-10-05", cartridge_date="2021-11-05")
    repo.add(name="Today and Current", member_code="CUR001", supervisor=True,
             fit_test_date="2024-10-06", cartridge_date="2021-11-06")
    repo.add(name="Missing Away", member_code="MIS001", supervisor=True, away=True)
    response = signed_in.get("/lockers")
    soup = BeautifulSoup(response.text, "html.parser")
    rows = {tr.td.get_text(strip=True): tr.find_all("td")
            for tr in soup.select("tbody tr") if tr.td}
    assert f"background:#{theme.EXPIRED}" in rows["Expired and Soon"][2]["style"]
    assert f"background:#{theme.EXPIRING}" in rows["Expired and Soon"][3]["style"]
    assert f"background:#{theme.EXPIRING}" in rows["Today and Current"][2]["style"]
    assert "style" not in rows["Today and Current"][3].attrs
    for cell in rows["Missing Away"][2:4]:
        assert f"background:#{theme.MISSING}" in cell["style"]
        assert "color:#FFFFFF" in cell["style"]
    assert soup.select_one("tbody th").get_text(strip=True) == "Away"
    assert "Expires within 30 days" in response.text


@pytest.mark.parametrize("suffix", ["xlsx", "pdf"])
def test_locker_exports_use_current_supervisors_without_a_scan(signed_in, database, suffix):
    from io import BytesIO
    from openpyxl import load_workbook
    repo = StaffRepository(database)
    member = repo.add(name="Supervisor Person", member_code="SUP001", supervisor=True,
             locker_number="007", fit_test_date="2024-10-06",
             cartridge_date="2022-10-06", boot_size="9.5")
    repo.add(name="Regular Person", member_code="REG001")
    removed = repo.add(name="Removed Person", member_code="REM001", supervisor=True)
    repo.remove(removed.id, actor="test")
    response = signed_in.get(f"/lockers.{suffix}")
    assert response.status_code == 200
    assert f'attachment; filename="lockers-' in response.headers["content-disposition"]
    assert response.headers["content-disposition"].endswith(f'.{suffix}"')
    if suffix == "xlsx":
        assert response.headers["content-type"].startswith("application/vnd.openxmlformats")
        sheet = load_workbook(BytesIO(response.content))["Lockers"]
        assert sheet["A7"].value == "Supervisor Person"
        assert sheet["B7"].value == "007"
        assert sheet["E7"].value == "9.5"
        assert sheet.max_row == 7
        repo.update(member.id, actor="test", supervisor=False)
        empty = signed_in.get("/lockers.xlsx")
        assert load_workbook(BytesIO(empty.content))["Lockers"].max_row == 6
    else:
        assert response.headers["content-type"] == "application/pdf"
        assert response.content.startswith(b"%PDF-")
    page = signed_in.get("/lockers").text
    assert 'href="/lockers.xlsx"' in page and 'href="/lockers.pdf"' in page


@pytest.mark.parametrize("field", ["fit_test_date", "cartridge_date"])
@pytest.mark.parametrize("value", ["2026-02-30", "9999-10-06"])
def test_bad_locker_date_rejects_add_before_verification(signed_in, database, monkeypatch, field, value):
    calls = []
    monkeypatch.setattr("lss_report.web.app.verify_member_code", lambda *args: calls.append(args))
    response = signed_in.post("/staff", data={
        "name": "Robin Rivers", "member_code": "RRV001", "supervisor": "true", field: value,
    })
    assert response.status_code == 422
    assert StaffRepository(database).active() == []
    assert calls == []


def test_staff_table_headers_and_checkmarks_match_current_interface(signed_in, database):
    from bs4 import BeautifulSoup
    repo = StaffRepository(database)
    repo.add(name="Supervisor Person", member_code="SUP001", society_name="Supervisor Person",
             phone="403-555-0100", supervisor=True, away=True)
    repo.add(name="Regular Person", member_code="REG001")
    soup = BeautifulSoup(signed_in.get("/staff").text, "html.parser")
    headings = [th.get_text(strip=True) for th in soup.select("thead th")]
    assert "Society Name" in headings
    assert "Phone" not in headings
    table = soup.select_one("table")
    assert "403-555-0100" not in table.get_text()
    rows = {tr.td.get_text(strip=True): tr.find_all("td") for tr in table.select("tbody tr")}
    for column in ("Society Name", "Away", "Supervisor"):
        assert rows["Supervisor Person"][headings.index(column)].get_text(strip=True) == "✓"
    for column in ("Away", "Supervisor"):
        assert rows["Regular Person"][headings.index(column)].get_text(strip=True) == ""


def test_unchecking_supervisor_preserves_details_and_stops_locker_reminders(signed_in, database):
    from datetime import date
    from lss_report.web.repository import ScanRepository
    repo = StaffRepository(database)
    member = repo.add(name="Robin Rivers", member_code="RRV001", supervisor=True,
                      locker_number="007", fit_test_date="2024-10-06",
                      cartridge_date="2021-10-06", boot_size="9.5")
    scans = ScanRepository(database)
    assert len(scans.due(None, (30, 14, 7), date(2026, 9, 6))) == 2
    response = signed_in.post(f"/staff/{member.id}/edit", data={
        "locker_number": "007", "fit_test_date": "2024-10-06",
        "cartridge_date": "2021-10-06", "boot_size": "9.5",
    })
    assert response.headers["location"] == "/staff"
    saved = repo.get(member.id)
    assert not saved.supervisor
    assert (saved.locker_number, saved.fit_test_date, saved.cartridge_date, saved.boot_size) == (
        "007", "2024-10-06", "2021-10-06", "9.5",
    )
    assert "Robin Rivers" not in signed_in.get("/lockers").text
    assert scans.due(None, (30, 14, 7), date(2026, 9, 6)) == []


def test_removed_staff_certificate_url_is_inaccessible(signed_in, database, member):
    _upload(signed_in, member.id)
    repo = StaffRepository(database)
    document, = repo.files(member.id)
    repo.remove(member.id, actor="manager@example.org")
    assert signed_in.get(f"/staff/{member.id}/files/{document.id}").status_code == 404
    _upload(signed_in, member.id)
    assert len(repo.files(member.id)) == 1


def test_stale_removal_form_preserves_updated_staff(signed_in, member, database):
    repo = StaffRepository(database)
    original = repo.get(member.id)
    repo.update(member.id, name="Updated", actor="manager")
    response = signed_in.post(f"/staff/{member.id}/remove", data={"revision": original.revision})
    assert response.status_code == 409
    assert repo.is_active(member.id)
