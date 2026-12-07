# Developer guide

Use this page to set up a checkout and find the code and tests for the change you intend
to make.

## Set up your checkout

Install from source with the `[test]` extra and the matching Playwright Firefox
build. Follow the Windows or macOS/Linux instructions in
[Installation](./installation.md#from-source), then use
[Getting started](./getting-started.md) to check sign-in and the roster against a local
database. Use fictional records for local demonstrations.

## Run checks

From the repository root with the virtual environment active:

```bash
python -m pytest
python -m pytest tests/test_web_render.py tests/test_web_app.py
```

CI installs Firefox and runs the full suite. Browser tests use fixture pages. They do not
look up staff records. See [Testing](./testing.md) for fixture conventions and
[CI/CD](./ci-cd.md) for workflow triggers.

## Find the change point

| Task | Start here | Verify with |
| --- | --- | --- |
| Map a new award title or change validity | `lss_report/awards.py` and `lss_report/grid.py` | `tests/test_awards.py` and `tests/test_grid.py` |
| Change a roster form or a report page | `lss_report/web/app.py` and `lss_report/web/templates/` | `tests/test_web_app.py` and `tests/test_web_render.py` |
| Change a persisted field | `lss_report/web/schema.sql`, `db.py`, and `repository.py` | `tests/test_repository.py` and the affected route tests |
| Change expiry reminders | `lss_report/web/scheduler.py`, `repository.py`, and `notify.py` | `tests/test_scheduler.py` and `tests/test_notify.py` |
| Change scanner communication | `lss_report/worker.py` and `lss_report/web/worker.py` | `tests/test_worker.py` and `tests/test_scans.py` |

Read [Architecture](./architecture.md) for the data flow and [API](./api.md) for routes,
commands, and Python interfaces. Follow the
[organization's contributing guide](https://github.com/willtheorangeguy/.github/blob/main/CONTRIBUTING.md)
when preparing a change.

## Build and update the documentation

Follow the [local build steps](./ci-cd.md#building-the-docs-locally) and run a strict
MkDocs build from the project root. Keep manager instructions aligned with the visible
labels in the templates. For screenshots, use a disposable loopback instance, a database
with fictional data, and a disabled scheduler. Review each image for real identifiers,
email addresses, sign-in codes, and uploaded files before adding it to `docs/images/`.
