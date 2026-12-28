"""L8: who can open an encrypted instance.

The database is encrypted with a random data key. That key is never written down. keys.json holds it only in locked
boxes, one for each secret that may open it: the owner's password, the recovery key, and before there is an owner the
one-time setup key. The setup key only ever opens an empty database: making the owner changes the data key. Without one of these secrets nobody can read the database, and that includes LIFE-OS itself.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
from base64 import b32encode, b64decode, b64encode
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Lock, RLock

from app import db
from app.engine import sqlite3

KEY_FILE = "keys.json"
NEW_KEY_FILE = "keys.json.new"      # left behind only by a crash while saving
LOCK_FILE = "in-use.lock"
VERSION = 1
COST = {"n": 2 ** 17, "r": 8, "p": 1}  # scrypt: 128 MB and a fraction of a second for every guess

DAMAGED = "钥匙文件 keys.json 缺失、已损坏，或来自更新的版本。没有它，数据库打不开。请用备份恢复。"
APART = "数据库和钥匙文件 keys.json 不是同一份。请用备份恢复。"
RUNNING = "LIFE-OS 正在使用这份数据。请先停止它，再试一次。"
CHANGED = "钥匙文件刚刚被改动过。请再试一次。"
_one_at_a_time = Lock()
changing = RLock()  # Held from reading the key file to writing it back, so that no older box replaces a newer one.


class VaultError(ValueError):
    """The key file is missing or damaged."""


@contextmanager
def hold(folder: Path):
    """Keep every other process that changes keys out of this instance: one server, or one command, at a time.

    `changing` only works inside one process. The system releases this lock when the process ends, however it ends.
    """
    fd = os.open(folder / LOCK_FILE, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError) as error:
            raise VaultError(RUNNING) from error
        yield
    finally:
        os.close(fd)


def _stretch(secret: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _one_at_a_time:  # Many wrong passwords at once must not take all the memory of a small computer.
        return hashlib.scrypt(secret.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)


def _cipher(key: bytes):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(key)


def lock(data_key: bytes, slot: str, secret: str) -> dict:
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    box = _cipher(_stretch(secret, salt, **COST)).encrypt(nonce, data_key, slot.encode("ascii"))
    return {**COST, "salt": b64encode(salt).decode(), "nonce": b64encode(nonce).decode(), "box": b64encode(box).decode()}


def open_box(boxes: dict, slot: str, secret: str) -> bytes | None:
    """The data key, or None when this secret does not open this box."""
    from cryptography.exceptions import InvalidTag
    box = boxes.get(slot)
    if box is None:
        return None
    if slot == "recovery":
        secret = tidy(secret)
    try:
        key = _stretch(secret, b64decode(box["salt"]), box["n"], box["r"], box["p"])
        return _cipher(key).decrypt(b64decode(box["nonce"]), b64decode(box["box"]), slot.encode("ascii"))
    except InvalidTag:
        return None


def _box_fits(box: dict) -> bool:
    # The numbers come from a file, so they may not ask for endless memory or for next to no work.
    return (all(type(box[name]) is int and box[name] == value for name, value in COST.items())
            and [len(b64decode(box[part], validate=True)) for part in ("salt", "nonce", "box")] == [16, 12, 48])


def _check(keys: dict) -> None:
    """Refuse a key file that is damaged, or that would leave nobody a way in."""
    owner = {"password", "recovery"}
    try:
        fits = (keys["version"] == VERSION and isinstance(keys["identifier"], str) and len(keys["identifier"]) == 24
                and set(keys["identifier"]) <= set("0123456789abcdef") and type(keys["format"]) is int and type(keys["confirmed"]) is bool
                and set(keys["boxes"]) in ({"setup"}, owner) and ("next" not in keys or set(keys["next"]) == owner)
                and all(_box_fits(box) for box in (*keys["boxes"].values(), *keys.get("next", {}).values())))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise VaultError(DAMAGED) from error
    if not fits:
        raise VaultError(DAMAGED)


def read(folder: Path) -> dict:
    try:
        keys = json.loads((folder / KEY_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise VaultError(DAMAGED) from error
    _check(keys)
    return keys


def write(folder: Path, keys: dict) -> None:
    """Replace the key file in one step. After a crash there is the old one or the new one, never half of one."""
    _check(keys)
    (folder / NEW_KEY_FILE).unlink(missing_ok=True)
    fd = os.open(folder / NEW_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(keys, handle, indent=1)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(folder / NEW_KEY_FILE, folder / KEY_FILE)
    if os.name == "posix":  # The new name has to survive a power cut too, before anyone is shown a new key.
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def new_keys(format_number: int, boxes: dict, *, confirmed: bool = False) -> dict:
    """confirmed: the owner has said that they wrote the recovery key down."""
    return {"version": VERSION, "identifier": secrets.token_hex(12), "format": format_number, "confirmed": confirmed, "boxes": boxes}


def owner_boxes(data_key: bytes, password: str, recovery: str) -> dict:
    return {"password": lock(data_key, "password", password), "recovery": lock(data_key, "recovery", recovery)}


def update(folder: Path, old: dict, new: dict) -> None:
    """Write only when the file still says what the change was worked out from."""
    if read(folder) != old:
        raise VaultError(CHANGED)
    write(folder, new)


def confirm(folder: Path, recovery: str) -> bool:
    """The owner wrote this recovery key down. False when it does not open the box, because a newer one replaced it."""
    with changing:
        keys = read(folder)
        if open_box(keys["boxes"], "recovery", recovery) is None:
            return False
        if not keys["confirmed"]:
            update(folder, keys, {**keys, "confirmed": True})
        return True


def find(database: Path, secret: str, slots: tuple[str, ...], *, mode: str = "") -> tuple[bytes, dict] | None:
    """The key that opens this database, with the key file as it should be from now on. None: the secret is wrong.

    While the data key is being changed the file has two sets of boxes. After a crash only the database can tell which holds.
    """
    keys, matched = read(database.parent), False
    for boxes in (keys["boxes"], keys.get("next", {})):
        for slot in slots:
            key = open_box(boxes, slot, secret)
            if key is None:
                continue
            matched = True
            if opens(database, key, mode=mode):
                return key, {**{name: value for name, value in keys.items() if name != "next"}, "boxes": boxes}
    if matched and "next" not in keys:
        raise VaultError(APART)
    return None


def opens(database: Path, key: bytes, *, mode: str = "") -> bool:
    with closing(db.connect(database, mode=mode, key=key)) as conn:
        try:
            conn.execute("SELECT count(*) FROM sqlite_schema").fetchone()
            return True
        except sqlite3.OperationalError as error:
            if "readonly" in str(error):  # A stopped change has to be undone first, and only a sign-in may write.
                raise VaultError("上次更换钥匙停在一半。请先启动 LIFE-OS，用密码登录一次，再试。") from error
            raise
        except sqlite3.DatabaseError as error:
            if "not a database" in str(error):
                return False
            raise


def change_key(database: Path, key: bytes, keys: dict, new_key: bytes, boxes: dict) -> None:
    """Encrypt the whole database again, so that no older key, box or backup opens it any more.

    The new boxes are written beside the old ones first, and take their place last. SQLite changes the file as one
    transaction, so after a crash it is under the old key or the new one, and `find` sees which.
    """
    failure = None
    with closing(db.connect(database, key=key)) as conn:
        # Fails here, before anything has changed, when another program is using the database.
        if conn.execute("PRAGMA journal_mode = DELETE").fetchone()[0] != "delete":
            raise VaultError(RUNNING)
        write(database.parent, {**keys, "next": boxes})
        try:
            conn.execute(f"PRAGMA rekey = \"x'{new_key.hex()}'\"")
        except sqlite3.Error as error:
            failure = error
    if not opens(database, new_key):  # The database decides, whatever the command answered.
        raise VaultError("没能换成新的钥匙，数据没有改动，原来的密码仍然有效。请检查硬盘空间，再试一次。") from failure


def recovery_key() -> str:
    """160 random bits, in groups that can be copied by hand."""
    text = b32encode(secrets.token_bytes(20)).decode()
    return "-".join(text[at:at + 4] for at in range(0, 32, 4))


def tidy(typed: str) -> str:
    """Read a recovery key as it was meant: spaces, dashes and small letters do not matter, nor do 0, 1 and 8."""
    text = "".join(typed.split()).replace("-", "").replace("—", "").upper().translate(str.maketrans("018", "OIB"))
    return "-".join(text[at:at + 4] for at in range(0, len(text), 4))
