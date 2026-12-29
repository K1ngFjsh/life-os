"""The owner's password as it is stored inside the database. The boxes in keys.json are a separate lock, see vault.py."""
from __future__ import annotations

import hashlib
import hmac
import secrets

ITERATIONS = 600_000


def _password(password: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


def hashed(password: str) -> tuple[bytes, int, bytes]:
    salt = secrets.token_bytes(16)
    return salt, ITERATIONS, _password(password, salt, ITERATIONS)


def is_named(conn, username: str) -> bool:
    row = conn.execute("SELECT username FROM instance_owner WHERE id=1").fetchone()
    return row is not None and hmac.compare_digest(username.strip().encode("utf-8"), row[0].encode("utf-8"))


def is_owner(conn, username: str | None, password: str) -> bool:
    """Check the password, and the name too when one is given."""
    row = conn.execute("SELECT salt, iterations, password_hash FROM instance_owner WHERE id=1").fetchone()
    if row is None:
        return False
    match = hmac.compare_digest(_password(password, row[0], row[1]), row[2])
    return match and (username is None or is_named(conn, username))


def set_password(conn, password: str) -> None:
    """Every browser and phone has to sign in again."""
    conn.execute("UPDATE instance_owner SET salt=?, iterations=?, password_hash=? WHERE id=1", hashed(password))
    conn.execute("DELETE FROM instance_sessions")
    conn.execute("DELETE FROM phone_sessions")
