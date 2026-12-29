"""SQLite helpers for a space explicitly selected by the application."""

from __future__ import annotations

import time
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Iterator, Sequence

from app.engine import sqlite3


class _Shared(sqlite3.Connection):
    """A connection lent to several repository functions, so that their writes become one change.

    Each of them opens, commits and closes as usual. Only `transaction()` really does.
    """
    path: Path
    failed = False

    def __enter__(self):
        return self

    def __exit__(self, kind, error, trace) -> None:
        self.failed = self.failed or kind is not None

    def execute(self, sql: str, *args) -> sqlite3.Cursor:
        return self.cursor() if sql in {"BEGIN IMMEDIATE", "COMMIT"} else super().execute(sql, *args)

    def rollback(self) -> None:
        self.failed = True

    def commit(self) -> None:
        pass

    def close(self) -> None:
        pass


current_db_path: ContextVar[Path | None] = ContextVar("current_db_path", default=None)
_shared: ContextVar[_Shared | None] = ContextVar("shared_connection", default=None)
space_photo_prefix: ContextVar[str] = ContextVar("space_photo_prefix", default="")


# Keys of the encrypted databases this process may open, in memory only. None: known to be locked.
_keys: dict[Path, bytes | None] = {}


class Locked(RuntimeError):
    """The database is encrypted, and nobody has opened it since LIFE-OS started."""


def set_key(path: str | Path, key: bytes | None) -> None:
    _keys[Path(path).resolve()] = key


def is_locked(path: str | Path) -> bool:
    return _keys.get(Path(path).resolve(), b"") is None


def connect(path: str | Path, *, mode: str = "", key: bytes | None = None,
            factory: type[sqlite3.Connection] = sqlite3.Connection) -> sqlite3.Connection:
    """Open a file with its key. mode is empty, "ro", or "ro&immutable=1" for a closed file nobody writes to."""
    path = Path(path).resolve()
    key = key or _keys.get(path)
    if key is None and path in _keys:
        raise Locked("LIFE-OS 已锁上。请用密码登录来解锁。")
    connection = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, factory=factory) if mode else sqlite3.connect(path, factory=factory)
    if key is not None:
        # The key is random already, so SQLCipher takes it as it is and does not stretch it for every connection.
        connection.execute(f"PRAGMA key = \"x'{key.hex()}'\"")
    return connection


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
    path, shared = db_path(), _shared.get()
    return shared if shared is not None and shared.path == path else _open(path)


@contextmanager
def transaction(*, read_only: bool = False) -> Iterator[sqlite3.Connection]:
    """Make every repository call in the block part of one transaction. An error undoes all of them."""
    if _shared.get() is not None:
        raise RuntimeError("A transaction is already open.")
    connection = _open(db_path(), _Shared)
    connection.path = db_path()
    token = _shared.set(connection)
    try:
        if read_only:
            connection.execute("PRAGMA query_only = ON")
        sqlite3.Connection.execute(connection, "BEGIN" if read_only else "BEGIN IMMEDIATE")
        yield connection
        if connection.failed:
            raise RuntimeError("Part of this change failed, so none of it was stored.")
        sqlite3.Connection.commit(connection)
    finally:
        _shared.reset(token)
        sqlite3.Connection.close(connection)  # Discards whatever was not committed.


def update_row(connection: sqlite3.Connection, table: str, row_id: int, values: dict) -> None:
    """Change the given columns of one row. Table and column names come from the code, never from a request."""
    if values:
        connection.execute(f"UPDATE {table} SET {', '.join(name + ' = ?' for name in values)} WHERE id = ?",
                           (*values.values(), row_id))


def _use_wal(connection: sqlite3.Connection) -> None:
    """Only the first connection of a new or restored database really switches. SQLite does not wait for that lock itself."""
    for _ in range(100):
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            return
        except sqlite3.OperationalError as error:
            if "locked" not in str(error):
                raise
            time.sleep(0.05)
    connection.execute("PRAGMA journal_mode = WAL")


def _open(path: Path, factory: type[sqlite3.Connection] = sqlite3.Connection) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = connect(path, factory=factory)
    try:
        connection.row_factory = sqlite3.Row
        _use_wal(connection)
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
