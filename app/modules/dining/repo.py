"""Manual restaurant and visit records in the currently selected LIFE-OS space."""

from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timezone

from app import db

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


def list_restaurants() -> list[dict]:
    return _rows(_SELECT_R + " ORDER BY r.updated_at DESC, r.id DESC")
