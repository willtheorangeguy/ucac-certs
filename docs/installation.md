# Installation

<!-- markdownlint-disable MD046 -->
<!-- Material tabs contain indented fences that CommonMark treats as indented code. -->

Install from a source checkout or run the published Docker image. Source installation
also provides the command-line tools and local scanner.

## Requirements

| Requirement | Version | Notes |
| --- | --- | --- |
| Python | 3.11 or newer | Declared as `requires-python` in `pyproject.toml` |
| pip | any recent | Used to install the package and its dependencies |
| Docker | any recent | Only for the container path |
| Outbound HTTPS to `lifesaving.org` | — | Every scan reads the Society member directory |

Python dependencies are resolved by pip: `playwright` and `beautifulsoup4` for Society
lookups, `requests` for Red Cross verification, `openpyxl` for Excel, `reportlab` for PDF, and
`fastapi`, `uvicorn`, `jinja2`, `itsdangerous`, and `python-multipart` for the web
application.

## From source

The recommended path, and the one the rest of these pages assume.

=== "Windows"

    ```powershell
    git clone https://github.com/willtheorangeguy/ucac-certs
    cd ucac-certs
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install ".[test]"
    .venv\Scripts\python.exe -m playwright install firefox
    ```

=== "macOS"

    ```bash
    git clone https://github.com/willtheorangeguy/ucac-certs
    cd ucac-certs
    python3 -m venv .venv
    .venv/bin/python -m pip install '.[test]'
    .venv/bin/python -m playwright install firefox
    ```

=== "Linux"

    ```bash
    git clone https://github.com/willtheorangeguy/ucac-certs
    cd ucac-certs
    python3 -m venv .venv
    .venv/bin/pip install '.[test]'
    .venv/bin/python -m playwright install --with-deps firefox
    ```

Dropping `[test]` installs the runtime only. Keep it if you intend to run the suite.
The Firefox download is still required. Re-run the browser install command after changing
the Playwright version. Docker installs Firefox and its Linux dependencies at build time
and checks that the unprivileged application user can launch it.

Installing the package registers three console scripts.

| Script | Runs |
| --- | --- |
| `lss-web` | The web application — the primary entrypoint |
| `lss-report` | The command-line report generator, for maintenance and debugging |
| `lss-worker` | The outbound scanner used with the worker transport |

## With the PowerShell helper

`scripts/run-local.ps1` creates the virtual environment, installs the package, performs a
live scan against `staff.json`, and writes `report.pdf` and `report.xlsx`:

```powershell
.\scripts\run-local.ps1
```

Pass `-SkipInstall` on subsequent runs to skip package and Firefox installation. The script fails with a
clear message if `staff.json` is absent — copy `staff.example.json` and fill it in first.

!!! warning
    This helper performs live lookups against the Society for every roster entry. Only
    use member IDs that staff have supplied for verification.

## With Docker

=== "Release image"

    Download `env.example` and `docker-compose.yml` from the same
    [GitHub release](https://github.com/willtheorangeguy/ucac-certs/releases).
    Save `env.example` as `.env`. The release sample sets `UCAC_CERTS_IMAGE`
    to the matching image. Fill in the session secret, manager allowlist,
    mail API key and sender, and public HTTPS origin. See
    [Configuration](./configuration.md#environment-variables).

    ```bash
    docker compose up -d
    ```

    If image access requires authentication, sign in to `ghcr.io` with
    `docker login ghcr.io` and a classic personal access token with `read:packages`.
    Compose stores the roster and uploads in the `cert-data` volume.

=== "Build from source"

    From the repository root, configure `.env` with the production values and run:

    ```bash
    docker build -t ucac-certs .
    docker run --rm -p 127.0.0.1:8000:8000 --env-file .env -e DATABASE_PATH=/data/lss.sqlite3 -v ucac-certs-data:/data ucac-certs
    ```

Both container paths bind the host port to loopback. Point the HTTPS reverse proxy at
`127.0.0.1:8000`. The image takes ownership of the volume at startup and drops to the
unprivileged `app` user before running the server.

## Install the local scanner

For a deployment using `SOCIETY_TRANSPORT=worker`, follow the
[Windows scanner setup](./deployment.md#local-scanner).

## Verify the installation

With the environment active, check that each command prints its usage:

```bash
lss-web --help
lss-report --help
lss-worker --help
```

```text
Run the certification web application.
```

For a running container, [the health endpoint](./api.md#health) returns `{"ok":true}`.
To verify a source checkout further, run the [test suite](./testing.md#running-the-tests).

## Upgrading

Back up the SQLite database and uploads before upgrading. Source upgrades reuse the
configured database. Startup applies the schema and the compatibility migrations in
`lss_report/web/db.py`.

```bash
git pull
.venv/bin/pip install --upgrade '.[test]'
```

For Docker Compose, use the image reference from the new release's sample and keep
your existing settings and volume. Then run `docker compose pull` and
`docker compose up -d`.

## Uninstalling

```bash
.venv/bin/pip uninstall lss-certification-report
```

For a Compose installation, run `docker compose down`. The database and uploads
survive both the package uninstall and a standard Compose shutdown. Handle those files
and their backups under your [retention policy](./deployment.md#data-protection-and-retention).

{{ support() }}
