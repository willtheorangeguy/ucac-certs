from __future__ import annotations

import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from importlib import resources
from pathlib import Path
from typing import Iterator

SCHEMA = resources.files("lss_report.web").joinpath("schema.sql")


def connect(database_path: Path) -> sqlite3.Connection:
    if str(database_path) != ":memory:":
        database_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(database_path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        if os.name == "posix":
            database_path.chmod(0o600)
            for suffix in ("-wal", "-shm", "-journal"):
                sidecar = Path(str(database_path) + suffix)
                if sidecar.exists():
                    sidecar.chmod(0o600)
    connection = sqlite3.connect(database_path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA secure_delete = ON")
    return connection


def initialise(connection: sqlite3.Connection) -> None:
    _preserve_public_ids(connection)
    connection.executescript(SCHEMA.read_text(encoding="utf-8"))
    migrate(connection)
    connection.commit()


def _preserve_public_ids(connection: sqlite3.Connection) -> None:
    """Upgrade public row IDs without firing file-deletion triggers or cascading rows."""
    connection.execute("PRAGMA foreign_keys=OFF")
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            upgraded = False
            for table in ("staff", "certificate_file"):
                original = connection.execute(
                    "SELECT sql FROM sqlite_schema WHERE type='table' AND name=?", (table,)
                ).fetchone()
                if not original or "AUTOINCREMENT" in original[0].upper():
                    continue
                upgraded = True
                objects = connection.execute(
                    "SELECT sql FROM sqlite_schema WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL",
                    (table,),
                ).fetchall()
                # Preserve the exact legacy columns, constraints and values. The normal
                # schema migration below then adds any fields missing on older installs.
                definition = original[0][original[0].index("("):]
                definition, count = re.subn(r"(\bid\s+INTEGER\s+PRIMARY\s+KEY)\b",
                                            r"\1 AUTOINCREMENT", definition, count=1, flags=re.I)
                if count != 1:
                    raise RuntimeError(f"Unrecognized primary key for {table}")
                connection.execute(f"CREATE TABLE replacement {definition}")
                connection.execute(f"INSERT INTO replacement SELECT * FROM {table}")
                connection.execute(f"DROP TABLE {table}")
                connection.execute(f"ALTER TABLE replacement RENAME TO {table}")
                for obj in objects:
                    connection.execute(obj[0])
                # Previously purged IDs have no tombstones. Start new IDs in a
                # separate high range, above the sequential IDs of legacy rosters.
                connection.execute("UPDATE sqlite_sequence SET seq=max(seq, ?) WHERE name=?", (2**40, table))
            if upgraded and connection.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("Foreign key violation during public ID migration")
    finally:
        connection.execute("PRAGMA foreign_keys=ON")


# Columns added to an existing table after the first release. `CREATE TABLE IF NOT
# EXISTS` leaves a live database's older table untouched, so new columns have to be
# added here as well as in schema.sql.
_ADDED_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("staff", "revision", "INTEGER NOT NULL DEFAULT 1"),
    ("login_token", "last_sent_at", "TEXT"),
    ("staff", "red_cross_number", "TEXT"),
    ("staff", "member_code_2", "TEXT"),
    ("staff", "red_cross_cpr_number", "TEXT"),
    ("staff", "supervisor", "INTEGER NOT NULL DEFAULT 0"),
    ("staff", "first_aid_instructor", "INTEGER NOT NULL DEFAULT 0"),
    ("staff", "crc_date", "TEXT"),
    ("staff", "locker_number", "TEXT"),
    ("staff", "fit_test_date", "TEXT"),
    ("staff", "cartridge_date", "TEXT"),
    ("staff", "boot_size", "TEXT"),
)


def migrate(connection: sqlite3.Connection) -> None:
    for table, column, definition in _ADDED_COLUMNS:
        existing = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    # Legacy audit rows include contact details, document names and certificate dates.
    connection.execute(
        "UPDATE audit SET target=NULL, detail=NULL WHERE action='staff.add' AND detail IS NOT NULL"
    )
    connection.execute("UPDATE audit SET detail=NULL WHERE action='staff.update' AND detail LIKE '{%'")
    connection.execute(
        "UPDATE audit SET detail=NULL WHERE detail IS NOT NULL AND "
        "(action IN ('file.add','file.remove') OR "
        "(action='manual_cert.set' AND detail GLOB '* [0-9][0-9][0-9][0-9]-*'))"
    )
    # schema.sql has already installed the replacement index that allows blank codes.
    connection.execute("DROP INDEX IF EXISTS staff_active_code")


class Database:
    """Small synchronous wrapper. One connection, serialised by SQLite itself.

    The app is single-process and low traffic, so a connection pool would be more
    machinery than the workload justifies.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self._connection = connect(path)
        # One connection is shared by request threads and the scan worker. Without
        # this lock a rollback in one thread would discard another thread's
        # uncommitted rows, because the transaction belongs to the connection.
        self._lock = threading.RLock()
        initialise(self._connection)

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._connection
            except Exception:
                self._connection.rollback()
                raise
            self._connection.commit()

    def query(self, sql: str, parameters: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._connection.execute(sql, parameters).fetchall()

    def query_one(self, sql: str, parameters: tuple = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._connection.execute(sql, parameters).fetchone()

    def close(self) -> None:
        self._connection.close()
