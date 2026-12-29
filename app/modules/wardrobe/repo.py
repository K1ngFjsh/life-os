"""Clothes and things to bring, as the owner records them."""
from __future__ import annotations

from contextlib import closing

from app import db
from app.modules.cellar.repo import utc_now

GARMENT_FIELDS = ("name", "category", "color", "warmth", "formality", "for_rain", "qty", "status", "place", "notes")
BELONGING_FIELDS = ("name", "kind", "expires_on", "every_trip", "notes")
_FIELDS = {"garments": GARMENT_FIELDS, "belongings": BELONGING_FIELDS}


def create(table: str, values: dict) -> int:
    """Store the given fields. The schema fills in what the owner left out."""
    data = {key: values[key] for key in _FIELDS[table] if key in values}
    now = utc_now()
    data.update(created_at=now, updated_at=now)
    with closing(db.get_connection()) as conn, conn:
        return conn.execute(f"INSERT INTO {table} ({', '.join(data)}) VALUES ({', '.join('?' * len(data))})",
                            tuple(data.values())).lastrowid


def edit(table: str, row_id: int, values: dict) -> None:
    data = {key: values[key] for key in _FIELDS[table] if key in values}
    data["updated_at"] = utc_now()
    with closing(db.get_connection()) as conn, conn:
        conn.execute(f"UPDATE {table} SET {', '.join(key + ' = ?' for key in data)} WHERE id = ?", (*data.values(), row_id))


def delete(table: str, row_id: int) -> None:
    with closing(db.get_connection()) as conn, conn:
        conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
