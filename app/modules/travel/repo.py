"""Local trip itineraries and their derived visited places."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timezone

from app import db, places

TRIP_FIELDS = ("title", "start_date", "end_date", "purpose", "companions", "notes", "cover_photo")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rows(sql: str, args=()) -> list[dict]:
    conn = db.get_connection()
    try:
        return [dict(r) for r in conn.execute(sql, args)]
    finally:
        conn.close()


def _one(sql: str, args=()) -> dict | None:
    rows = _rows(sql, args)
    return rows[0] if rows else None


def stops(trip_id: int) -> list[dict]:
    return _rows(
        "SELECT s.*, c.name_zh, c.name_en, c.country_iso2, c.lat, c.lng, k.name_zh AS country_zh,"
        " k.name_en AS country_en, k.continent FROM trip_stops s JOIN cities c ON c.id = s.city_id"
        " JOIN countries k ON k.iso2 = c.country_iso2 WHERE s.trip_id = ? ORDER BY s.sort, s.id",
        (trip_id,))


def _with_stops(t: dict) -> dict:
    t["stops"] = stops(t["id"])
    t["days"] = (date.fromisoformat(t["end_date"]) - date.fromisoformat(t["start_date"])).days + 1
    return t


def get_trip(trip_id: int) -> dict | None:
    t = _one("SELECT * FROM trips WHERE id = ?", (trip_id,))
    return _with_stops(t) if t else None


def create_trip(data: dict) -> int:
    values = dict(data)
    values.setdefault("purpose", "leisure")
    sql = (f"INSERT INTO trips ({', '.join(TRIP_FIELDS)}, created_at) "
           f"VALUES ({', '.join('?' for _ in TRIP_FIELDS)}, ?)")
    with closing(db.get_connection()) as conn, conn:
        cursor = conn.execute(sql, (*(values.get(field) for field in TRIP_FIELDS), utc_now()))
        _sync_visited(conn, date.today())
        return int(cursor.lastrowid)


def add_stop(trip_id: int, city_id: int, arrive: str | None = None, depart: str | None = None) -> int:
    """Append a stop and update the visited-place tables in the same transaction."""
    with closing(db.get_connection()) as conn, conn:
        return _append_stop(conn, trip_id, city_id, arrive, depart)


def _append_stop(conn, trip_id: int, city_id: int, arrive: str | None, depart: str | None) -> int:
    cursor = conn.execute(
        "INSERT INTO trip_stops (trip_id, city_id, arrive, depart, sort) "
        "SELECT ?, ?, ?, ?, COALESCE(MAX(sort), 0) + 1 FROM trip_stops WHERE trip_id = ?",
        (trip_id, city_id, arrive, depart, trip_id),
    )
    _sync_visited(conn, date.today())
    return int(cursor.lastrowid)


def _sync_visited(conn, today: date) -> None:
    """Refresh trip-derived visits while preserving manually recorded places."""
    today_s = today.isoformat()
    now = utc_now()
    firsts = conn.execute(
        "SELECT s.city_id, c.country_iso2 AS iso2, MIN(COALESCE(s.arrive, t.start_date)) AS first"
        " FROM trip_stops s JOIN trips t ON t.id = s.trip_id JOIN cities c ON c.id = s.city_id"
        " WHERE COALESCE(s.arrive, t.start_date) <= ? GROUP BY s.city_id", (today_s,)).fetchall()
    city_first = {r["city_id"]: r["first"] for r in firsts}
    country_first: dict[str, str] = {}
    for r in firsts:
        cur = country_first.get(r["iso2"])
        country_first[r["iso2"]] = r["first"] if cur is None else min(cur, r["first"])
    for table, key, first in (("visited_countries", "iso2", country_first),
                              ("visited_cities", "city_id", city_first)):
        for k, d in first.items():
            conn.execute(f"INSERT INTO {table} ({key}, first_visit, source, created_at)"
                         f" VALUES (?, ?, 'trip', ?) ON CONFLICT({key}) DO UPDATE SET"
                         f" first_visit = excluded.first_visit", (k, d, now))
        for r in conn.execute(f"SELECT {key} AS k, source FROM {table}").fetchall():
            if r["k"] in first:
                continue
            if r["source"] == "trip":
                conn.execute(f"DELETE FROM {table} WHERE {key} = ?", (r["k"],))
            else:
                conn.execute(f"UPDATE {table} SET first_visit = NULL WHERE {key} = ?", (r["k"],))


def list_itineraries() -> list[dict]:
    trips = _rows("SELECT * FROM trips ORDER BY start_date DESC, id DESC")
    by_id = {trip["id"]: trip for trip in trips}
    for trip in trips:
        trip["stops"] = []
    for stop in _rows(
        "SELECT s.trip_id, s.arrive, s.depart, c.name_zh, c.name_en, c.country_iso2 "
        "FROM trip_stops s JOIN cities c ON c.id = s.city_id ORDER BY s.trip_id, s.sort, s.id"
    ):
        if stop["trip_id"] in by_id:
            by_id[stop["trip_id"]]["stops"].append(stop)
    return trips


def edit_trip(trip_id: int, changes: dict) -> None:
    """Change only the given fields. A stop without its own date follows the trip, so visited places are refreshed."""
    with closing(db.get_connection()) as conn, conn:
        db.update_row(conn, "trips", trip_id, changes)
        _sync_visited(conn, date.today())


def delete_trip(trip_id: int) -> None:
    with closing(db.get_connection()) as conn, conn:
        conn.execute("DELETE FROM trips WHERE id = ?", (trip_id,))
        _sync_visited(conn, date.today())


def delete_stop(stop_id: int) -> None:
    with closing(db.get_connection()) as conn, conn:
        conn.execute("DELETE FROM trip_stops WHERE id = ?", (stop_id,))
        _sync_visited(conn, date.today())


def add_manual_stop(trip_id: int, city: str, country_code: str,
                    arrive: str | None = None, depart: str | None = None) -> int:
    """Save a hand-entered place and append it to the itinerary atomically."""
    with closing(db.get_connection()) as conn, conn:
        conn.execute(
            "INSERT INTO countries (iso2, name_zh, name_en, continent) VALUES (?, ?, ?, '') "
            "ON CONFLICT(iso2) DO NOTHING", (country_code, country_code, country_code),
        )
        # "hong kong" and "香港" are the city already on record, not a new one.
        names = places.known(city, country_code)
        wanted = {"name_zh": names[0] if names else None, "name_en": names[1] if names else city, "country_iso2": country_code}
        rows = conn.execute("SELECT id, name_en, name_zh, country_iso2 FROM cities WHERE country_iso2 = ? ORDER BY id", (country_code,))
        city_id = next((row["id"] for row in rows if places.same_city(row, wanted)), None)
        if city_id is None:
            city_id = conn.execute("INSERT INTO cities (name_zh, name_en, country_iso2) VALUES (?, ?, ?)",
                                   (wanted["name_zh"], wanted["name_en"], country_code)).lastrowid
        return _append_stop(conn, trip_id, city_id, arrive, depart)


def parse_months(text: str | None) -> list[int]:
    """Read '11,12,1' as it was written, without anything that is no month."""
    parts = (part.strip() for part in (text or "").replace("，", ",").split(","))
    return [int(part) for part in parts if part.isdecimal() and 1 <= int(part) <= 12]


def _wish_columns(values: dict) -> dict:
    if "best_months" in values:
        values = {**values, "best_months": ",".join(map(str, values["best_months"] or [])) or None}
    if "priority" in values:
        values = {**values, "priority": int(values["priority"])}
    return values


def add_wish(data: dict) -> int:
    """Add a place or experience to the wish list (心愿清单)."""
    values = {**_wish_columns(data), "created_at": utc_now()}
    with closing(db.get_connection()) as conn, conn:
        return conn.execute(f"INSERT INTO bucket_list ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                            tuple(values.values())).lastrowid


def edit_wish(wish_id: int, changes: dict) -> None:
    with closing(db.get_connection()) as conn, conn:
        db.update_row(conn, "bucket_list", wish_id, _wish_columns(changes))


def delete_wish(wish_id: int) -> None:
    with closing(db.get_connection()) as conn, conn:
        conn.execute("DELETE FROM bucket_list WHERE id = ?", (wish_id,))
