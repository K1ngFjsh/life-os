"""SQLite helpers for a space explicitly selected by the application."""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Iterator, Sequence

current_db_path: ContextVar[Path | None] = ContextVar("current_db_path", default=None)
space_photo_prefix: ContextVar[str] = ContextVar("space_photo_prefix", default="")


def db_path() -> Path:
    path = current_db_path.get()
    if path is None:
        raise RuntimeError("Select a space database before opening a connection.")
    return path


@contextmanager
def use_space(path: str | Path, photo_prefix: str = "") -> Iterator[None]:
    """Use this space for the current context and restore the caller's space on exit."""
    database_token = current_db_path.set(Path(path).resolve())
    photo_token = space_photo_prefix.set(photo_prefix)
    try:
        yield
    finally:
        space_photo_prefix.reset(photo_token)
        current_db_path.reset(database_token)


def get_connection() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA foreign_keys = ON")
    except sqlite3.Error:
        connection.close()
        raise
    return connection


def init_db(schemas: Sequence[str]) -> None:
    """Install trusted schema definitions as one transaction in the selected database."""
    with closing(get_connection()) as connection:
        with connection:
            connection.executescript("BEGIN IMMEDIATE;\n" + "\n".join(schemas) + "\nCOMMIT;")
