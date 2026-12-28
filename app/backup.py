"""Back up or restore a claimed private LIFE-OS instance using SQLite snapshots."""

from __future__ import annotations

import argparse
import os
import secrets
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from app.instance import (
    APP, APPLICATION_ID, AUTH_SCHEMA, FORMATS, MODULES, SQLITE_FILE,
    InstanceError, _check_storage, local_path, module_schemas, upgrade,
)

ARCHIVE = "snapshot"


def _source_database(root: Path, restore: bool) -> Path:
    folder = root / (ARCHIVE if restore else "instance")
    if not root.is_dir() or set(root.iterdir()) != {folder}:
        raise InstanceError("请选择 LIFE-OS 专属备份目录。" if restore else "请选择已有的 LIFE-OS 私人实例目录。")
    _check_storage(folder)
    database = folder / SQLITE_FILE
    if not database.is_file() or (restore and set(folder.iterdir()) != {database}):
        raise InstanceError("目录内缺少完整的 SQLite 快照。")
    return database


def _destination(source: Path, value: str | Path) -> Path:
    target = local_path(value)
    if target.is_relative_to(source) or source.is_relative_to(target):
        raise InstanceError("源和目标须使用互不包含的独立目录。")
    if target.exists() or not target.parent.is_dir():
        raise InstanceError("目标目录必须尚未存在，其父目录必须已存在。")
    for parent in target.parents:
        if (any((parent / child / SQLITE_FILE).exists() for child in ("instance", ARCHIVE))
                or (parent / SQLITE_FILE).exists()):
            raise InstanceError("不能在另一份实例或备份目录内写入。")
    return target


def _expected_tables(modules: tuple[str, ...]) -> dict[str, set[str]]:
    """Read the table and column contract from this application's versioned DDL."""
    with closing(sqlite3.connect(":memory:")) as reference:
        reference.executescript(AUTH_SCHEMA)
        reference.executescript((APP / "core" / "schema.sql").read_text(encoding="utf-8"))
        reference.executescript(module_schemas(modules))
        names = reference.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        return {
            name: {row[0] for row in reference.execute("SELECT name FROM pragma_table_info(?)", (name,))}
            for (name,) in names
        }


def _check_snapshot(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if (conn.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID
            or version not in FORMATS):
        raise InstanceError("数据库格式与当前 LIFE-OS 版本不匹配。")
    for name, required in _expected_tables(FORMATS[version]).items():
        columns = {row[0] for row in conn.execute("SELECT name FROM pragma_table_info(?)", (name,))}
        if not required.issubset(columns):
            raise InstanceError("数据库缺少当前版本所需的表或字段。")
    claimed = conn.execute(
        "SELECT 1 FROM instance_info i JOIN instance_owner o ON i.id=o.id "
        "WHERE i.id=1 AND i.mode='private' AND i.claim_digest IS NULL"
    ).fetchone()
    if claimed is None:
        raise InstanceError("只能备份和恢复已经认领的私人实例。")
    if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise InstanceError("SQLite 数据库未通过完整性检查。")
    if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise InstanceError("数据库包含无效的外键。")


def _snapshot(database: Path, output: Path, restore: bool) -> None:
    # A live database must see committed WAL pages. An archive is a closed single file.
    uri = database.as_uri() + ("?mode=ro&immutable=1" if restore else "?mode=ro")
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(uri, uri=True)) as source, closing(sqlite3.connect(output)) as dest:
        source.backup(dest, pages=256)
        dest.execute("PRAGMA trusted_schema=OFF")
        dest.execute("PRAGMA journal_mode=DELETE")
        _check_snapshot(dest)
        # A backup keeps the format it came from. Only the restored copy is upgraded.
        if restore:
            upgrade(dest)
        dest.execute("PRAGMA secure_delete=ON")
        with dest:
            dest.execute("DELETE FROM instance_sessions")
            # A key revoked after the backup must not come back to life.
            version = dest.execute("PRAGMA user_version").fetchone()[0]
            if version >= 2:
                dest.execute("DELETE FROM access_grants")
                dest.execute("DELETE FROM access_keys")
            # Nor may a phone that was signed out.
            if version >= 3:
                dest.execute("DELETE FROM phone_sessions")
            dest.execute("UPDATE instance_info SET identifier=?, csrf_key=?, claim_digest=NULL WHERE id=1",
                         (secrets.token_hex(12), secrets.token_bytes(32)))
        # Remove free pages that may still hold data previously deleted in the source.
        dest.execute("VACUUM")
        _check_snapshot(dest)


def _copy(source_dir: str | Path, new_dir: str | Path, *, restore: bool) -> Path:
    source = local_path(source_dir)
    database = _source_database(source, restore)
    target = _destination(source, new_dir)
    target.mkdir(mode=0o700)
    try:
        with tempfile.TemporaryDirectory(prefix=".preparing-", dir=target) as scratch:
            stage = Path(scratch)
            _snapshot(database, stage / SQLITE_FILE, restore)
            if set(stage.iterdir()) != {stage / SQLITE_FILE} or set(target.iterdir()) != {stage}:
                raise InstanceError("目标目录在准备期间发生了变化。")
            stage.rename(target / ("instance" if restore else ARCHIVE))
    except BaseException:
        # Remove only the empty reservation we made. Preserve any unrelated files.
        try:
            target.rmdir()
        except OSError:
            pass
        raise
    return target


def save(source_dir: str | Path, new_backup_dir: str | Path) -> Path:
    return _copy(source_dir, new_backup_dir, restore=False)


def restore(backup_dir: str | Path, new_instance_dir: str | Path) -> Path:
    return _copy(backup_dir, new_instance_dir, restore=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="备份或恢复已认领的 LIFE-OS 私人实例。")
    parser.add_argument("operation", choices=("save", "restore"))
    parser.add_argument("source", type=Path, help="原实例或备份目录")
    parser.add_argument("target", type=Path, help="尚未存在的本机目标目录")
    args = parser.parse_args()
    try:
        result = (save if args.operation == "save" else restore)(args.source, args.target)
    except (InstanceError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")
    print(result)


if __name__ == "__main__":
    main()
