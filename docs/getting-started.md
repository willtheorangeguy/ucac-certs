# Getting started

Start a local copy of UCAC Certifications, sign in as a manager, and save a fictional
instructor. This walkthrough works without a live certification lookup or an email provider.
If you already have an application address, start with the [Manager guide](./usage.md).

<!-- markdownlint-disable MD046 -->
<!-- Material tabs contain indented fences that CommonMark treats as indented code. -->

## Prerequisites

| Requirement | Check with |
| --- | --- |
| Python 3.11 or newer | `python --version` |
| pip | `python -m pip --version` |
| Git | `git --version` |

## Install

=== "Windows"

    ```powershell
    git clone https://github.com/willtheorangeguy/ucac-certs.git
    cd ucac-certs
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install .
    ```

=== "macOS / Linux"

    ```bash
    git clone https://github.com/willtheorangeguy/ucac-certs.git
    cd ucac-certs
    python3 -m venv .venv
    .venv/bin/python -m pip install .
    ```

See [Installation](./installation.md) for the browser setup needed for live lookups
and for the Docker paths.

## First run

1. Write an ignored local settings file with a generated session secret and a separate
   demonstration database.

    === "Windows"

        ```powershell
        $demoSecret = .venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
        @"
        SESSION_SECRET=$demoSecret
        MANAGER_EMAILS=manager@example.org
        BASE_URL=http://127.0.0.1:8000
        DEV_LOG_CODES=true
        DISABLE_SCHEDULER=1
        DATABASE_PATH=data/demo.sqlite3
        "@ | Set-Content -Encoding ascii .env.demo
        ```

    === "macOS / Linux"

        ```bash
        demo_secret=$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))')
        cat > .env.demo <<EOF
        SESSION_SECRET=$demo_secret
        MANAGER_EMAILS=manager@example.org
        BASE_URL=http://127.0.0.1:8000
        DEV_LOG_CODES=true
        DISABLE_SCHEDULER=1
        DATABASE_PATH=data/demo.sqlite3
        EOF
        ```

2. Start the app from the same checkout.

    === "Windows"

        ```powershell
        .venv\Scripts\python.exe -m lss_report.web.server --env-file .env.demo
        ```

    === "macOS / Linux"

        ```bash
        .venv/bin/python -m lss_report.web.server --env-file .env.demo
        ```

    The server reports `Uvicorn running on http://127.0.0.1:8000`. Existing environment
    variables take priority over the file. See [Configuration](./configuration.md#precedence)
    if the app picks up settings from another instance.

3. Open [the local app](http://127.0.0.1:8000). Enter `manager@example.org` and select
   **Email me a sign-in code**. Read the eight-character code from the server log,
   enter it in **Sign-in code**, and select **Sign in**. **Overview** opens.

4. Select **Staff**, then **Add a staff member**. Enter `Jordan Vale` as **Name**,
   `jordan@example.org` as **Email**, and select **First Aid Instructor**.
   Select **Add staff member**. The entry appears in the **First Aid Instructors**
   table.

## What the app saved

The app stored the session and instructor in `data/demo.sqlite3`. The instructor
does not need a Society ID. A certification scan has not run, so the dashboard still
prompts you to populate scanned results.

## Next steps

- Follow the [Manager guide](./usage.md) to add a lifeguard and run a scan after installing Firefox.
- See [Configuration](./configuration.md) to enable locker tracking or other optional features.
- Use the [Developer guide](./development.md) to find the relevant code and tests.
- Follow [Deployment](./deployment.md) for mail delivery and a production database.
