"""Manual restaurant and visit records in the currently selected LIFE-OS space."""

from __future__ import annotations

import re
import unicodedata
from contextlib import closing
from datetime import date, datetime, timezone

from app import db, places
from app.paging import like

NO_COUNTRY = "ZZ"  # ISO 3166 leaves this code free for "unknown"
STATUSES = ("wish", "visited", "closed", "guide")

RESTAURANT_FIELDS = (
    "name", "name_local", "city_id", "address", "lat", "lng", "website", "google_place_id",
    "cuisine", "price_band", "description", "tags", "info_source", "booking_platform",
    "booking_url", "booking_url_source", "booking_lead_note", "booking_rules", "kind",
)
VISIT_FIELDS = (
    "date", "meal", "rating", "companions", "occasion", "dishes", "notes",
    "spend_amount", "spend_ccy", "pax", "revisit",
)

_SELECT_R = (
    "SELECT r.*, c.name_zh AS city_zh, c.name_en AS city_en, c.country_iso2 AS country_iso2,"
    " c.lat AS city_lat, c.lng AS city_lng,"
    " (SELECT COUNT(*) FROM visits v WHERE v.restaurant_id = r.id) + r.prior_visits AS visit_count,"
    " (SELECT MAX(v.date) FROM visits v WHERE v.restaurant_id = r.id) AS last_visit,"
    " (SELECT v.rating FROM visits v WHERE v.restaurant_id = r.id AND v.rating IS NOT NULL"
    "    ORDER BY v.date DESC, v.id DESC LIMIT 1) AS last_rating"
    " FROM restaurants r LEFT JOIN cities c ON c.id = r.city_id"
)


_MICHELIN = re.compile("michelin|米其林", re.I)
_STARS = {"三": "3", "three": "3", "二": "2", "两": "2", "two": "2", "一": "1", "one": "1"}
_AWARDS = {"3": "3 stars", "2": "2 stars", "1": "1 star", "bib": "Bib Gourmand", "selected": "Selected"}


def michelin_of(awards: list[dict]) -> str | None:
    """Read what the Michelin guide says from the awards, newest year first. The phone app reads them the same way."""
    award = next((award for award in awards if _MICHELIN.search(award["guide"])), None)
    if award is None:
        return None
    text = str(award["value"] or "").lower()
    if re.search("bib|必比登", text):
        return "bib"
    drawn = re.search(r"★+|\*+", text)
    said = re.search(r"(?<!\d)[1-3](?!\d)", text) or re.search("三|three|二|两|two|一|one", text)
    stars = str(len(drawn[0])) if drawn else _STARS.get(said[0], said[0]) if said else ""
    return stars if stars in {"1", "2", "3"} else "selected"


def set_michelin(rid: int, value: str | None) -> None:
    """Replace what is written down about Michelin. Other guides stay."""
    with closing(db.get_connection()) as conn, conn:
        old = [row["id"] for row in conn.execute("SELECT id, guide FROM guide_awards WHERE restaurant_id = ?", (rid,))
               if _MICHELIN.search(row["guide"])]
        conn.executemany("DELETE FROM guide_awards WHERE id = ?", [(award,) for award in old])
        if value:
            conn.execute("INSERT INTO guide_awards (restaurant_id, guide, value) VALUES (?, 'Michelin', ?)",
                         (rid, _AWARDS[value]))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rows(sql: str, args=()) -> list[dict]:
    conn = db.get_connection()
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def create_restaurant(data: dict) -> dict:
    fields = {k: data.get(k) for k in RESTAURANT_FIELDS if data.get(k) not in (None, "")}
    if not fields.get("name"):
        raise ValueError("name is required")
    now = utc_now()
    status = data.get("status") if data.get("status") in STATUSES else "wish"
    cols = [*fields, "status", "created_at", "updated_at"]
    conn = db.get_connection()
    try:
        with conn:
            cur = conn.execute(
                f"INSERT INTO restaurants ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                (*fields.values(), status, now, now),
            )
            rid = cur.lastrowid
    finally:
        conn.close()
    return get_restaurant(rid)


def get_restaurant(rid: int) -> dict | None:
    rows = _rows(_SELECT_R + " WHERE r.id = ?", (rid,))
    return rows[0] if rows else None


def add_visit(rid: int, data: dict) -> int:
    """Record a visit and mark a wishlist or guide restaurant as visited."""
    fields = {k: data.get(k) for k in VISIT_FIELDS if data.get(k) not in (None, "")}
    fields.setdefault("date", date.today().isoformat())
    cols = ["restaurant_id", *fields, "created_at"]
    conn = db.get_connection()
    try:
        with conn:
            cur = conn.execute(
                f"INSERT INTO visits ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                (rid, *fields.values(), utc_now()),
            )
            conn.execute("UPDATE restaurants SET status = 'visited', updated_at = ?"
                         " WHERE id = ? AND status IN ('wish', 'guide')", (utc_now(), rid))
            return cur.lastrowid
    finally:
        conn.close()


def city_id(name: str) -> int:
    """The city a person wrote without its country. One already on record keeps its spelling, a trip's first."""
    found = places.anywhere(name)
    wanted = {places.plain(name), *map(places.plain, found[1] if found else ())}
    text = " ".join(unicodedata.normalize("NFKC", name).split())
    with closing(db.get_connection()) as conn, conn:
        used = conn.execute(
            "SELECT c.id, c.name_zh, c.name_en FROM trip_stops s JOIN cities c ON c.id = s.city_id ORDER BY s.trip_id, s.sort, s.id").fetchall()
        used += conn.execute("SELECT c.id, c.name_zh, c.name_en FROM restaurants r JOIN cities c ON c.id = r.city_id ORDER BY r.id").fetchall()
        for row in used:
            if places.plain(row["name_zh"] or row["name_en"]) in wanted:
                return row["id"]
        country, zh, en = (found[0], *found[1][:2]) if found else (NO_COUNTRY, None, text)
        row = conn.execute("SELECT id FROM cities WHERE name_en = ? AND name_zh IS ? AND country_iso2 = ? ORDER BY id", (en, zh, country)).fetchone()
        if row:
            return row["id"]
        conn.execute("INSERT INTO countries (iso2, name_zh, name_en, continent) VALUES (?, ?, ?, '') ON CONFLICT(iso2) DO NOTHING",
                     (country, *(("未填国家", "No country given") if country == NO_COUNTRY else (country, country))))
        # A city of this name that was stored without its Chinese name is the same one.
        conn.execute("INSERT INTO cities (name_zh, name_en, country_iso2) VALUES (?, ?, ?) "
                     "ON CONFLICT(name_en, country_iso2, admin1) DO UPDATE SET name_zh = excluded.name_zh", (zh, en, country))
        return conn.execute("SELECT id FROM cities WHERE name_en = ? AND country_iso2 = ? AND admin1 = ''", (en, country)).fetchone()["id"]


def edit_restaurant(rid: int, changes: dict) -> None:
    with closing(db.get_connection()) as conn, conn:
        db.update_row(conn, "restaurants", rid, {**changes, "updated_at": utc_now()})


def delete_restaurant(rid: int) -> None:
    """Delete a restaurant. The schema removes its visits and awards with it."""
    with closing(db.get_connection()) as conn, conn:
        conn.execute("DELETE FROM restaurants WHERE id = ?", (rid,))


def _touch(conn, visit_id: int) -> None:
    conn.execute("UPDATE restaurants SET updated_at = ? WHERE id = (SELECT restaurant_id FROM visits WHERE id = ?)",
                 (utc_now(), visit_id))


def edit_visit(visit_id: int, changes: dict) -> None:
    with closing(db.get_connection()) as conn, conn:
        db.update_row(conn, "visits", visit_id, changes)
        _touch(conn, visit_id)


def delete_visit(visit_id: int) -> None:
    with closing(db.get_connection()) as conn, conn:
        _touch(conn, visit_id)
        conn.execute("DELETE FROM visits WHERE id = ?", (visit_id,))


_SEARCHED = ("r.name", "r.name_local", "r.cuisine", "r.address", "c.name_zh", "c.name_en")


def counts(conn) -> tuple[int, int]:
    """Restaurants, and visits to them, the ones from before LIFE-OS included."""
    total, before = conn.execute("SELECT count(*), coalesce(sum(prior_visits), 0) FROM restaurants").fetchone()
    return total, before + conn.execute("SELECT count(*) FROM visits").fetchone()[0]


def _which(status: str, words: str) -> tuple[str, list]:
    tests, values = ["1"], []
    if status:
        tests.append("r.status = ?")
        values.append(status)
    if words:
        tests.append("(" + " OR ".join(f"{column} LIKE ? ESCAPE '\\'" for column in _SEARCHED) + ")")
        values += [like(words)] * len(_SEARCHED)
    return " AND ".join(tests), values


def count(conn, status: str, words: str) -> int:
    where, values = _which(status, words)
    joined = " LEFT JOIN cities c ON c.id = r.city_id" if words else ""
    return conn.execute(f"SELECT count(*) FROM restaurants r{joined} WHERE {where}", values).fetchone()[0]


def restaurants(conn, status: str, words: str, limit: int, offset: int) -> list[dict]:
    """The latest changed first. The visits are counted only for the restaurants of this part."""
    where, values = _which(status, words)
    joined = " LEFT JOIN cities c ON c.id = r.city_id" if words else ""
    order = "ORDER BY r.updated_at DESC, r.id DESC"
    return [dict(row) for row in conn.execute(
        f"{_SELECT_R} WHERE r.id IN (SELECT r.id FROM restaurants r{joined} WHERE {where} {order} LIMIT ? OFFSET ?) {order}",
        (*values, limit, offset))]
