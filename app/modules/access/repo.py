"""Keys for AI assistants (read, and suggest when allowed) and for devices (add only), granted module by module."""
from __future__ import annotations

import hashlib
import secrets
from contextlib import closing
from datetime import datetime, timezone

from app import db
from app.engine import sqlite3

HEALTH = "training"
READABLE = ("cellar", "dining", "travel", "remind", "cards", "signals", "news", "approvals", "pending", "training",
            "wardrobe", "places", "people")
WRITABLE = ("approvals", "pending", "training")
SUGGEST = "suggest"  # not a module: an AI may leave a packing list for the owner to decide on
PREFIX = {"reader": "lifeos_ai_", "writer": "lifeos_dev_"}


class AccessError(ValueError):
    """The requested key or permission change is not allowed."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue(name: str, kind: str) -> str:
    """Create a key with no permissions and return it. It cannot be shown again."""
    name = name.strip()
    if kind not in PREFIX:
        raise AccessError("请选择钥匙的用途。")
    if not 1 <= len(name) <= 60 or name == "manual":
        raise AccessError("请填写 1 至 60 个字符的名称。")
    token = PREFIX[kind] + secrets.token_urlsafe(32)
    try:
        with closing(db.get_connection()) as conn, conn:
            conn.execute("INSERT INTO access_keys (name, kind, digest, created_at) VALUES (?, ?, ?, ?)",
                         (name, kind, _digest(token), _now()))
    except sqlite3.IntegrityError as error:
        raise AccessError("已有同名的钥匙。请换一个名称，或先收回旧的。") from error
    return token


def revoke(key_id: int) -> bool:
    with closing(db.get_connection()) as conn, conn:
        return conn.execute("DELETE FROM access_keys WHERE id = ?", (key_id,)).rowcount == 1


def set_modules(key_id: int, modules: set[str], *, health_confirmed: bool = False) -> None:
    """Replace a key's permissions. An AI may read health data only after a separate confirmation."""
    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        key = conn.execute("SELECT kind FROM access_keys WHERE id = ?", (key_id,)).fetchone()
        if key is None:
            raise AccessError("这把钥匙已经收回。")
        if not modules <= set((*READABLE, SUGGEST) if key["kind"] == "reader" else WRITABLE):
            raise AccessError("含有不能授权的模块。")
        if key["kind"] == "reader" and HEALTH in modules and not health_confirmed:
            raise AccessError("训练属于健康数据，需要单独勾选确认。")
        conn.execute("DELETE FROM access_grants WHERE key_id = ? AND module NOT IN (SELECT value FROM json_each(?))",
                     (key_id, "[" + ",".join(f'"{name}"' for name in modules) + "]"))
        conn.executemany("INSERT INTO access_grants VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                         [(key_id, name, _now()) for name in modules])


def listing() -> list[dict]:
    with closing(db.get_connection()) as conn:
        keys = [dict(row) for row in conn.execute("SELECT * FROM access_keys ORDER BY kind, id")]
        for key in keys:
            del key["digest"]
            key["modules"] = {row[0] for row in conn.execute(
                "SELECT module FROM access_grants WHERE key_id = ?", (key["id"],))}
    return keys


def authenticate(token: str, kind: str) -> dict | None:
    """Look a key up on every request, so revoking takes effect at once."""
    if not token.startswith(PREFIX[kind]) or len(token) > 200:
        return None
    with closing(db.get_connection()) as conn, conn:
        row = conn.execute("SELECT id, name FROM access_keys WHERE digest = ? AND kind = ?",
                           (_digest(token), kind)).fetchone()
        if row is None:
            return None
        conn.execute("UPDATE access_keys SET last_used_at = ? WHERE id = ?", (_now(), row["id"]))
        return dict(row)


def granted(conn: sqlite3.Connection, key_id: int) -> set[str]:
    return {row[0] for row in conn.execute("SELECT module FROM access_grants WHERE key_id = ?", (key_id,))}


def allowed(key_id: int, module: str) -> bool:
    with closing(db.get_connection()) as conn:
        return module in granted(conn, key_id)
