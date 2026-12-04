"""Settings validation. A bad value must stop the process, not disable a job quietly."""

import pytest

from lss_report.config import ConfigurationError
from lss_report.web.settings import load_settings

BASE = {"DEV_LOG_CODES": "true", "SESSION_SECRET": "x" * 40, "MANAGER_EMAILS": "manager@example.org"}


def _env(**overrides) -> dict:
    return {**BASE, **overrides}


def test_the_hours_default_when_unset():
    settings = load_settings(_env())
    assert (settings.scan_hour, settings.reminder_hour) == (6, 7)


def test_optional_features_are_off_by_default_and_independently_enabled():
    default = load_settings(_env())
    assert not default.file_uploads_enabled and not default.lockers_enabled
    assert not default.crc_enabled
    uploads = load_settings(_env(ENABLE_FILE_UPLOADS=" Yes ", ENABLE_LOCKERS="0"))
    assert uploads.file_uploads_enabled and not uploads.lockers_enabled
    lockers = load_settings(_env(ENABLE_FILE_UPLOADS="false", ENABLE_LOCKERS="1"))
    assert lockers.lockers_enabled and not lockers.file_uploads_enabled
    crc = load_settings(_env(ENABLE_CRC="true"))
    assert crc.crc_enabled and not crc.file_uploads_enabled and not crc.lockers_enabled


@pytest.mark.parametrize("key", ["ENABLE_FILE_UPLOADS", "ENABLE_LOCKERS", "ENABLE_CRC"])
def test_invalid_feature_flags_are_refused(key):
    with pytest.raises(ConfigurationError, match=key):
        load_settings(_env(**{key: "typo"}))


@pytest.mark.parametrize("key", ["SCAN_HOUR", "REMINDER_HOUR"])
@pytest.mark.parametrize("value", ["24", "99", "-1"])
def test_an_hour_outside_the_clock_is_refused(key, value):
    # The scheduler fires on `now.hour == value`, so an out-of-range hour never matches
    # and the job silently never runs. That has to be a startup failure, not a default.
    with pytest.raises(ConfigurationError, match="between 0 and 23"):
        load_settings(_env(**{key: value}))


@pytest.mark.parametrize("key", ["SCAN_HOUR", "REMINDER_HOUR"])
def test_a_non_numeric_hour_is_a_configuration_error_not_a_traceback(key):
    # ConfigurationError subclasses ValueError, so a bare ValueError from int() escapes
    # the handler that reports settings problems cleanly.
    with pytest.raises(ConfigurationError):
        load_settings(_env(**{key: "noon"}))


@pytest.mark.parametrize("value", ["0", "23"])
def test_the_ends_of_the_clock_are_allowed(value):
    assert load_settings(_env(SCAN_HOUR=value)).scan_hour == int(value)


def test_an_empty_hour_falls_back_to_the_default():
    assert load_settings(_env(SCAN_HOUR="")).scan_hour == 6


def test_unknown_society_transport_is_refused():
    with pytest.raises(ConfigurationError, match="SOCIETY_TRANSPORT"):
        load_settings(_env(SOCIETY_TRANSPORT="chrome"))


def test_worker_transport_requires_a_scoped_credential():
    with pytest.raises(ConfigurationError, match="LOCAL_WORKER_TOKEN"):
        load_settings(_env(SOCIETY_TRANSPORT="worker"))
    settings = load_settings(_env(SOCIETY_TRANSPORT="worker", LOCAL_WORKER_TOKEN="x" * 43))
    assert settings.society_transport == "worker"
    assert "x" * 43 not in repr(settings)


def test_published_example_secret_is_rejected():
    with pytest.raises(ConfigurationError, match="public example"):
        load_settings(_env(SESSION_SECRET="change-me-to-a-long-random-string-at-least-32-chars"))


def test_localhost_substring_does_not_enable_development_logging():
    with pytest.raises(ConfigurationError, match="loopback"):
        load_settings(_env(BASE_URL="https://localhost.example.org"))


def test_production_requires_email_delivery():
    with pytest.raises(ConfigurationError, match="RESEND_API_KEY"):
        load_settings(_env(BASE_URL="https://certs.example.org", DEV_LOG_CODES="false"))
