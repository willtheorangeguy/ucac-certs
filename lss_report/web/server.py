from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import uvicorn

from ..config import ConfigurationError, load_env_file
from .app import create_app
from .db import Database
from .repository import StaffRepository
from .settings import load_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the certification web application.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--env-file", type=Path, help="Load settings from a dotenv file.")
    parser.add_argument(
        "--seed",
        type=Path,
        help="One-time roster import from a staff.json. Ignored once the database has staff.",
    )
    parser.add_argument(
        "--seed-only",
        action="store_true",
        help="Import the roster and exit without starting the server.",
    )
    maintenance = parser.add_mutually_exclusive_group()
    maintenance.add_argument("--revoke-sessions", metavar="EMAIL", help="Sign one manager out of every session and exit.")
    maintenance.add_argument("--purge-older-than-days", type=int, metavar="DAYS",
                             help="Expire archived staff, completed scan history and audit events older than DAYS, then exit. Run offline.")
    args = parser.parse_args(argv)
    if args.purge_older_than_days is not None and not 1 <= args.purge_older_than_days <= 36500:
        parser.error("Retention days must be between 1 and 36500.")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        if args.env_file:
            load_env_file(args.env_file)
        settings = load_settings()
        if settings.dev_log_codes and args.host not in {"127.0.0.1", "::1", "localhost"}:
            raise ConfigurationError("DEV_LOG_CODES requires a loopback listener.")
    except ConfigurationError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    database = Database(settings.database_path)
    if args.revoke_sessions is not None:
        with database.write() as connection:
            connection.execute("DELETE FROM manager_session WHERE email=?", (args.revoke_sessions.strip().casefold(),))
        database.close()
        return 0
    if args.purge_older_than_days is not None:
        from .files import FileStore

        cutoff = (datetime.now(timezone.utc) - timedelta(days=args.purge_older_than_days)).isoformat()
        store = FileStore(settings.uploads_path)
        with database.write() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DELETE FROM staff WHERE removed_at < ?", (cutoff,))
            connection.execute("DELETE FROM scan WHERE finished_at < ?", (cutoff,))
            connection.execute("DELETE FROM audit WHERE created_at < ?", (cutoff,))
            connection.execute("DELETE FROM notification_log WHERE sent_at < ?", (cutoff,))
        store.finish_deletions(database)
        database.close()
        return 0
    if args.seed:
        imported = StaffRepository(database).seed_from_file(args.seed, actor="seed")
        if imported:
            logging.info("Seeded %d staff from %s; the database is the roster now.", imported, args.seed)
        else:
            logging.info("Roster already populated; ignored %s.", args.seed)

    if args.seed_only:
        return 0

    uvicorn.run(create_app(settings, database), host=args.host, port=args.port, access_log=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
