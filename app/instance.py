"""Create or open a dedicated, versioned LIFE-OS instance directory."""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import tempfile
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from app import db, places, vault
from app.engine import ENCRYPTS, sqlite3

APP = Path(__file__).resolve().parent
FORMAT_1_MODULES = ("cellar", "dining", "travel", "remind", "cards", "signals", "news")
FORMAT_2_MODULES = (*FORMAT_1_MODULES, "approvals", "pending", "training", "access")
FORMAT_3_MODULES = (*FORMAT_2_MODULES, "phone")
FORMAT_4_MODULES = (*FORMAT_3_MODULES, "wardrobe", "links")
FORMAT_5_MODULES = (*FORMAT_4_MODULES, "ahead")
MODULES = (*FORMAT_5_MODULES, "fitness")
APPLICATION_ID = 0x4C4F5331
FORMAT = 6
FORMATS = {1: FORMAT_1_MODULES, 2: FORMAT_2_MODULES, 3: FORMAT_3_MODULES, 4: FORMAT_4_MODULES, 5: FORMAT_5_MODULES,
           FORMAT: MODULES}
SQLITE_FILE = "space.sqlite3"
CLAIM_FILE = "setup-key.txt"
PLAIN_HEADER = b"SQLite format 3\0"
OLDER = ("这份数据来自旧版本。请先用 app.backup save 备份，再用 restore 恢复到新目录，"
         "恢复时会自动升级并加密。原目录不会改动。")
AUTH_SCHEMA = """
CREATE TABLE instance_info (
    id INTEGER PRIMARY KEY CHECK(id = 1), mode TEXT NOT NULL, identifier TEXT NOT NULL,
    csrf_key BLOB NOT NULL, claim_digest TEXT
);
CREATE TABLE instance_owner (
    id INTEGER PRIMARY KEY CHECK(id = 1), username TEXT NOT NULL,
    salt BLOB NOT NULL, iterations INTEGER NOT NULL, password_hash BLOB NOT NULL
);
CREATE TABLE instance_sessions (digest TEXT PRIMARY KEY, expires INTEGER NOT NULL);
"""


class InstanceError(ValueError):
    """The selected directory cannot safely serve this instance."""


@dataclass(frozen=True)
class Instance:
    database: Path
    mode: str
    port: int
    identifier: str
    csrf_key: bytes = field(repr=False)
    public_origin: str | None = None

    @property
    def claim_file(self) -> Path:
        return self.database.parent / CLAIM_FILE

    @property
    def url(self) -> str:
        return self.public_origin or f"http://127.0.0.1:{self.port}"


def _https_origin(value: str | None, mode: str) -> str | None:
    if value is None:
        return None
    if mode != "private":
        raise InstanceError("演示只接受本机连接。")
    try:
        address = urlsplit(value)
        port = address.port
    except ValueError as error:
        raise InstanceError("请输入有效的 HTTPS 域名和端口。") from error
    host = address.hostname or ""
    valid_names = all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", name)
                      for name in host.split("."))
    if (address.scheme != "https" or address.path not in {"", "/"} or address.query
            or address.fragment or address.username is not None or address.password is not None
            or not valid_names or len(host) > 253 or port == 0
            or not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]+)?", address.netloc)
            or not value.isascii() or any(ord(ch) <= 32 for ch in value)):
        raise InstanceError("请输入单一的 HTTPS 来源。可含端口，不含用户名、路径或参数。")
    return "https://" + host + (f":{port}" if port and port != 443 else "")


def local_path(value: str | Path) -> Path:
    """Validate the original path components, then return a local path outside the source tree."""
    raw = os.fspath(value)
    supplied = Path(raw)
    if not raw or raw.startswith(("\\\\", "//")) or (supplied.anchor and not supplied.is_absolute()):
        raise InstanceError("Choose a fully specified local path or a relative path.")
    candidate = supplied if supplied.is_absolute() else Path.cwd() / supplied
    if str(candidate).startswith(("\\\\", "//")):
        raise InstanceError("Choose a local path.")

    # Inspect links before a later parent component can hide them. A lexical
    # normalization of alias/../child would discard the alias without checking it.
    current = Path(candidate.anchor)
    for part in candidate.parts[1:]:
        if part == "..":
            current = current.parent
            continue
        current = current / part
        if current.is_symlink() or current.is_junction():
            raise InstanceError("Instance paths must use ordinary local directories.")

    canonical = current.resolve(strict=False)
    if str(canonical).startswith(("\\\\", "//")) or canonical.is_relative_to(APP.parent.resolve()):
        raise InstanceError("Choose a local data directory outside the source tree.")
    return canonical


def module_schemas(modules: tuple[str, ...]) -> str:
    return "\n".join((APP / "modules" / name / "schema.sql").read_text(encoding="utf-8") for name in modules)


def upgrade(conn: sqlite3.Connection) -> None:
    """Add the tables introduced after this database was made. Existing tables and rows are left as they are.

    Every older record also gets its place in 知识图谱 and its links, in the same transaction.
    """
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == FORMAT or version not in FORMATS:
        return
    added = tuple(name for name in MODULES if name not in FORMATS[version])
    fill = [(APP / "modules" / name / "backfill.sql").read_text(encoding="utf-8") for name in ("links", "ahead") if name in added]
    try:
        conn.executescript("BEGIN IMMEDIATE;\n" + "\n".join((module_schemas(added), *fill)))
        if "links" in added:
            _join_cities(conn)
        conn.execute(f"PRAGMA user_version = {FORMAT}")
        conn.commit()
    except sqlite3.Error:
        if conn.in_transaction:
            conn.rollback()
        raise


def _join_cities(conn: sqlite3.Connection) -> None:
    """Older versions stored 香港 and Hong Kong as two cities. Mark them as the same one and keep both rows."""
    keys = ("name_zh", "name_en", "country_iso2")
    rows = [dict(zip(("thing", *keys), row)) for row in conn.execute(
        f"SELECT t.id, {', '.join('c.' + key for key in keys)} FROM cities c "
        "JOIN things t ON t.kind = 'city' AND t.row_id = CAST(c.id AS TEXT) ORDER BY c.id")]
    for index, row in enumerate(rows):
        first = next((other for other in rows[:index]
                      if other["country_iso2"] == row["country_iso2"] and places.same_city(other, row)), None)
        if first:
            conn.execute("INSERT INTO links (from_id, rel, to_id, state, origin, reason) "
                         "VALUES (?, 'same_as', ?, 'confirmed', 'owner', '升级时按城市的中英文名合并')", (row["thing"], first["thing"]))


def _check_storage(storage: Path) -> None:
    allowed = {SQLITE_FILE, CLAIM_FILE, vault.KEY_FILE, vault.NEW_KEY_FILE, vault.LOCK_FILE,
               SQLITE_FILE + "-wal", SQLITE_FILE + "-shm", SQLITE_FILE + "-journal"}
    if storage.is_symlink() or storage.is_junction() or not storage.is_dir():
        raise InstanceError("The instance storage directory is invalid.")
    for path in storage.iterdir():
        if (path.name not in allowed or path.is_symlink() or path.is_junction()
                or not path.is_file() or path.stat().st_nlink != 1):
            raise InstanceError("The storage directory contains an unrecognized file.")


def _initialize(storage: Path, mode: str) -> None:
    if mode == "private" and not ENCRYPTS:
        raise InstanceError("缺少加密用的组件 sqlcipher3，不能建立私人实例。请用 uv sync 重新安装。")
    database = storage / SQLITE_FILE
    with database.open("xb"):
        pass
    database.chmod(0o600)
    # A private instance is encrypted from its first byte. The demo holds only made-up records and stays readable.
    data_key = secrets.token_bytes(32) if mode == "private" else None
    with closing(db.connect(database, key=data_key)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        ddl = (APP / "core" / "schema.sql").read_text(encoding="utf-8") + "\n" + module_schemas(MODULES)
        claim = secrets.token_urlsafe(32) if mode == "private" else ""
        digest = hashlib.sha256(claim.encode("ascii")).hexdigest() if claim else None
        keys = vault.new_keys(FORMAT, {"setup": vault.lock(data_key, "setup", claim)}) if claim else None
        with conn:
            conn.executescript("BEGIN IMMEDIATE;\n" + AUTH_SCHEMA + ddl)
            conn.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            conn.execute(f"PRAGMA user_version = {FORMAT}")
            conn.execute("INSERT INTO instance_info VALUES (1, ?, ?, ?, ?)",
                         (mode, keys["identifier"] if keys else secrets.token_hex(12), secrets.token_bytes(32), digest))
            if mode == "demo":
                from app.demo_data import seed_demo
                seed_demo(conn)
        if claim:
            vault.write(storage, keys)
            fd = os.open(storage / CLAIM_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="ascii") as handle:
                handle.write(claim + "\n")


def _open_existing(storage: Path, mode: str, port: int, public_origin: str | None) -> Instance:
    _check_storage(storage)
    database = storage / SQLITE_FILE
    if not database.is_file():
        raise InstanceError("This directory has no LIFE-OS database.")
    if mode == "private":
        return _open_private(storage, database, port, public_origin)
    if (storage / vault.KEY_FILE).exists():
        raise InstanceError("This instance belongs to a different mode.")
    # Initialization publishes a closed, checkpointed database. Its identity fields
    # are immutable; inspect only that file before opening it for normal writes.
    try:
        with closing(db.connect(database, mode="ro&immutable=1")) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            known = conn.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
            if known and version in FORMATS and version != FORMAT:
                raise InstanceError(OLDER)
            if not known or version != FORMAT:
                raise InstanceError("Unrecognized database or unsupported instance format.")
            row = conn.execute("SELECT mode, identifier, csrf_key FROM instance_info WHERE id=1").fetchone()
    except sqlite3.DatabaseError as error:
        raise InstanceError("The selected database is not a supported LIFE-OS instance.") from error
    if row is None or row[0] != mode:
        raise InstanceError("This instance belongs to a different mode.")
    if (not isinstance(row[1], str) or len(row[1]) != 24
            or not all(ch in "0123456789abcdef" for ch in row[1])
            or not isinstance(row[2], bytes) or len(row[2]) != 32):
        raise InstanceError("Invalid instance identity.")
    return Instance(database, mode, port, row[1], row[2], public_origin)


def _open_private(storage: Path, database: Path, port: int, public_origin: str | None) -> Instance:
    """Open the outside of a private instance. The database stays locked until the owner signs in."""
    if not (storage / vault.KEY_FILE).exists():
        with database.open("rb") as handle:
            plain = handle.read(16) == PLAIN_HEADER
        if not plain:
            raise InstanceError("钥匙文件 keys.json 不见了。没有它，数据库打不开。请用备份恢复。")
        with closing(db.connect(database, mode="ro&immutable=1")) as conn:
            try:
                row = conn.execute("SELECT mode FROM instance_info WHERE id=1").fetchone()
                version = conn.execute("PRAGMA user_version").fetchone()[0]
            except sqlite3.DatabaseError as error:
                raise InstanceError("The selected database is not a supported LIFE-OS instance.") from error
        if row is None or row[0] != "private":
            raise InstanceError("This instance belongs to a different mode.")
        if version not in FORMATS:
            raise InstanceError("Unrecognized database or unsupported instance format.")
        raise InstanceError(OLDER)
    try:
        keys = vault.read(storage)
    except vault.VaultError as error:
        raise InstanceError(str(error)) from error
    if keys["format"] in FORMATS and keys["format"] != FORMAT:
        raise InstanceError(OLDER)
    if keys["format"] != FORMAT:
        raise InstanceError("Unrecognized database or unsupported instance format.")
    if not ENCRYPTS:
        raise InstanceError("缺少加密用的组件 sqlcipher3，打不开私人实例。请用 uv sync 重新安装。")
    db.set_key(database, None)
    # Forms left open before a restart expire. Whoever wants to send one has to sign in again anyway.
    return Instance(database, "private", port, keys["identifier"], secrets.token_bytes(32), public_origin)


def open_instance(data_dir: str | Path, mode: str, *, port: int = 8000,
                  public_origin: str | None = None) -> Instance:
    if mode not in {"private", "demo"} or not 1 <= port <= 65535:
        raise InstanceError("Use demo or private mode and a valid TCP port.")
    public_origin = _https_origin(public_origin, mode)
    root = local_path(data_dir)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    storage = root / "instance"
    entries = list(root.iterdir())
    if entries == [storage]:
        return _open_existing(storage, mode, port, public_origin)
    if entries:
        raise InstanceError("Choose an empty directory or an existing LIFE-OS instance.")
    # Publish the entire store together. An interrupted preparation is never opened
    # as a finished instance. A second initializer cannot replace a nonempty store.
    with tempfile.TemporaryDirectory(dir=root, prefix=".initializing-") as stage_name:
        stage = Path(stage_name)
        _initialize(stage, mode)
        if list(root.iterdir()) != [stage]:
            raise InstanceError("The directory changed while the instance was being prepared.")
        stage.rename(storage)
    return _open_existing(storage, mode, port, public_origin)
