"""Shared by the web tests: private instances as an earlier LIFE-OS left them, and what a database holds."""
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app import db, instance as instances, vault
from app.engine import sqlite3
from app.owner import hashed


def make(path: Path, version: int, username: str, password: str) -> Path:
    """A readable instance with one fictional owner. Returns the database file. Later formats only added modules, so the tables follow from the module list."""
    folder = path / "instance"
    folder.mkdir(parents=True)
    database = folder / instances.SQLITE_FILE
    with closing(db.connect(database)) as conn, conn:
        conn.row_factory = sqlite3.Row
        core = (instances.APP / "core" / "schema.sql").read_text(encoding="utf-8")
        conn.executescript(instances.AUTH_SCHEMA + core + "\n" + instances.module_schemas(instances.FORMATS[version]))
        conn.execute(f"PRAGMA application_id = {instances.APPLICATION_ID}")
        conn.execute(f"PRAGMA user_version = {version}")
        conn.execute("INSERT INTO instance_info VALUES (1, 'private', ?, ?, NULL)", ("ab" * 12, b"k" * 32))
        conn.execute("INSERT INTO instance_owner VALUES (1, ?, ?, ?, ?)", (username, *hashed(password)))
    return database


def contents(conn) -> dict[str, list[tuple]]:
    """Every table and every row, to compare or to search."""
    names = [row[0] for row in conn.execute("SELECT name FROM sqlite_schema WHERE type = 'table' ORDER BY name")]
    return {name: [tuple(row) for row in conn.execute(f'SELECT * FROM "{name}"')] for name in names}


def quick_locks():
    cheap = patch.dict(vault.COST, n=2 ** 4)
    return cheap.start, cheap.stop
