"""Clothes and things to bring, as the owner records them."""
from __future__ import annotations

import json
from contextlib import closing

from app import db
from app.modules.cellar.repo import utc_now
from app.paging import like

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


_ORDER = "ORDER BY (SELECT key FROM json_each(?) WHERE value = category), name COLLATE NOCASE, id"


def totals(conn) -> dict:
    """How many garments there are, how many pieces they make, and which kinds are in use."""
    rows = conn.execute("SELECT category, count(*) AS records, sum(qty) AS pieces FROM garments GROUP BY category").fetchall()
    return {"records": {row["category"]: row["records"] for row in rows}, "pieces": sum(row["pieces"] for row in rows),
            "belongings": conn.execute("SELECT count(*) FROM belongings").fetchone()[0]}


def _which(category: str, words: str) -> tuple[str, list]:
    pattern = like(words)
    return ("(?1 = '' OR category = ?1) AND (?2 = '%%' OR name LIKE ?2 ESCAPE '\\' OR color LIKE ?2 ESCAPE '\\' OR place LIKE ?2 ESCAPE '\\')",
            [category, pattern])


def count(conn, category: str, words: str) -> int:
    where, values = _which(category, words)
    return conn.execute(f"SELECT count(*) FROM garments WHERE {where}", values).fetchone()[0]


def garments(conn, category: str, words: str, order: list[str], limit: int, offset: int) -> list[dict]:
    """One part of the closet, with how often each garment was worn."""
    where, values = _which(category, words)
    rows = conn.execute(f"""
        SELECT *, (SELECT count(*) FROM worn WHERE garment_id = g.id) AS times, (SELECT max(day) FROM worn WHERE garment_id = g.id) AS last
        FROM (SELECT * FROM garments WHERE {where} {_ORDER.replace("?", "?3")} LIMIT ?4 OFFSET ?5) g {_ORDER.replace("?", "?3")}""",
        (*values, json.dumps(order), limit, offset))
    # The form fields compare with the options of catalog.json, which are text.
    return [{**dict(row), "warmth": row["warmth"] and str(row["warmth"]), "for_rain": bool(row["for_rain"])} for row in rows]


def belongings(conn, limit: int, offset: int) -> list[dict]:
    return [dict(row) for row in conn.execute(
        "SELECT * FROM belongings ORDER BY kind, name COLLATE NOCASE, id LIMIT ? OFFSET ?", (limit, offset))]


def to_tick(conn, day: str, since: str, words: str, order: list[str], most: int) -> list[dict]:
    """The garments offered for a day: those already ticked, then a search, or else what was worn most since a date.

    A closet with no more than `most` garments is offered whole.
    """
    ticked = [row[0] for row in conn.execute("SELECT garment_id FROM worn WHERE day = ?", (day,))]
    if words or conn.execute("SELECT count(*) FROM garments").fetchone()[0] <= most:
        where, values = _which("", words)
        more = conn.execute(f"SELECT id FROM garments WHERE {where} {_ORDER.replace('?', '?3')} LIMIT ?4", (*values, json.dumps(order), most))
    else:
        more = conn.execute("SELECT garment_id FROM worn WHERE day >= ? GROUP BY garment_id ORDER BY count(*) DESC, garment_id LIMIT ?", (since, most))
    chosen = sorted({*ticked, *(row[0] for row in more)})
    return [dict(row) for row in conn.execute(
        f"SELECT id, name, category FROM garments WHERE id IN (SELECT value FROM json_each(?)) {_ORDER}", (json.dumps(chosen), json.dumps(order)))]
