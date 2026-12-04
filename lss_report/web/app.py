from __future__ import annotations

import logging
import hmac
import json
import os
import re
import tempfile
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
# Starlette's class, not FastAPI's subclass of it: a hand-parsed form yields the
# former, which is not an instance of the latter.
from starlette.datastructures import UploadFile

from ..awards import COLUMNS, CPR_C, DASHBOARD_COLUMNS, FIRST_AID, add_years
from ..excel import build_first_aiders_workbook, build_lockers_workbook, build_workbook
from ..grid import EXPIRY_WARNING_DAYS, Grid, status_for
from ..lockers import LockerExpiry, LockerReport, LockerRow
from ..models import CellStatus
from ..pdf import build_first_aiders_pdf, build_lockers_pdf, build_pdf
from .. import theme
from .auth import PENDING_COOKIE, SESSION_COOKIE, Auth
from .db import Database
from .files import (
    ACCEPT_ATTRIBUTE,
    MAX_BYTES,
    FileStore,
    RejectedUpload,
    clean_filename,
)
from .limits import RequestLimits
from .notify import EmailChannel, Message, Reminders
from .repository import (
    CRC_VALIDITY_YEARS,
    ArchivedStaffError,
    DuplicateMemberCode,
    ScanRepository,
    StaffRepository,
    grid_rows_to_member_rows,
    rows_from_scan,
)
from .scans import TIMEZONE, ScanRunner, verify_member_code, verify_red_cross_number
from .scheduler import Scheduler
from .settings import LOGIN_CODE_MINUTES, Settings, load_settings
from .worker import ERRORS, MAX_HTML_BYTES, WorkerQueue

logger = logging.getLogger(__name__)
TEMPLATES = Path(__file__).parent / "templates"


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    settings = settings or load_settings()
    database = database or Database(settings.database_path)
    staff_repo = StaffRepository(database)
    scan_repo = ScanRepository(
        database, include_lockers=settings.lockers_enabled, include_crc=settings.crc_enabled
    )
    auth = Auth(database, settings)
    worker_queue = WorkerQueue(database) if settings.society_transport == "worker" else None
    runner = ScanRunner(staff_repo, scan_repo, remote_queue=worker_queue)
    store = FileStore(settings.uploads_path)
    email_channel = EmailChannel(settings)
    reminders = Reminders(database, settings, [email_channel])
    templates = Jinja2Templates(directory=str(TEMPLATES))
    scheduler = Scheduler(settings, runner, scan_repo, reminders, auth=auth)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        store.finish_deletions(database)
        auth.purge_expired()
        if worker_queue is not None:
            worker_queue.reset()
        abandoned = scan_repo.abandon_running()
        if abandoned:
            logger.warning("Marked %d scan(s) failed that a restart interrupted", abandoned)
        if os.environ.get("DISABLE_SCHEDULER", "").strip().casefold() not in {"1", "true", "yes"}:
            scheduler.start()
        yield
        scheduler.stop()

    app = FastAPI(
        title="Aquatic Centre Certifications", docs_url=None, redoc_url=None, lifespan=lifespan
    )
    app.add_middleware(RequestLimits, origin=settings.base_url)
    app.state.scheduler = scheduler
    app.state.settings = settings
    app.state.database = database
    app.state.staff_repo = staff_repo
    app.state.scan_repo = scan_repo
    app.state.runner = runner
    app.state.file_store = store
    app.state.worker_queue = worker_queue
    app.state.reminders = reminders
    app.state.auth = auth

    for warning in settings.warnings:
        logger.warning(warning)

    def current_user(request: Request) -> str:
        email = auth.read_session(request.cookies.get(SESSION_COOKIE))
        if email is None:
            raise HTTPException(status_code=303, headers={"Location": "/login"})
        return email

    def require_file_uploads() -> None:
        if not settings.file_uploads_enabled:
            raise HTTPException(status_code=404)

    def require_lockers() -> None:
        if not settings.lockers_enabled:
            raise HTTPException(status_code=404)

    def worker_auth(request: Request):
        if worker_queue is None or not settings.worker_token:
            raise HTTPException(status_code=404)
        scheme, _, supplied = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(
                supplied.encode(), settings.worker_token.encode()):
            raise HTTPException(status_code=401, detail="Invalid scanner credential.")

    @app.post("/worker/claim", dependencies=[Depends(worker_auth)])
    def worker_claim():
        job = worker_queue.claim()
        if job is None:
            return Response(status_code=204, headers={"Cache-Control": "no-store"})
        from fastapi.responses import JSONResponse
        return JSONResponse(job, headers={"Cache-Control": "no-store"})

    @app.post("/worker/jobs/{job_id}", dependencies=[Depends(worker_auth)])
    async def worker_result(job_id: int, request: Request):
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > MAX_HTML_BYTES + 2048:
                raise HTTPException(status_code=413, detail="Scanner response is too large.")
        try:
            payload = json.loads(data)
            if not isinstance(payload, dict) or set(payload) != {"lease", "html", "error"}:
                raise ValueError
            lease, html, error = (payload[key] for key in ("lease", "html", "error"))
            if not isinstance(lease, str) or not 32 <= len(lease) <= 128:
                raise ValueError
            if html is not None and (not isinstance(html, str) or len(html.encode()) > MAX_HTML_BYTES):
                raise ValueError
            if error is not None and (not isinstance(error, str) or error not in ERRORS):
                raise ValueError
            if error is not None and html is not None:
                raise ValueError
        except (ValueError, TypeError, KeyError):
            raise HTTPException(status_code=400, detail="Invalid scanner response.") from None
        if not worker_queue.complete(job_id, lease, html, error):
            raise HTTPException(status_code=409, detail="Scanner request expired or already completed.")
        return Response(status_code=204)

    async def verify_society(code, name):
        kwargs = {"remote_queue": worker_queue} if worker_queue is not None else {}
        return await run_in_threadpool(verify_member_code, code, name, **kwargs)

    def render(request: Request, template: str, **context) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            template,
            {
                "columns": COLUMNS,
                "theme": theme,
                "accept": ACCEPT_ATTRIBUTE,
                "max_upload_mb": MAX_BYTES // (1024 * 1024),
                "file_uploads_enabled": settings.file_uploads_enabled,
                "lockers_enabled": settings.lockers_enabled,
                "crc_enabled": settings.crc_enabled,
                "crc_validity_years": CRC_VALIDITY_YEARS,
                **context,
            },
        )

    # --- authentication ------------------------------------------------
    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request, sent: bool = False, bad: bool = False):
        return render(request, "login.html", sent=sent, bad=bad)

    def deliver_code(email: str, code: str) -> None:
        try:
            email_channel.send(Message(
                to=email, subject="Your certification dashboard sign-in code",
                body=f"Your sign-in code is {code}\n\nIt works once and expires {LOGIN_CODE_MINUTES} minutes after the first request.",
            ))
        except Exception:
            logger.error("Login code delivery failed")

    @app.post("/login")
    def login_submit(request: Request, background: BackgroundTasks, email: str = Form(..., max_length=254)):
        client = request.client.host if request.client else "unknown"
        email = email.strip().casefold()
        code = auth.issue_login_code(email, client=client)
        if code:
            background.add_task(deliver_code, email, code)
        response = RedirectResponse("/login?sent=1", status_code=303)
        # The code form has to know which address the code went to. Carrying it in a
        # signed cookie keeps it out of the URL and means the reader does not retype it.
        response.set_cookie(
            PENDING_COOKIE,
            auth.create_pending(email),
            httponly=True,
            secure=settings.base_url.lower().startswith("https://"),
            samesite="lax",
            max_age=LOGIN_CODE_MINUTES * 60,
        )
        return response

    @app.post("/verify")
    def verify_code(request: Request, code: str = Form(...)):
        client = request.client.host if request.client else "unknown"
        email = auth.read_pending(request.cookies.get(PENDING_COOKIE))
        if email is None:
            # The pending cookie expired or was never set: start again from the address.
            return RedirectResponse("/login", status_code=303)
        signed_in = auth.redeem(email, code, client=client)
        if signed_in is None:
            return RedirectResponse("/login?sent=1&bad=1", status_code=303)
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            SESSION_COOKIE,
            auth.create_session(signed_in),
            httponly=True,
            secure=settings.base_url.lower().startswith("https://"),
            samesite="lax",
            max_age=30 * 86400,
        )
        response.delete_cookie(PENDING_COOKIE)
        return response

    @app.post("/logout")
    def logout(request: Request):
        auth.logout(request.cookies.get(SESSION_COOKIE))
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(SESSION_COOKIE)
        response.delete_cookie(PENDING_COOKIE)
        return response

    # --- dashboard -----------------------------------------------------
    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, user: str = Depends(current_user)):
        scan_id = scan_repo.latest_complete_id()
        today = datetime.now(TIMEZONE).date()
        if scan_id is None:
            rows = []
            if settings.crc_enabled:
                rows = [
                    {"staff": member, "cells": {}, "error": None}
                    for member in staff_repo.active()
                    if member.crc_date
                ]
        else:
            rows = rows_from_scan(database, scan_id, today)
        if settings.crc_enabled:
            for row in rows:
                expiry = row["staff"].crc_expiry
                row["crc"] = (
                    {"expiry_date": expiry.isoformat(), "status": status_for(expiry, today)}
                    if expiry else None
                )
        last_success = database.query_one("SELECT finished_at FROM scan WHERE id=?", (scan_id,))
        scan_age = None
        if last_success:
            finished = datetime.fromisoformat(last_success["finished_at"])
            scan_age = max(0, (today - finished.astimezone(TIMEZONE).date()).days)
        return render(
            request,
            "dashboard.html",
            user=user,
            columns=DASHBOARD_COLUMNS,
            rows=rows,
            latest=scan_repo.latest(),
            running=runner.running,
            statuses=CellStatus,
            has_scan=scan_id is not None,
            last_success=last_success,
            scan_age=scan_age,
            worker_mode=worker_queue is not None,
            worker_online=worker_queue.online() if worker_queue is not None else None,
        )

    @app.post("/scan")
    def start_scan(user: str = Depends(current_user)):
        runner.start(triggered_by=user)
        return RedirectResponse("/", status_code=303)

    @app.get("/scan/status")
    def scan_status(user: str = Depends(current_user)):
        return {"running": runner.running, "latest": scan_repo.latest(),
                "worker_online": worker_queue.online() if worker_queue is not None else None}

    # --- roster --------------------------------------------------------
    @app.get("/staff", response_class=HTMLResponse)
    def staff_list(request: Request, user: str = Depends(current_user)):
        return roster_page(request, user)

    def roster_page(request: Request, user: str, error: str = ""):
        roster = staff_repo.active()
        return render(
            request,
            "staff.html",
            user=user,
            staff=roster,
            # The edit panel is server-rendered per row, so its manual dates come
            # down with the page rather than through a second request.
            manual={member.id: staff_repo.manual_certs(member.id) for member in roster},
            documents=(
                {member.id: staff_repo.files(member.id) for member in roster}
                if settings.file_uploads_enabled else {}
            ),
            error=error,
        )

    @app.get("/lockers", response_class=HTMLResponse, dependencies=[Depends(require_lockers)])
    def lockers_page(request: Request, user: str = Depends(current_user)):
        return render(
            request, "lockers.html", user=user,
            report=_lockers(), warning_days=EXPIRY_WARNING_DAYS,
        )

    def _lockers() -> LockerReport:
        generated = datetime.now(TIMEZONE)
        return LockerReport(
            generated_at=generated,
            rows=tuple(
                LockerRow(
                    name=member.display_name,
                    locker_number=member.locker_number,
                    fit_test=LockerExpiry.for_date(member.fit_test_expiry, generated.date()),
                    cartridge=LockerExpiry.for_date(member.cartridge_expiry, generated.date()),
                    boot_size=member.boot_size,
                    away=member.away,
                )
                for member in staff_repo.active()
                if member.supervisor and not member.first_aid_instructor
            ),
        )

    @app.post("/staff")
    async def staff_add(request: Request, user: str = Depends(current_user)):
        form = await request.form()
        name = " ".join(str(form.get("name", "")).split())
        email = str(form.get("email", "")).strip()
        if not name:
            return _staff_error(request, user, "A name is required.")
        try:
            crc_date = _crc_date(form) if settings.crc_enabled else None
        except ValueError as exc:
            return _staff_error(request, user, str(exc))
        if form.get("first_aid_instructor"):
            if not _valid_instructor_email(email):
                return _staff_error(request, user, "A valid email address is required for First Aid Instructors.")
            staff_repo.add(
                name=name, email=email, member_code="", first_aid_instructor=True,
                crc_date=crc_date, actor=user,
            )
            return RedirectResponse("/staff", status_code=303)

        code = str(form.get("member_code", "")).strip().upper()
        code_2 = str(form.get("member_code_2", "")).strip().upper() or None
        red_cross_fa = str(
            form.get("red_cross_fa_number", form.get("red_cross_number", ""))
        ).strip() or None
        red_cross_cpr = str(form.get("red_cross_cpr_number", "")).strip() or None

        if not code.isalnum():
            return _staff_error(request, user, "Member ID must be letters and digits only.")
        if code_2 and not code_2.isalnum():
            return _staff_error(request, user, "The second Member ID must be letters and digits only.")
        if code_2 == code:
            return _staff_error(request, user, "The two Member IDs must be different.")
        if red_cross_fa and not red_cross_fa.isdigit():
            return _staff_error(request, user, "The Red Cross Standard First Aid number must be digits only.")
        if red_cross_cpr and not red_cross_cpr.isdigit():
            return _staff_error(request, user, "The Red Cross CPR-C number must be digits only.")
        try:
            manual = _manual_dates(form)
            lockers = _locker_fields(form)
        except ValueError as exc:
            return _staff_error(request, user, str(exc))

        # Verify against the Society now, so a typo is caught at entry rather than
        # surfacing as an empty row after the next scan.
        result = await verify_society(code, name)
        if not result.ok:
            return _staff_error(request, user, f"{code}: {result.error}")
        if code_2:
            second_result = await verify_society(code_2, name)
            if not second_result.ok:
                return _staff_error(request, user, f"{code_2}: {second_result.error}")
        if red_cross_fa:
            certificate = await run_in_threadpool(
                verify_red_cross_number, red_cross_fa, result.society_name or name, expected_column=FIRST_AID
            )
            if not certificate.ok:
                return _staff_error(request, user, f"Red Cross First Aid {red_cross_fa}: {certificate.error}")
        if red_cross_cpr:
            certificate = await run_in_threadpool(
                verify_red_cross_number, red_cross_cpr, result.society_name or name, expected_column=CPR_C
            )
            if not certificate.ok:
                return _staff_error(request, user, f"Red Cross CPR-C {red_cross_cpr}: {certificate.error}")
        try:
            member = staff_repo.add(
                name=name,
                member_code=code,
                member_code_2=code_2,
                society_name=result.society_name,
                email=email or None,
                phone=str(form.get("phone", "")).strip() or None,
                red_cross_number=red_cross_fa,
                red_cross_cpr_number=red_cross_cpr,
                away=bool(form.get("away")),
                crc_date=crc_date,
                **lockers,
                actor=user,
            )
        except DuplicateMemberCode as exc:
            return _staff_error(request, user, str(exc))
        for column_code, certified in manual.items():
            staff_repo.set_manual_cert(member.id, column_code, certified, actor=user)
        return RedirectResponse("/staff", status_code=303)

    @app.post("/staff/{staff_id}/edit")
    async def staff_edit(staff_id: int, request: Request, user: str = Depends(current_user)):
        member = staff_repo.get(staff_id)
        if member is None or not staff_repo.is_active(staff_id):
            return _staff_error(request, user, "That staff member is no longer on the roster.")
        form = await request.form()
        name = " ".join(str(form.get("name", "")).split())
        email = str(form.get("email", "")).strip()
        try:
            crc_change = (
                {"crc_date": _crc_date(form)} if settings.crc_enabled and "crc_date" in form else {}
            )
        except ValueError as exc:
            return _staff_error(request, user, str(exc))
        if form.get("first_aid_instructor"):
            if not name:
                return _staff_error(request, user, "A name is required.")
            if not _valid_instructor_email(email):
                return _staff_error(request, user, "A valid email address is required for First Aid Instructors.")
            staff_repo.update(
                staff_id, actor=user, name=name, email=email, first_aid_instructor=True,
                **crc_change,
            )
            return RedirectResponse("/staff", status_code=303)

        name = name or member.name
        code = str(form.get("member_code", "")).strip().upper() or member.member_code
        code_2 = str(form.get("member_code_2", "")).strip().upper() or None
        red_cross_fa = str(
            form.get("red_cross_fa_number", form.get("red_cross_number", ""))
        ).strip() or None
        red_cross_cpr = str(form.get("red_cross_cpr_number", "")).strip() or None

        if not code.isalnum():
            return _staff_error(request, user, "Member ID must be letters and digits only.")
        if code_2 and not code_2.isalnum():
            return _staff_error(request, user, "The second Member ID must be letters and digits only.")
        if code_2 == code:
            return _staff_error(request, user, "The two Member IDs must be different.")
        if red_cross_fa and not red_cross_fa.isdigit():
            return _staff_error(request, user, "The Red Cross Standard First Aid number must be digits only.")
        if red_cross_cpr and not red_cross_cpr.isdigit():
            return _staff_error(request, user, "The Red Cross CPR-C number must be digits only.")
        # Everything is validated before anything is written, so a bad date at the
        # bottom of the panel cannot leave the details above it half-saved.
        try:
            manual = _manual_dates(form)
            lockers = _locker_fields(form)
        except ValueError as exc:
            return _staff_error(request, user, str(exc))

        changes = {
            **lockers,
            **crc_change,
            "name": name,
            "email": email or None,
            "first_aid_instructor": False,
            "away": int(bool(form.get("away"))),
            "red_cross_number": red_cross_fa,
            "red_cross_cpr_number": red_cross_cpr,
            "member_code_2": code_2,
        }
        # Phone is no longer shown in the panel, but the endpoint and repository retain
        # support for older integrations without clearing an existing stored number.
        if "phone" in form:
            changes["phone"] = str(form.get("phone", "")).strip() or None
        # Only re-verify what actually changed: each check is a live request to an
        # outside service, and saving an email address should not cost any lookups.
        if code != member.member_code:
            result = await verify_society(code, name)
            if not result.ok:
                return _staff_error(request, user, f"{code}: {result.error}")
            changes["member_code"] = code
            changes["society_name"] = result.society_name
        if code_2 and code_2 != member.member_code_2:
            second_result = await verify_society(code_2, name)
            if not second_result.ok:
                return _staff_error(request, user, f"{code_2}: {second_result.error}")
        matching_name = changes.get("society_name") or member.society_name or name
        if red_cross_fa and red_cross_fa != member.red_cross_fa_number:
            certificate = await run_in_threadpool(
                verify_red_cross_number, red_cross_fa, matching_name, expected_column=FIRST_AID
            )
            if not certificate.ok:
                return _staff_error(request, user, f"Red Cross First Aid {red_cross_fa}: {certificate.error}")
        if red_cross_cpr and red_cross_cpr != member.red_cross_cpr_number:
            certificate = await run_in_threadpool(
                verify_red_cross_number, red_cross_cpr, matching_name, expected_column=CPR_C
            )
            if not certificate.ok:
                return _staff_error(request, user, f"Red Cross CPR-C {red_cross_cpr}: {certificate.error}")

        try:
            staff_repo.update(staff_id, actor=user, **changes)
        except DuplicateMemberCode as exc:
            return _staff_error(request, user, str(exc))
        for column_code, certified in manual.items():
            staff_repo.set_manual_cert(staff_id, column_code, certified, actor=user)
        return RedirectResponse("/staff", status_code=303)

    def _valid_instructor_email(email: str) -> bool:
        return re.fullmatch(r"[^\s@]+@[^\s@]+", email) is not None

    def _crc_date(form) -> str | None:
        raw = str(form.get("crc_date", "")).strip()
        if not raw:
            return None
        try:
            checked_on = date.fromisoformat(raw)
            add_years(checked_on, CRC_VALIDITY_YEARS)
        except ValueError:
            raise ValueError("CRC date must be a real date with a valid expiry.") from None
        return checked_on.isoformat()

    def _locker_fields(form) -> dict:
        if not settings.lockers_enabled:
            return {}
        fields = {"supervisor": bool(form.get("supervisor"))}
        for field in ("locker_number", "boot_size", "fit_test_date", "cartridge_date"):
            raw = str(form.get(field, "")).strip()
            if field.endswith("_date") and raw:
                label = "Fit test" if field == "fit_test_date" else "Cartridge issue"
                try:
                    parsed = date.fromisoformat(raw)
                    years = 2 if field == "fit_test_date" else 5
                    add_years(parsed, years)
                except ValueError:
                    raise ValueError(f"{label} date must be a real date with a valid expiry.") from None
                raw = parsed.isoformat()
            fields[field] = raw or None
        return fields

    def _manual_dates(form) -> dict[str, date | None]:
        """The panel's hand-entered dates, one per column. ``None`` clears an entry."""
        dates: dict[str, date | None] = {}
        for column in COLUMNS:
            raw = str(form.get(f"manual_{column.code}", "")).strip()
            try:
                dates[column.code] = date.fromisoformat(raw) if raw else None
            except ValueError:
                raise ValueError(f"{column.code} manual date must be a real date.") from None
        return dates

    # --- stored copies of certificates ---------------------------------
    @app.post("/staff/{staff_id}/files", dependencies=[Depends(require_file_uploads)])
    async def staff_file_add(staff_id: int, request: Request, user: str = Depends(current_user)):
        if not staff_repo.is_active(staff_id):
            return _staff_error(request, user, "That staff member is no longer on the roster.")
        async with request.form(max_files=1, max_fields=8) as form:
            upload = form.get("document")
            if not isinstance(upload, UploadFile) or not upload.filename:
                return _staff_error(request, user, "Choose a file to attach.")
            # The bytes land on disk first: nothing is recorded for a file that was
            # refused, and nothing is stored that no row points at.
            try:
                stored = await run_in_threadpool(store.save, upload.file)
            except RejectedUpload as exc:
                return _staff_error(request, user, str(exc))
            try:
                staff_repo.add_file(
                    staff_id,
                    filename=clean_filename(upload.filename),
                    stored_name=stored.stored_name,
                    content_type=stored.kind.content_type,
                    size_bytes=stored.size,
                    actor=user,
                )
            except ArchivedStaffError as exc:
                store.delete(stored.stored_name)
                return _staff_error(request, user, str(exc))
            except Exception:
                store.delete(stored.stored_name)
                raise
        return RedirectResponse("/staff", status_code=303)

    @app.get("/staff/{staff_id}/files/{file_id}", dependencies=[Depends(require_file_uploads)])
    def staff_file_download(staff_id: int, file_id: int, user: str = Depends(current_user)):
        record = staff_repo.file(file_id)
        # The staff id has to match as well as the file id, so a guessed number
        # cannot be walked up under some other member's URL.
        if record is None or record.staff_id != staff_id:
            raise HTTPException(status_code=404, detail="No such copy.")
        path = store.path(record.stored_name)
        if not path.exists():
            raise HTTPException(status_code=404, detail="That copy is no longer on disk.")
        return FileResponse(
            path,
            media_type=record.content_type,
            headers={
                # Always an attachment, and never sniffed: a copy is uploaded by a
                # manager but served from the application's own origin, so it is not
                # given the chance to run there.
                "Content-Disposition": _attachment(record.filename),
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.post("/staff/{staff_id}/files/{file_id}/remove", dependencies=[Depends(require_file_uploads)])
    def staff_file_remove(staff_id: int, file_id: int, user: str = Depends(current_user)):
        record = staff_repo.file(file_id)
        if record is not None and record.staff_id == staff_id:
            staff_repo.remove_file(file_id, actor=user)
            store.finish_deletions(database)
        return RedirectResponse("/staff", status_code=303)

    @app.post("/staff/{staff_id}/adopt-name")
    def staff_adopt_name(staff_id: int, user: str = Depends(current_user)):
        staff = staff_repo.get(staff_id)
        if staff and staff.society_name:
            staff_repo.update(staff_id, actor=user, name=staff.society_name)
        return RedirectResponse("/staff", status_code=303)

    @app.post("/staff/{staff_id}/remove")
    def staff_remove(staff_id: int, revision: int = Form(...), user: str = Depends(current_user)):
        if not staff_repo.remove(staff_id, actor=user, revision=revision):
            raise HTTPException(409, "Roster entry changed. Reload before removing it.")
        return RedirectResponse("/staff", status_code=303)

    def _attachment(filename: str) -> str:
        """A Content-Disposition that survives a name with an accent or a quote in it."""
        from urllib.parse import quote

        ascii_name = filename.encode("ascii", "replace").decode("ascii").replace('"', "'")
        return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"

    def _staff_error(request: Request, user: str, message: str) -> HTMLResponse:
        response = roster_page(request, user, message)
        response.status_code = 422
        return response

    # --- exports -------------------------------------------------------
    def _grid(*, workplace_first_aiders: bool = False) -> Grid:
        scan = scan_repo.latest_complete()
        if scan is None:
            raise HTTPException(status_code=404, detail="No completed scan yet.")
        if not scan["finished_at"]:
            raise HTTPException(status_code=409, detail="The completed scan has no verification timestamp.")
        scan_id = scan["id"]
        generated = datetime.fromisoformat(scan["finished_at"])
        scan_rows = rows_from_scan(database, scan_id, generated.date())
        if workplace_first_aiders:
            scan_rows = [row for row in scan_rows if not row["staff"].first_aid_instructor]
        rows = grid_rows_to_member_rows(scan_rows, COLUMNS)
        notes = scan_repo.notes(scan_id)
        return Grid(
            as_of=generated.date(),
            generated_at=generated,
            rows=tuple(rows),
            unmapped_awards=tuple(n["detail"] for n in notes if n["kind"] == "unmapped"),
            disagreements=tuple(n["detail"] for n in notes if n["kind"] == "disagreement"),
        )

    @app.get("/export.xlsx")
    def export_excel(user: str = Depends(current_user)):
        return _download(build_workbook, "xlsx", _grid())

    @app.get("/export.pdf")
    def export_pdf(user: str = Depends(current_user)):
        return _download(build_pdf, "pdf", _grid())

    @app.get("/workplace-first-aiders.xlsx")
    def export_first_aiders_excel(user: str = Depends(current_user)):
        return _download(
            build_first_aiders_workbook, "xlsx", _grid(workplace_first_aiders=True),
            stem="workplace-first-aiders",
        )

    @app.get("/workplace-first-aiders.pdf")
    def export_first_aiders_pdf(user: str = Depends(current_user)):
        return _download(
            build_first_aiders_pdf, "pdf", _grid(workplace_first_aiders=True),
            stem="workplace-first-aiders",
        )

    @app.get("/lockers.xlsx", dependencies=[Depends(require_lockers)])
    def export_lockers_excel(user: str = Depends(current_user)):
        return _download(build_lockers_workbook, "xlsx", _lockers(), stem="lockers")

    @app.get("/lockers.pdf", dependencies=[Depends(require_lockers)])
    def export_lockers_pdf(user: str = Depends(current_user)):
        return _download(build_lockers_pdf, "pdf", _lockers(), stem="lockers")

    def _download(builder, suffix: str, grid: Grid | LockerReport, *, stem: str = "certifications") -> Response:
        media = {
            "pdf": "application/pdf",
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }[suffix]
        with tempfile.TemporaryDirectory(prefix="lss-export-") as directory:
            path = Path(directory) / f"{stem}.{suffix}"
            builder(grid, path)
            payload = path.read_bytes()
        filename = f"{stem}-{grid.as_of.isoformat()}.{suffix}"
        return Response(
            payload,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # --- diagnostics and reminders -------------------------------------
    @app.get("/diagnostics", response_class=HTMLResponse)
    def diagnostics(request: Request, user: str = Depends(current_user)):
        scan_id = scan_repo.latest_complete_id()
        return render(
            request,
            "diagnostics.html",
            user=user,
            notes=scan_repo.notes(scan_id) if scan_id else [],
        )

    @app.get("/reminders", response_class=HTMLResponse)
    def reminders_page(request: Request, user: str = Depends(current_user)):
        scan_id = scan_repo.latest_complete_id()
        today = datetime.now(TIMEZONE).date()
        return render(
            request,
            "reminders.html",
            user=user,
            upcoming=scan_repo.upcoming(scan_id, settings.reminder_days, today),
            history=scan_repo.history(),
            thresholds=settings.reminder_days,
            reminder_hour=settings.reminder_hour,
            has_scan=scan_id is not None,
        )

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    return app
