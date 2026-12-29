"""Inventory operations in the currently selected LIFE-OS space."""

from __future__ import annotations

import json
import re
import unicodedata
from contextlib import closing
from datetime import datetime, timezone

from app import db
from app.paging import like


def create_location(name: str) -> int:
    """Create a user-named storage location in the current space."""
    if not name.strip():
        raise ValueError("A storage location name is required.")
    with closing(db.get_connection()) as connection:
        with connection:
            cursor = connection.execute(
                "INSERT INTO cellar_locations (name, created_at) VALUES (?, ?)",
                (name.strip(), utc_now()),
            )
            return cursor.lastrowid


def rename_location(location_id: int, name: str) -> None:
    with closing(db.get_connection()) as connection, connection:
        db.update_row(connection, "cellar_locations", location_id, {"name": name})


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_token(value) -> str:
    """Lowercase, strip accents, collapse whitespace. NULL → ''."""
    if value is None:
        return ""
    s = unicodedata.normalize("NFKD", str(value))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower()
    s = re.sub(r"\s+", " ", s).strip()
    return s


def match_key(producer, name, vintage, age_statement, volume_ml) -> str:
    """Canonical identity for dedup. NULL-equivalent fields collapse to ''."""
    parts = [
        normalize_token(producer),
        normalize_token(name),
        normalize_token(vintage),
        normalize_token(age_statement),
        normalize_token(volume_ml),
    ]
    return "|".join(parts)


def _insert_log(conn, bottle_id, bottle_name, delta, reason, note=None) -> None:
    conn.execute(
        "INSERT INTO stock_log (bottle_id, bottle_name, delta, reason, at, note) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (bottle_id, bottle_name, delta, reason, utc_now(), note),
    )


def get_bottle(bottle_id: int) -> dict | None:
    conn = db.get_connection()
    try:
        row = conn.execute("SELECT * FROM bottles WHERE id = ?", (bottle_id,)).fetchone()
        return dict(row) if row is not None else None
    finally:
        conn.close()


class ClassificationConflict(ValueError):
    """A receipt must not silently replace a known classification."""


def add_or_merge(data: dict, reason: str = "add") -> tuple[dict | None, bool]:
    """Insert a new bottle, or merge qty into an existing match_key bottle.

    Returns (bottle_dict, merged_bool).
    """
    qty = int(data.get("qty") or 0)
    if qty < 0:
        qty = 0
    mk = match_key(
        data.get("producer"), data.get("name"),
        data.get("vintage"), data.get("age_statement"),
        data.get("volume_ml"),
    )
    now = utc_now()
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("A bottle name is required.")
    price = data.get("price_hkd")
    price_updated_at = now if price is not None else None
    location_id = int(data["location_id"])

    conn = db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        # the same wine merges only within the same location
        row = conn.execute(
            "SELECT id, qty, type, region, country, grape FROM bottles WHERE match_key = ? AND location_id = ?",
            (mk, location_id)
        ).fetchone()
        if row is not None:
            classification = []
            for field in ("type", "region", "country", "grape"):
                current, supplied = row[field], data.get(field)
                if current and supplied and normalize_token(current) != normalize_token(supplied):
                    raise ClassificationConflict(field)
                classification.append(current or supplied or None)
            new_qty = row["qty"] + qty
            conn.execute(
                "UPDATE bottles SET qty = ?, type = ?, region = ?, country = ?, grape = ?, updated_at = ? WHERE id = ?",
                (new_qty, *classification, now, row["id"]),
            )
            _insert_log(conn, row["id"], name, qty, reason)
            conn.execute("COMMIT")
            merged = True
            bottle_id = row["id"]
        else:
            cur = conn.execute(
                """INSERT INTO bottles
                   (name, producer, vintage, age_statement, type, abv, volume_ml,
                    region, country, grape, aroma_type, description, pairing,
                    drink_window, tags, info_source, price_hkd, price_note,
                    price_updated_at, qty, notes, match_key, photo, location_id,
                    scores, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    name, data.get("producer"), data.get("vintage"),
                    data.get("age_statement"), data.get("type"), data.get("abv"),
                    data.get("volume_ml"), data.get("region"), data.get("country"),
                    data.get("grape"), data.get("aroma_type"), data.get("description"),
                    data.get("pairing"), data.get("drink_window"), data.get("tags"),
                    data.get("info_source"), price, data.get("price_note"),
                    price_updated_at, qty, data.get("notes"), mk,
                    data.get("photo"), location_id, data.get("scores"), now, now,
                ),
            )
            bottle_id = cur.lastrowid
            _insert_log(conn, bottle_id, name, qty, reason)
            conn.execute("COMMIT")
            merged = False
        row = conn.execute(
            "SELECT * FROM bottles WHERE id = ?", (bottle_id,)
        ).fetchone()
        return dict(row) if row is not None else None, merged
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def change_qty(bottle_id: int, delta: int, reason: str) -> int | None:
    """Apply a +1/−1 style change, clamped at 0. Returns new qty or None."""
    conn = db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id, name, qty FROM bottles WHERE id = ?", (bottle_id,)
        ).fetchone()
        if row is None:
            conn.execute("COMMIT")
            return None
        new_qty = max(0, row["qty"] + delta)
        actual = new_qty - row["qty"]
        if actual != 0:
            conn.execute(
                "UPDATE bottles SET qty = ?, updated_at = ? WHERE id = ?",
                (new_qty, utc_now(), bottle_id),
            )
            _insert_log(conn, bottle_id, row["name"], actual, reason)
        conn.execute("COMMIT")
        return new_qty
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


class SameWine(ValueError):
    """Another record at that location already holds this wine."""


def edit_bottle(bottle_id: int, changes: dict) -> bool:
    """Change only the given fields. The count is changed with change_qty, so the log stays complete."""
    with closing(db.get_connection()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM bottles WHERE id = ?", (bottle_id,)).fetchone()
        if row is None:
            return False
        new, now = {**dict(row), **changes}, utc_now()
        values = {**changes, "updated_at": now}
        if changes.keys() & {"producer", "name", "vintage", "volume_ml", "location_id"}:
            values["match_key"] = match_key(
                new["producer"], new["name"], new["vintage"], new["age_statement"], new["volume_ml"])
            if connection.execute("SELECT 1 FROM bottles WHERE match_key = ? AND location_id = ? AND id <> ?",
                                  (values["match_key"], new["location_id"], bottle_id)).fetchone():
                raise SameWine
        if "price_hkd" in changes and changes["price_hkd"] != row["price_hkd"]:
            values["price_updated_at"] = now
        db.update_row(connection, "bottles", bottle_id, values)
        return True


def delete_bottle(bottle_id: int) -> bool:
    with closing(db.get_connection()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT name, qty FROM bottles WHERE id = ?", (bottle_id,)).fetchone()
        if row is None:
            return False
        if row["qty"]:
            _insert_log(connection, bottle_id, row["name"], -row["qty"], "delete")
        connection.execute("DELETE FROM bottles WHERE id = ?", (bottle_id,))
        return True


def inventory() -> tuple[list[dict], list[dict]]:
    with closing(db.get_connection()) as connection:
        locations = connection.execute("SELECT id, name FROM cellar_locations ORDER BY sort, name")
        bottles = connection.execute(
            "SELECT b.id, b.name, b.match_key, b.type, b.region, b.country, b.grape, b.producer, "
            "b.vintage, b.volume_ml, b.price_hkd, b.qty, l.id AS location_id, l.name AS location FROM bottles b "
            "JOIN cellar_locations l ON l.id = b.location_id ORDER BY l.sort, l.name, b.name, b.id"
        )
        return [dict(row) for row in locations], [dict(row) for row in bottles]


DIMENSIONS = ("type", "region", "country", "grape")
UNSORTED = "未分类"
_SEARCHED = ("b.name", "b.producer", "b.vintage", "b.type", "b.region", "b.country", "b.grape")
_ROWS = """b.id, b.name, b.match_key, b.type, b.region, b.country, b.grape, b.producer, b.vintage, b.volume_ml, b.price_hkd, b.qty,
    l.id AS location_id, l.name AS location"""


def _named(column: str) -> str:
    """A label for grouping. column is one of DIMENSIONS and never comes from outside."""
    if column not in DIMENSIONS:
        raise ValueError(column)
    return f"coalesce(nullif(b.{column}, ''), '{UNSORTED}')"


def _which(location_id: int | None, words: str) -> tuple[str, list]:
    tests, values = ["1"], []
    if location_id is not None:
        tests.append("b.location_id = ?")
        values.append(location_id)
    if words:
        tests.append("(" + " OR ".join(f"{column} LIKE ? ESCAPE '\\'" for column in _SEARCHED) + ")")
        values += [like(words)] * len(_SEARCHED)
    return " AND ".join(tests), values


def locations(conn) -> list[dict]:
    return [dict(row) for row in conn.execute("SELECT id, name FROM cellar_locations ORDER BY sort, name")]


def summary(conn, dimension: str, location_id: int | None, words: str) -> dict:
    """Everything the page says about all matching bottles, added up inside the database."""
    where, values = _which(location_id, words)
    records, kinds, qty, value = conn.execute(
        "SELECT count(*), count(DISTINCT match_key), coalesce(sum(qty), 0), "
        f"sum(qty * price_hkd) FILTER (WHERE qty > 0 AND price_hkd IS NOT NULL) FROM bottles b WHERE {where}", values).fetchone()

    def grouped(column: str) -> list[dict]:
        return [dict(row) for row in conn.execute(
            f"SELECT {_named(column)} AS label, count(*) AS records, count(DISTINCT match_key) AS kinds, sum(qty) AS qty "
            f"FROM bottles b WHERE {where} GROUP BY 1 ORDER BY qty DESC, label", values)]

    groups = grouped(dimension)
    return {"records": records, "kinds": kinds, "qty": qty, "value": value, "groups": groups,
            "types": groups if dimension == "type" else grouped("type")}


def bottles(conn, dimension: str, labels: list[str], location_id: int | None, words: str, *, each: int, offset: int = 0) -> dict[str, list[dict]]:
    """For every group its bottles in the order of the page, at most `each` of them, after the first `offset`."""
    where, values = _which(location_id, words)
    label, section = _named(dimension), "country" if dimension == "region" else "region"
    rows = conn.execute(f"""
        WITH placed AS (
            SELECT b.id, {label} AS label, row_number() OVER (
                PARTITION BY {label} ORDER BY coalesce(b.{section}, ''), l.sort, l.name, b.name, b.id) AS place
            FROM bottles b JOIN cellar_locations l ON l.id = b.location_id
            WHERE {where} AND {label} IN (SELECT value FROM json_each(?)))
        SELECT p.label, coalesce(b.{section}, '') AS section, {_ROWS}
        FROM placed p JOIN bottles b ON b.id = p.id JOIN cellar_locations l ON l.id = b.location_id
        WHERE p.place > ? AND p.place <= ? ORDER BY p.label, p.place""", (*values, json.dumps(labels), offset, offset + each))
    found: dict[str, list[dict]] = {name: [] for name in labels}
    for row in rows:
        found[row["label"]].append(dict(row))
    return found
