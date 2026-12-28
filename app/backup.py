"""Back up or restore a claimed private LIFE-OS instance using encrypted SQLite snapshots."""

from __future__ import annotations

import argparse
import os
import secrets
import sys
import tempfile
from contextlib import closing
from getpass import getpass
from pathlib import Path
from typing import NamedTuple

from app import db, vault
from app.engine import ENCRYPTS, sqlite3
from app.instance import (
    APP, APPLICATION_ID, AUTH_SCHEMA, FORMAT, FORMATS, MODULES, OLDER, SQLITE_FILE,
    InstanceError, _check_storage, local_path, module_schemas, upgrade,
)
from app.owner import hashed, is_owner

CACHE_KB = 256 * 1024  # memory for a copy; without it a large one takes many times as long
ARCHIVE = "snapshot"


def _source_database(root: Path, restore: bool) -> Path:
    folder = root / (ARCHIVE if restore else "instance")
    if not root.is_dir() or set(root.iterdir()) != {folder}:
        raise InstanceError("请选择 LIFE-OS 专属备份目录。" if restore else "请选择已有的 LIFE-OS 私人实例目录。")
    _check_storage(folder)
    database = folder / SQLITE_FILE
    if not database.is_file() or (restore and set(folder.iterdir()) - {folder / vault.KEY_FILE} != {database}):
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
    _check_owner(conn)
    if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise InstanceError("SQLite 数据库未通过完整性检查。")
    if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise InstanceError("数据库包含无效的外键。")


def _check_owner(conn: sqlite3.Connection) -> None:
    claimed = conn.execute(
        "SELECT 1 FROM instance_info i JOIN instance_owner o ON i.id=o.id "
        "WHERE i.id=1 AND i.mode='private' AND i.claim_digest IS NULL"
    ).fetchone()
    if claimed is None:
        raise InstanceError("只能备份和恢复已经认领的私人实例。")


def _data_key(folder: Path, secret: str) -> tuple[bytes, dict]:
    keys = vault.read(folder)
    for slot in ("password", "recovery"):
        if key := vault.open_box(keys, slot, secret):
            return key, keys
    if "password" not in keys["boxes"]:
        raise InstanceError("只能备份和恢复已经认领的私人实例。")
    raise InstanceError("密码或恢复钥匙不对。")


def _write_quickly(conn: sqlite3.Connection, name: str) -> None:
    """For a new file that nobody uses yet. If the computer stops now the copy is thrown away, so it needs no journal."""
    for setting in (f"cache_size = {-CACHE_KB}", "journal_mode = OFF", "synchronous = OFF"):
        conn.execute(f"PRAGMA {name}.{setting}")


def _copy_encrypted(database: Path, output: Path, key: bytes | None, new_key: bytes, live: bool) -> None:
    """Write an encrypted copy. SQLite itself takes the snapshot, so a running LIFE-OS may keep writing."""
    # A live database must see committed WAL pages. An archive is a closed single file.
    with closing(db.connect(database, mode="ro" if live else "ro&immutable=1", key=key)) as source:
        if key is not None:
            with closing(db.connect(output, key=new_key)) as dest:
                _write_quickly(dest, "main")
                source.backup(dest, pages=4096)
            return
        # Data from before encryption is written page by page into the encrypted file and never as a plain copy.
        source.execute(f"ATTACH DATABASE ? AS safe KEY \"x'{new_key.hex()}'\"", (output.as_uri(),))
        _write_quickly(source, "safe")
        source.execute("BEGIN")
        numbers = {name: source.execute(f"PRAGMA main.{name}").fetchone()[0] for name in ("application_id", "user_version")}
        source.execute("SELECT sqlcipher_export('safe')")
        for name, number in numbers.items():
            source.execute(f"PRAGMA safe.{name} = {number}")
        source.execute("COMMIT")
        source.execute("DETACH DATABASE safe")


def _snapshot(database: Path, stage: Path, restore: bool, secret: str) -> str | None:
    """Write the encrypted copy and its key file. Returns the recovery key when the copy got its first one."""
    output, recovery = stage / SQLITE_FILE, None
    os.close(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    if (database.parent / vault.KEY_FILE).exists():
        key, keys = _data_key(database.parent, secret)
        new_key, boxes = key, {slot: keys["boxes"][slot] for slot in ("password", "recovery") if slot in keys["boxes"]}
    else:
        with closing(db.connect(database, mode="ro&immutable=1" if restore else "ro")) as conn:
            _check_owner(conn)
            if not is_owner(conn, None, secret):
                raise InstanceError("密码不对。")
        key, new_key, recovery = None, secrets.token_bytes(32), vault.recovery_key()
        boxes = {"password": vault.lock(new_key, "password", secret), "recovery": vault.lock(new_key, "recovery", recovery)}
    _copy_encrypted(database, output, key, new_key, live=not restore)
    with closing(db.connect(output, key=new_key)) as dest:
        dest.execute("PRAGMA trusted_schema=OFF")
        dest.execute("PRAGMA journal_mode=DELETE")
        dest.execute(f"PRAGMA cache_size = {-CACHE_KB}")
        _check_snapshot(dest)
        # A backup keeps the format it came from. Only the restored copy is upgraded.
        if restore:
            upgrade(dest)
        dest.execute("PRAGMA secure_delete=ON")
        version = dest.execute("PRAGMA user_version").fetchone()[0]
        copy = vault.new_keys(version, boxes)
        with dest:
            dest.execute("DELETE FROM instance_sessions")
            # A key revoked after the backup must not come back to life.
            if version >= 2:
                dest.execute("DELETE FROM access_grants")
                dest.execute("DELETE FROM access_keys")
            # Nor may a phone that was signed out.
            if version >= 3:
                dest.execute("DELETE FROM phone_sessions")
            dest.execute("UPDATE instance_info SET identifier=?, csrf_key=?, claim_digest=NULL WHERE id=1",
                         (copy["identifier"], secrets.token_bytes(32)))
        # Remove free pages that may still hold data previously deleted in the source.
        dest.execute("VACUUM")
        _check_snapshot(dest)
    vault.write(stage, copy)
    return recovery


class Copy(NamedTuple):
    path: Path
    recovery: str | None  # only for data that was not encrypted before


def _copy(source_dir: str | Path, new_dir: str | Path, secret: str, *, restore: bool) -> Copy:
    if not ENCRYPTS:
        raise InstanceError("缺少加密用的组件 sqlcipher3。请用 uv run --locked 运行这条命令。")
    source = local_path(source_dir)
    database = _source_database(source, restore)
    target = _destination(source, new_dir)
    target.mkdir(mode=0o700)
    try:
        with tempfile.TemporaryDirectory(prefix=".preparing-", dir=target) as scratch:
            stage = Path(scratch)
            try:
                recovery = _snapshot(database, stage, restore, secret)
            except vault.VaultError as error:
                raise InstanceError(str(error)) from error
            if set(stage.iterdir()) != {stage / SQLITE_FILE, stage / vault.KEY_FILE} or set(target.iterdir()) != {stage}:
                raise InstanceError("目标目录在准备期间发生了变化。")
            stage.rename(target / ("instance" if restore else ARCHIVE))
    except BaseException:
        # Remove only the empty reservation we made. Preserve any unrelated files.
        try:
            target.rmdir()
        except OSError:
            pass
        raise
    return Copy(target, recovery)


def save(source_dir: str | Path, new_backup_dir: str | Path, secret: str) -> Copy:
    """Back up with the owner's password, or with the recovery key."""
    return _copy(source_dir, new_backup_dir, secret, restore=False)


def restore(backup_dir: str | Path, new_instance_dir: str | Path, secret: str) -> Copy:
    return _copy(backup_dir, new_instance_dir, secret, restore=True)


def _secret_from_keyboard(question: str) -> str:
    # Never an argument: other programs can see those, and the shell keeps them.
    return getpass(question) if sys.stdin.isatty() else sys.stdin.readline().rstrip("\r\n")


def renew(directory: str | Path, secret: str, password: str | None) -> str | None:
    """With a password: replace a forgotten one, opened by the recovery key. Without: replace the recovery key."""
    root = local_path(directory)
    folder = _source_database(root, False).parent
    if not (folder / vault.KEY_FILE).exists():
        raise InstanceError("这份数据还没有加密。请先备份，再恢复到新目录。")
    try:
        key, keys = _data_key(folder, secret)
    except vault.VaultError as error:
        raise InstanceError(str(error)) from error
    if keys["format"] != FORMAT:
        raise InstanceError(OLDER)
    if password is None:
        recovery = vault.recovery_key()
        vault.write(folder, {**keys, "boxes": {**keys["boxes"], "recovery": vault.lock(key, "recovery", recovery)}})
        return recovery
    if not 12 <= len(password) <= 1024:
        raise InstanceError("密码要有 12 至 1024 个字符。")
    # If this stops halfway, running it again with the recovery key finishes it.
    vault.write(folder, {**keys, "boxes": {**keys["boxes"], "password": vault.lock(key, "password", password)}})
    with closing(db.connect(folder / SQLITE_FILE, key=key)) as conn, conn:
        conn.execute("UPDATE instance_owner SET salt=?, iterations=?, password_hash=? WHERE id=1", hashed(password))
        conn.execute("DELETE FROM instance_sessions")
        conn.execute("DELETE FROM phone_sessions")
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="备份或恢复已认领的 LIFE-OS 私人实例，或更换打开它的密码和恢复钥匙。")
    commands = parser.add_subparsers(dest="operation", required=True)
    for name, words in (("save", "备份到新目录"), ("restore", "从备份恢复到新目录，旧数据会同时升级并加密")):
        command = commands.add_parser(name, help=words)
        command.add_argument("source", type=Path, help="原实例或备份目录")
        command.add_argument("target", type=Path, help="尚未存在的本机目标目录")
    commands.add_parser("new-password", help="忘记密码时，用恢复钥匙设一个新的").add_argument("source", type=Path, help="实例目录")
    commands.add_parser("new-recovery-key", help="换一把恢复钥匙，旧的作废").add_argument("source", type=Path, help="实例目录")
    args = parser.parse_args()
    try:
        if args.operation in ("save", "restore"):
            result = (save if args.operation == "save" else restore)(args.source, args.target, _secret_from_keyboard("密码或恢复钥匙："))
            print(result.path)
            recovery = result.recovery
        else:
            forgotten = args.operation == "new-password"
            secret = _secret_from_keyboard("恢复钥匙：" if forgotten else "密码：")
            recovery = renew(args.source, secret, _secret_from_keyboard("新密码（至少 12 个字符）：") if forgotten else None)
            print("已换好。" + ("所有浏览器和手机都要重新登录。" if forgotten else "旧的恢复钥匙对以前的备份仍然有效。"))
    except (InstanceError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")
    if recovery:
        print(f"恢复钥匙：{recovery}\n忘记密码时只有它能打开数据。请抄下来，不要放在这台电脑的文件里。它不会再显示。")


if __name__ == "__main__":
    main()
