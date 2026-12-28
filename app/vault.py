"""L8: who can open an encrypted instance.

The database is encrypted with a random data key. That key is never written down. keys.json holds it only in locked
boxes, one for each secret that may open it: the owner's password, the recovery key, and before there is an owner the
one-time setup key. Without one of these secrets nobody can read the database, and that includes LIFE-OS itself.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
from base64 import b32encode, b64decode, b64encode
from pathlib import Path

KEY_FILE = "keys.json"
NEW_KEY_FILE = "keys.json.new"      # left behind only by a crash while saving
VERSION = 1
COST = {"n": 2 ** 17, "r": 8, "p": 1}  # scrypt: 128 MB and a fraction of a second for every guess


class VaultError(ValueError):
    """The key file is missing or damaged."""


def _stretch(secret: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(secret.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)


def _cipher(key: bytes):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(key)


def lock(data_key: bytes, slot: str, secret: str) -> dict:
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    box = _cipher(_stretch(secret, salt, **COST)).encrypt(nonce, data_key, slot.encode("ascii"))
    return {**COST, "salt": b64encode(salt).decode(), "nonce": b64encode(nonce).decode(), "box": b64encode(box).decode()}


def open_box(keys: dict, slot: str, secret: str) -> bytes | None:
    """The data key, or None when this secret does not open this box."""
    from cryptography.exceptions import InvalidTag
    box = keys["boxes"].get(slot)
    if box is None:
        return None
    if slot == "recovery":
        secret = tidy(secret)
    try:
        key = _stretch(secret, b64decode(box["salt"]), box["n"], box["r"], box["p"])
        return _cipher(key).decrypt(b64decode(box["nonce"]), b64decode(box["box"]), slot.encode("ascii"))
    except InvalidTag:
        return None


def read(folder: Path) -> dict:
    try:
        keys = json.loads((folder / KEY_FILE).read_text(encoding="utf-8"))
        boxes = keys["boxes"]
        fits = (keys["version"] == VERSION and isinstance(keys["identifier"], str) and len(keys["identifier"]) == 24
                and set(keys["identifier"]) <= set("0123456789abcdef") and type(keys["format"]) is int
                and boxes and set(boxes) <= {"setup", "password", "recovery"}
                # The numbers come from a file, so they may not ask for endless memory or for next to no work.
                and all((box["n"], box["r"], box["p"]) == tuple(COST.values()) for box in boxes.values()))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise VaultError("钥匙文件 keys.json 缺失或已损坏。没有它，数据库打不开。请用备份恢复。") from error
    if not fits:
        raise VaultError("钥匙文件 keys.json 已损坏，或来自更新的版本。")
    return keys


def write(folder: Path, keys: dict) -> None:
    """Replace the key file in one step. After a crash there is the old one or the new one, never half of one."""
    fd = os.open(folder / NEW_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(keys, handle, indent=1)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(folder / NEW_KEY_FILE, folder / KEY_FILE)


def new_keys(format_number: int, boxes: dict) -> dict:
    return {"version": VERSION, "identifier": secrets.token_hex(12), "format": format_number, "boxes": boxes}


def recovery_key() -> str:
    """160 random bits, in groups that can be copied by hand."""
    text = b32encode(secrets.token_bytes(20)).decode()
    return "-".join(text[at:at + 4] for at in range(0, 32, 4))


def tidy(typed: str) -> str:
    """Read a recovery key as it was meant: spaces, dashes and small letters do not matter, nor do 0, 1 and 8."""
    text = "".join(typed.split()).replace("-", "").replace("—", "").upper().translate(str.maketrans("018", "OIB"))
    return "-".join(text[at:at + 4] for at in range(0, len(text), 4))
