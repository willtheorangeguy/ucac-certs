"""Security properties that must hold before this is exposed to the internet."""

import pytest
from fastapi.testclient import TestClient

from lss_report.web.app import create_app
from lss_report.web.auth import PENDING_COOKIE, SESSION_COOKIE, Auth
from lss_report.web.repository import StaffRepository
from lss_report.web.scans import Verification

WRITE_ENDPOINTS = [
    ("/scan", {}),
    ("/staff", {"name": "Intruder", "member_code": "AAA111"}),
    ("/staff/1/remove", {}),
    ("/staff/1/adopt-name", {}),
    ("/staff/1/edit", {"name": "Intruder", "member_code": "AAA111"}),
    ("/staff/1/files", {}),
    ("/staff/1/files/1/remove", {}),
]


@pytest.fixture
def client(settings, database):
    with TestClient(create_app(settings, database), headers={"Origin": settings.base_url}, follow_redirects=False) as test_client:
        yield test_client


@pytest.fixture
def signed_in(client, database, settings):
    client.cookies.set(
        SESSION_COOKIE, Auth(database, settings).create_session("manager@example.org")
    )
    return client


@pytest.mark.parametrize("path, payload", WRITE_ENDPOINTS)
def test_write_endpoints_reject_anonymous_callers(client, database, path, payload):
    response = client.post(path, data=payload)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    assert StaffRepository(database).active() == []


def sign_in(client, database, settings, email="manager@example.org"):
    """Walk the two-step code form the way a manager does, returning the /verify response."""
    auth = Auth(database, settings)
    code = auth.issue_login_code(email, client="testclient")
    client.cookies.set(PENDING_COOKIE, auth.create_pending(email))
    return client.post("/verify", data={"code": code})


def test_session_cookie_is_httponly_and_samesite(client, database, settings):
    cookie = sign_in(client, database, settings).headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


def test_session_cookie_is_not_marked_secure_over_plain_http(client, database, settings):
    # base_url is http in tests; a Secure cookie would never be sent back and would
    # silently break local development. On https deployments it must be set.
    response = sign_in(client, database, settings)
    assert "secure" not in response.headers["set-cookie"].lower()


def test_validation_error_is_private_and_escaped(signed_in, monkeypatch):
    monkeypatch.setattr("lss_report.web.app.verify_member_code",
                        lambda *args, **kw: Verification(ok=False, error="<script>example</script>"))
    response = signed_in.post("/staff", data={"name": "Test", "member_code": "ABC123"})
    assert response.status_code == 422
    assert "location" not in response.headers
    assert "&lt;script&gt;example&lt;/script&gt;" in response.text


def test_staff_name_is_escaped_on_the_roster_page(signed_in, database, monkeypatch):
    monkeypatch.setattr(
        "lss_report.web.app.verify_member_code",
        lambda code, name, **kwargs: Verification(ok=True, society_name="<img src=x onerror=alert(1)>"),
    )
    signed_in.post("/staff", data={"name": "<b>Bold</b>", "member_code": "AAA111"})
    response = signed_in.get("/staff")
    assert "<b>Bold</b>" not in response.text
    assert "<img src=x onerror=alert(1)>" not in response.text


def test_unapproved_address_receives_same_pending_flow(client):
    response = client.post("/login", data={"email": "nobody@example.org"})
    assert response.headers["location"] == "/login?sent=1"
    assert PENDING_COOKIE in response.cookies


def test_an_approved_address_is_told_the_code_was_sent(client):
    response = client.post("/login", data={"email": "manager@example.org"})
    assert response.headers["location"] == "/login?sent=1"
    sent = client.get("/login", params={"sent": "1"}).text
    assert "check your inbox" in sent
    assert 'action="/verify"' in sent


def test_a_rejected_address_still_never_receives_a_code(client, database):
    client.post("/login", data={"email": "nobody@example.org"})
    assert database.query("SELECT id FROM login_token") == []


def test_probing_for_managers_is_rate_limited(client, database):
    for index in range(12):
        client.post("/login", data={"email": f"probe{index}@example.org"})
    assert len(database.query("SELECT id FROM login_attempt")) <= 10
    assert database.query("SELECT id FROM login_token") == []


def test_verify_endpoint_ignores_a_wrong_code(client, database, settings):
    auth = Auth(database, settings)
    auth.issue_login_code("manager@example.org", client="testclient")
    client.cookies.set(PENDING_COOKIE, auth.create_pending("manager@example.org"))
    response = client.post("/verify", data={"code": "000000"})
    assert response.status_code == 303
    assert response.headers["location"] == "/login?sent=1&bad=1"
    assert SESSION_COOKIE not in response.headers.get("set-cookie", "")


def test_verify_endpoint_refuses_a_code_with_no_pending_address(client, database, settings):
    # Without the signed cookie there is no address to check the code against, so a
    # caller cannot point a guessed code at an address of their choosing.
    code = Auth(database, settings).issue_login_code("manager@example.org", client="testclient")
    response = client.post("/verify", data={"code": code})
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    assert SESSION_COOKIE not in response.headers.get("set-cookie", "")


def test_verify_endpoint_refuses_a_forged_pending_cookie(client, database, settings):
    auth = Auth(database, settings)
    code = auth.issue_login_code("manager@example.org", client="testclient")
    pending = auth.create_pending("manager@example.org")
    payload, signature = pending.rsplit(".", 1)
    # Change a significant signature character; a fixed suffix can match by chance.
    replacement = "A" if signature[0] != "A" else "B"
    client.cookies.set(PENDING_COOKIE, f"{payload}.{replacement}{signature[1:]}")
    response = client.post("/verify", data={"code": code})
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    assert SESSION_COOKIE not in response.headers.get("set-cookie", "")


def test_the_sign_in_mail_carries_no_link_for_a_scanner_to_follow(client, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "lss_report.web.notify.EmailChannel.send", lambda self, message: sent.append(message)
    )
    client.post("/login", data={"email": "manager@example.org"})
    assert sent and "http" not in sent[0].body


def test_scan_status_needs_a_session(client):
    assert client.get("/scan/status").status_code == 303


def test_a_name_with_an_apostrophe_cannot_break_out_of_the_confirm_dialog(signed_in, monkeypatch):
    monkeypatch.setattr(
        "lss_report.web.app.verify_member_code",
        lambda code, name, **kwargs: Verification(ok=True, society_name="Robin O'Brien"),
    )
    signed_in.post("/staff", data={"name": "Robin O'Brien", "member_code": "AAA111"})
    text = signed_in.get("/staff").text
    # The apostrophe is escaped inside the JavaScript literal, and the literal's own
    # double quotes sit inside a single-quoted HTML attribute.
    assert 'confirm("Remove " + "Robin O\\u0027Brien"' in text


def test_logout_revokes_copied_session(client, settings, database):
    auth = Auth(database, settings)
    cookie = auth.create_session(settings.managers[0])
    client.cookies.set(SESSION_COOKIE, cookie)
    client.post("/logout")
    assert auth.read_session(cookie) is None


def test_chunked_login_body_limit(client):
    response = client.post("/login", content=iter([b"email=", b"a" * 4096]),
                           headers={"content-type": "application/x-www-form-urlencoded"})
    assert response.status_code == 413


def test_private_pages_forbid_cache(signed_in):
    assert signed_in.get("/staff").headers["cache-control"] == "no-store"


@pytest.mark.parametrize("origin", ["https://foreign.example", "http://sibling.testserver", "null"])
def test_cross_origin_write_is_denied_even_with_session(signed_in, origin):
    response = signed_in.post("/logout", headers={"Origin": origin})
    assert response.status_code == 403
    page = signed_in.get("/staff")
    assert page.status_code == 200
    assert page.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert page.headers["x-frame-options"] == "DENY"


def test_missing_origin_requires_matching_referer(signed_in):
    del signed_in.headers["origin"]
    assert signed_in.post("/logout").status_code == 403
    assert signed_in.post("/logout", headers={"Referer": "http://testserver/staff"}).status_code == 303
