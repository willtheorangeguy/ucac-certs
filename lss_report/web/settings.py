from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from ..config import ConfigurationError, society_transport

DEFAULT_DATABASE = Path("data/lss.sqlite3")
DEFAULT_UPLOADS = Path("data/uploads")
LOGIN_CODE_MINUTES = 15
SESSION_DAYS = 30


def _split(raw: str) -> list[str]:
    return [item.strip().casefold() for item in raw.replace(",", "\n").split("\n") if item.strip()]


def _hour(env: dict[str, str], key: str, default: str) -> int:
    """Read an hour-of-day setting, rejecting anything the scheduler could never match.

    Both failure modes here used to be silent in their own way. A non-numeric value
    raised a bare ``ValueError``, which is the *parent* of ``ConfigurationError`` and so
    escaped the handler that reports settings problems cleanly. An out-of-range value was
    accepted outright, and since the scheduler fires on ``now.hour == value`` the job then
    never ran at all — the worst outcome for a tool whose purpose is noticing expiries.
    """
    raw = env.get(key, default).strip() or default
    try:
        hour = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{key} must be a whole number between 0 and 23.") from exc
    if not 0 <= hour <= 23:
        raise ConfigurationError(f"{key} must be between 0 and 23, not {hour}.")
    return hour


def _feature_enabled(env: dict[str, str], key: str) -> bool:
    value = env.get(key, "").strip().casefold()
    if value in {"1", "true", "yes"}:
        return True
    if value in {"", "0", "false", "no"}:
        return False
    raise ConfigurationError(f"{key} must be 1, true, yes, 0, false, or no.")


@dataclass(frozen=True)
class Settings:
    database_path: Path
    uploads_path: Path
    session_secret: str
    base_url: str
    managers: tuple[str, ...]
    resend_api_key: str | None = None
    mail_from: str = "certifications@example.org"
    scan_hour: int = 6
    reminder_hour: int = 7
    reminder_days: tuple[int, ...] = (30, 14, 7)
    society_transport: str = "firefox"
    worker_token: str | None = field(default=None, repr=False)
    warnings: tuple[str, ...] = field(default=())
    file_uploads_enabled: bool = False
    lockers_enabled: bool = False
    crc_enabled: bool = False
    dev_log_codes: bool = False

    def is_manager(self, email: str) -> bool:
        return email.strip().casefold() in self.managers

    @property
    def email_enabled(self) -> bool:
        return bool(self.resend_api_key)


def load_settings(environ: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ if environ is None else environ)
    transport = society_transport(env)
    worker_token = env.get("LOCAL_WORKER_TOKEN", "").strip() or None
    if transport == "worker" and (not worker_token or len(worker_token) < 32):
        raise ConfigurationError("Worker transport requires LOCAL_WORKER_TOKEN with at least 32 characters.")
    warnings: list[str] = []

    secret = env.get("SESSION_SECRET", "").strip()
    if not secret:
        raise ConfigurationError("SESSION_SECRET is required.")
    if secret == "change-me-to-a-long-random-string-at-least-32-chars":
        raise ConfigurationError("Replace the public example SESSION_SECRET.")
    if len(secret) < 32:
        raise ConfigurationError("SESSION_SECRET must be at least 32 characters.")

    managers = tuple(_split(env.get("MANAGER_EMAILS", "")))
    if not managers:
        raise ConfigurationError("MANAGER_EMAILS must list at least one address.")
    if any("@" not in address for address in managers):
        raise ConfigurationError("MANAGER_EMAILS contains an entry that is not an address.")

    dev_log_codes = _feature_enabled(env, "DEV_LOG_CODES")
    base_url = env.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    origin = urlsplit(base_url)
    loopback = origin.hostname in {"localhost", "127.0.0.1", "::1"}
    if not origin.hostname or origin.username or origin.password or origin.path or origin.query or origin.fragment:
        raise ConfigurationError("BASE_URL must be a plain web origin.")
    if dev_log_codes and not loopback:
        raise ConfigurationError("DEV_LOG_CODES requires a loopback BASE_URL.")
    if origin.scheme != "https" and not (dev_log_codes and origin.scheme == "http" and loopback):
        raise ConfigurationError("BASE_URL must use HTTPS outside explicit local development.")
    mail_key = env.get("RESEND_API_KEY", "").strip()
    if not mail_key and not dev_log_codes:
        raise ConfigurationError("RESEND_API_KEY is required outside explicit local development.")

    # Copies of certificates default to sitting beside the database rather than at a
    # fixed path, so a deployment that moves its data volume takes them along without
    # having to remember a second setting.
    database_path = Path(env.get("DATABASE_PATH", DEFAULT_DATABASE))
    uploads = env.get("UPLOADS_PATH", "").strip()
    uploads_path = Path(uploads) if uploads else database_path.parent / DEFAULT_UPLOADS.name

    return Settings(
        database_path=database_path,
        uploads_path=uploads_path,
        session_secret=secret,
        base_url=base_url,
        dev_log_codes=dev_log_codes,
        managers=managers,
        resend_api_key=mail_key or None,
        mail_from=env.get("MAIL_FROM", "certifications@example.org"),
        scan_hour=_hour(env, "SCAN_HOUR", "6"),
        reminder_hour=_hour(env, "REMINDER_HOUR", "7"),
        warnings=tuple(warnings),
        society_transport=transport,
        worker_token=worker_token,
        file_uploads_enabled=_feature_enabled(env, "ENABLE_FILE_UPLOADS"),
        lockers_enabled=_feature_enabled(env, "ENABLE_LOCKERS"),
        crc_enabled=_feature_enabled(env, "ENABLE_CRC"),
    )
