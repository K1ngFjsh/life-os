"""Everything the phone shows, in one consistent read. The shapes are those of the app's types.ts."""
from __future__ import annotations

import json
from datetime import date, timedelta

from app import db
from app.modules.cards import repo as cards_repo
from app.modules.cellar.repo import normalize_token, utc_now
from app.modules.dining.repo import michelin_of
from app.modules.remind import repo as remind_repo
from app.modules.remind.logic import parse_weekdays
from app.modules.travel import repo as travel_repo
from app.text import clean_text

STATES = {"d": "done", "p": "done", "m": "missed", "q": "missed", "t": "today", "f": "later", "c": "cancelled"}
# What this LIFE-OS can store for the app. The app hides fields and changes of a higher level.
LEVEL = 5
SCAN_FIELDS = ("name", "producer", "vintage", "type", "volume_ml")


def _rows(conn, sql: str, *args) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, args)]


# Each function returns every record of its kind, or only the one with the given id.

def locations(conn, only=None) -> list[dict]:
    return _rows(conn, "SELECT id, name FROM cellar_locations WHERE ?1 IS NULL OR id = ?1 ORDER BY sort, name", only)


def bottles(conn, only=None) -> list[dict]:
    return _rows(conn, """
        SELECT b.id, b.name, b.producer, b.vintage, b.type, b.region, b.country, b.grape, b.volume_ml, b.price_hkd,
               b.drink_window, b.pairing, b.scores, b.notes, b.qty, b.location_id, l.name AS location, coalesce(b.updated_at, b.created_at) AS updated_at
        FROM bottles b JOIN cellar_locations l ON l.id = b.location_id
        WHERE ?1 IS NULL OR b.id = ?1 ORDER BY l.sort, l.name, b.name, b.id""", only)


def stock_log(conn) -> list[dict]:
    """The latest bottles in and out. A deleted wine keeps its lines."""
    return _rows(conn, "SELECT id, bottle_id, bottle_name, delta, reason, at FROM stock_log ORDER BY id DESC LIMIT 200")


def visits(conn, only=None) -> list[dict]:
    return _rows(conn, """
        SELECT v.id, v.restaurant_id, r.name AS restaurant, v.date, v.meal, v.rating, v.companions, v.dishes,
               v.pax, v.occasion, v.revisit, v.spend_amount, v.spend_ccy, v.notes
        FROM visits v JOIN restaurants r ON r.id = v.restaurant_id
        WHERE ?1 IS NULL OR v.id = ?1 ORDER BY v.date DESC, v.id DESC""", only)


def restaurants(conn, only=None) -> list[dict]:
    found = _rows(conn, """
        SELECT r.id, r.name, r.cuisine, r.address, r.description, r.status, r.kind, r.price_band,
               r.booking_platform, r.booking_url, r.booking_lead_note, coalesce(c.name_zh, c.name_en) AS city,
               r.prior_visits AS visit_count, coalesce(r.updated_at, r.created_at) AS updated_at
        FROM restaurants r LEFT JOIN cities c ON c.id = r.city_id
        WHERE ?1 IS NULL OR r.id = ?1 ORDER BY r.updated_at DESC, r.id DESC""", only)
    by_id = {place["id"]: place for place in found}
    for place in found:
        place["visits"], place["awards"] = [], []
    for award in _rows(conn, "SELECT restaurant_id, guide, value, year FROM guide_awards ORDER BY year DESC, id"):
        place = by_id.get(award.pop("restaurant_id"))
        if place:
            place["awards"].append(award)
    for visit in visits(conn):
        del visit["restaurant"]
        place = by_id.get(visit.pop("restaurant_id"))
        if place:
            place["visits"].append(visit)
    for place in found:
        place["michelin"] = michelin_of(place["awards"])
        place["visit_count"] += len(place["visits"])
        place["last_visit"] = place["visits"][0]["date"] if place["visits"] else None
        place["last_rating"] = next((visit["rating"] for visit in place["visits"] if visit["rating"] is not None), None)
    return found


def stops(conn, only=None) -> list[dict]:
    return _rows(conn, """
        SELECT s.id, s.trip_id, t.title AS trip, coalesce(c.name_zh, c.name_en) AS city, c.country_iso2 AS country_code,
               s.arrive, s.depart
        FROM trip_stops s JOIN cities c ON c.id = s.city_id JOIN trips t ON t.id = s.trip_id
        WHERE ?1 IS NULL OR s.id = ?1 ORDER BY s.sort, s.id""", only)


def trips(conn, only=None) -> list[dict]:
    found = _rows(conn, """
        SELECT id, title, start_date, end_date, purpose, companions, notes FROM trips
        WHERE ?1 IS NULL OR id = ?1 ORDER BY start_date DESC, id DESC""", only)
    by_id = {trip["id"]: trip for trip in found}
    for trip in found:
        trip["stops"] = []
    for stop in stops(conn):
        del stop["trip"]
        trip = by_id.get(stop.pop("trip_id"))
        if trip:
            trip["stops"].append(stop)
    return found


def wishes(conn, only=None) -> list[dict]:
    found = _rows(conn, """
        SELECT b.id, b.title, b.kind, b.best_months, b.priority, b.note, b.done_trip_id, t.title AS done_trip
        FROM bucket_list b LEFT JOIN trips t ON t.id = b.done_trip_id
        WHERE ?1 IS NULL OR b.id = ?1 ORDER BY b.done_trip_id IS NOT NULL, b.priority, b.id DESC""", only)
    for wish in found:
        wish["best_months"] = travel_repo.parse_months(wish["best_months"])
    return found


def _repeat(item) -> str:
    """Name the pattern, or 'other' for those that only the web page's data can hold."""
    if item["kind"] == "once":
        return "once"
    if item["from_done"] or item["count_total"] or item["day_times"] or item["parent_id"]:
        return "other"
    if item["weekdays"]:
        return "other" if item["every_days"] else "weekly"
    return "daily" if item["every_days"] in (None, 1) else "interval"


def reminders(conn, only=None) -> list[dict]:
    found = []
    paused = {row["item_id"]: row["paused_on"] for row in conn.execute(
        "SELECT item_id, min(paused_on) AS paused_on FROM remind_pauses WHERE resumed_on IS NULL GROUP BY item_id")}
    for item in conn.execute("SELECT * FROM remind_items WHERE archived = 0 AND (?1 IS NULL OR id = ?1) "
                             "ORDER BY coalesce(due_date, start_date) DESC, id DESC", (only,)):
        once = item["kind"] == "once"
        found.append({
            "id": item["id"], "title": item["title"], "repeat": _repeat(item),
            "date": item["due_date"] if once else item["start_date"], "time": item["due_time"] if once else item["time"],
            "weekdays": [] if once else parse_weekdays(item["weekdays"]), "end_date": None if once else item["end_date"],
            "every_days": None if once or item["every_days"] in (None, 1) else item["every_days"],
            "goal_id": item["goal_id"], "paused": paused.get(item["id"]),
            "note": item["note"], "done": once and item["done_at"] is not None})
    return found


def topics(conn, only=None) -> list[dict]:
    return _rows(conn, """
        SELECT t.id, t.goal_id, g.title AS goal, t.name, t.pct FROM remind_topics t JOIN remind_goals g ON g.id = t.goal_id
        WHERE ?1 IS NULL OR t.id = ?1 ORDER BY t.sort, t.id""", only)


def goals(conn, only=None) -> list[dict]:
    """Countdowns, the nearest first. Hours are those written down on the reminders that belong to one."""
    found = _rows(conn, """
        SELECT g.id, g.title, g.exam_date, g.target_hours, g.note, (
            SELECT coalesce(sum(e.amount), 0) FROM remind_events e JOIN remind_items i ON i.id = e.item_id
            WHERE i.goal_id = g.id AND e.status = 'done') AS hours
        FROM remind_goals g WHERE ?1 IS NULL OR g.id = ?1 ORDER BY g.exam_date IS NULL, g.exam_date, g.id""", only)
    by_id = {goal["id"]: goal for goal in found}
    for goal in found:
        goal["topics"] = []
    for topic in topics(conn):
        if topic["goal_id"] in by_id:
            by_id[topic["goal_id"]]["topics"].append({key: topic[key] for key in ("id", "name", "pct")})
    return found


def plan(first: date, today: date, length: int) -> list[dict]:
    """What the reminders ask for on each of these days."""
    days = remind_repo.week_plan(first, today, length)
    return [{"date": day.isoformat(), "items": sorted((
        {"id": item["id"], "title": item["title"], "date": occurrence.occ.isoformat(),
         "time": item["due_time"] if item["kind"] == "once" else item["time"], "state": STATES[state]}
        for item, occurrence, state in entries), key=lambda item: item["time"] or "99")} for day, entries in days.items()]


def _overdue(today: date) -> list[dict]:
    return [{"id": item["id"], "title": item["title"], "date": item["due_date"], "time": item["due_time"], "state": "missed"}
            for item in remind_repo.overdue(today - timedelta(days=1))]


def _cards(only=None) -> tuple[list[dict], list[dict]]:
    found, payments = cards_repo.overview(date.today())
    keys = ("id", "name", "bank", "last4", "due_day", "statement_day", "remind_days", "notes")
    return ([{**{key: card[key] for key in keys}, "due_date": status.due_date.isoformat(), "days": status.days,
              "state": status.status} for card, status in found if only in (None, card["id"])],
            [{key: row[key] for key in ("id", "card_id", "card_name", "due_date", "paid_at", "amount_hkd")} for row in payments])


def signal_days(conn, only=None) -> list[dict]:
    return _rows(conn, """
        SELECT date, exposure, close, sma200, flip_level FROM signal_days
        WHERE ?1 IS NULL OR date = ?1 ORDER BY date DESC LIMIT 400""", only)


def news(conn, only=None) -> list[dict]:
    return [{**item, "local": bool(item["local"])} for item in _rows(conn, """
        SELECT id, title, summary, analysis, source, url, published_at, source_id LIKE 'local:%' AS local FROM news_items
        WHERE ?1 IS NULL OR id = ?1 ORDER BY published_at DESC, id DESC LIMIT 200""", only)]


def garments(conn, only=None) -> list[dict]:
    return [{**item, "warmth": item["warmth"] and str(item["warmth"]), "for_rain": bool(item["for_rain"])} for item in _rows(conn, """
        SELECT id, name, category, color, warmth, formality, for_rain, qty, status, place, notes, updated_at,
               (SELECT count(*) FROM worn WHERE garment_id = garments.id) AS times,
               (SELECT max(day) FROM worn WHERE garment_id = garments.id) AS last_worn FROM garments
        WHERE ?1 IS NULL OR id = ?1 ORDER BY category, name COLLATE NOCASE, id""", only)]


def belongings(conn, only=None) -> list[dict]:
    return [{**item, "every_trip": bool(item["every_trip"])} for item in _rows(conn, """
        SELECT id, name, kind, expires_on, every_trip, notes, updated_at FROM belongings
        WHERE ?1 IS NULL OR id = ?1 ORDER BY kind, name COLLATE NOCASE, id""", only)]


def worn(conn, today: date) -> list[dict]:
    """What was worn on the days that have something, newest first."""
    days: dict[str, list[int]] = {}
    for row in conn.execute("SELECT day, garment_id FROM worn WHERE day > ? ORDER BY day DESC, garment_id", ((today - timedelta(days=60)).isoformat(),)):
        days.setdefault(row["day"], []).append(row["garment_id"])
    return [{"date": day, "ids": ids} for day, ids in days.items()]


def plans(conn, only=None) -> list[dict]:
    return [{**item, "active": bool(item["active"])} for item in _rows(conn, """
        SELECT id, name, days, active, note, updated_at FROM fitness_plans
        WHERE ?1 IS NULL OR id = ?1 ORDER BY active DESC, updated_at DESC, id DESC""", only)]


def workouts(conn, only=None) -> list[dict]:
    return _rows(conn, """
        SELECT id, day AS date, name, plan_id, sets, minutes, feeling, note, updated_at FROM fitness_workouts
        WHERE ?1 IS NULL OR id = ?1 ORDER BY day DESC, id DESC LIMIT 400""", only)


def own_exercises(conn, only=None) -> list[dict]:
    return _rows(conn, """
        SELECT id, name, muscle, equipment, measure, note, updated_at FROM fitness_exercises
        WHERE ?1 IS NULL OR id = ?1 ORDER BY name COLLATE NOCASE, id""", only)


def weights(conn, only=None) -> list[dict]:
    return _rows(conn, "SELECT id, day AS date, weight_kg FROM fitness_weights WHERE ?1 IS NULL OR id = ?1 ORDER BY day DESC LIMIT 400", only)


def counted(conn) -> list[dict]:
    """Sessions written on the web page, or counted by a device. They have no weights."""
    return _rows(conn, """
        SELECT id, day AS date, exercise, reps, unclear_reps, duration_s, source = 'manual' AS manual, source, note FROM training_sessions
        ORDER BY day DESC, id DESC LIMIT 200""")


RECORDS = {
    "cellar.location": locations, "cellar.bottle": bottles, "dining.restaurant": restaurants, "dining.visit": visits,
    "travel.trip": trips, "travel.stop": stops, "travel.wish": wishes,
    "remind.reminder": reminders, "remind.goal": goals, "remind.topic": topics,
    "cards.card": lambda conn, only=None: _cards(only)[0], "signals.day": signal_days, "news.item": news,
    "wardrobe.garment": garments, "wardrobe.belonging": belongings,
    "training.plan": plans, "training.workout": workouts, "training.exercise": own_exercises, "training.weight": weights,
}


def label(record: dict) -> str:
    """Name one of the records above the way the owner knows it."""
    keys = ("name", "restaurant", "title", "city", "trip", "vintage", "date", "start_date", "location", "last4")
    return " · ".join(str(record[key]) for key in keys if record.get(key))


def _scan(row) -> dict:
    """Show a scan sent by a device key as the suggestion it is."""
    # Scans stored by older versions may still hold invisible characters.
    row = {key: clean_text(value) if key in {"source", "position", *SCAN_FIELDS} and isinstance(value, str) else value
           for key, value in dict(row).items()}
    unsure = json.loads(row["unsure"])
    note = "来自 " + row["source"]
    if row["position"]:
        note += "\n位置：" + row["position"] + ("（看不准）" if "position" in unsure else "")
    args = {key: row[key] for key in SCAN_FIELDS if row[key]}
    if row["qty_added"]:
        args["qty"] = row["qty_added"]
    return {"id": f"scan-{row['id']}", "client_id": f"scan-{row['id']}", "module": "cellar", "action": "add_bottle",
            "args": args, "unsure": [key for key in unsure if key in args], "source": "device", "note": note, "group": None,
            "created_at": row["created_at"], "state": row["status"],
            "decided_at": None if row["status"] == "open" else row["updated_at"]}


def _item(row) -> dict:
    return {"id": f"item-{row['id']}", "client_id": row["client_id"], "module": row["module"], "action": row["action"],
            "args": json.loads(row["args"]), "unsure": json.loads(row["unsure"]), "source": row["source"],
            "note": row["note"], "group": row["batch"], "created_at": row["created_at"], "state": row["status"],
            "decided_at": row["decided_at"], **_label(row)}


def _label(row) -> dict:
    """Name the record a finished change was about, because it may be gone from the modules by now."""
    return {"label": label(json.loads(row["before"]))} if row["before"] else {}


def _similar(name, known: list[tuple]) -> list[dict]:
    wanted = normalize_token(name)
    return [{"id": number, "label": label} for token, number, label in known if wanted and token and (
        token == wanted or min(len(token), len(wanted)) >= 2 and (token in wanted or wanted in token))]


def _same_visit(args: dict, dining: list[dict]) -> list[dict]:
    """Visits on record for the same restaurant on the same day."""
    number, name = args.get("restaurant_id"), normalize_token(args.get("restaurant_name"))
    return [{"id": visit["id"], "label": " · ".join(filter(None, (place["name"], visit["date"], visit["meal"])))}
            for place in dining if (str(place["id"]) == str(number) if number else normalize_token(place["name"]) == name)
            for visit in place["visits"] if visit["date"] == args.get("date")]


def _inbox(conn, cellar: list[dict], dining: list[dict], wardrobe: dict) -> dict:
    waiting = ([_item(row) for row in conn.execute("SELECT *, NULL AS before FROM phone_inbox WHERE status = 'open' ORDER BY id DESC")]
               + [_scan(row) for row in conn.execute("SELECT * FROM pending_items WHERE status = 'open' ORDER BY id DESC")])
    decided = ([_item(row) for row in conn.execute(
        "SELECT i.*, c.before FROM phone_inbox i LEFT JOIN phone_changes c ON c.request_id = i.client_id AND i.status = 'added' "
        "WHERE i.status <> 'open' ORDER BY i.decided_at DESC, i.id DESC LIMIT 50")]
        + [_scan(row) for row in conn.execute(
            "SELECT * FROM pending_items WHERE status <> 'open' ORDER BY updated_at DESC, id DESC LIMIT 50")])
    wines = [(normalize_token(item["name"]), item["id"],
              " · ".join(filter(None, (item["name"], item["vintage"], item["location"], f"{item['qty']} 瓶")))) for item in cellar]
    places = [(normalize_token(item["name"]), item["id"], " · ".join(filter(None, (item["name"], item["city"])))) for item in dining]
    owned = {"add_" + kind: [(normalize_token(item["name"]), item["id"], " · ".join(filter(None, (item["name"], item.get("color")))))
                             for item in wardrobe[kind + "s"]] for kind in ("garment", "belonging")}
    for item in waiting:
        args = item["args"]
        item["similar"] = (_similar(args.get("name"), wines) if item["action"] == "add_bottle"
                           else _similar(args.get("name"), places) if item["action"] == "add_restaurant"
                           else _similar(args.get("name"), owned[item["action"]]) if item["action"] in owned
                           else _same_visit(args, dining) if item["action"] == "add_visit" else [])
    waiting.sort(key=lambda item: item["created_at"], reverse=True)
    decided.sort(key=lambda item: item["decided_at"], reverse=True)
    return {"open": waiting, "decided": [{**item, "similar": []} for item in decided[:50]]}


def _changes(conn) -> list[dict]:
    return [{"id": row["id"], "at": row["at"], "source": row["source"], "module": row["module"], "action": row["action"],
             "args": json.loads(row["args"]), "before": json.loads(row["before"]) if row["before"] else None, **_label(row)}
            for row in conn.execute("SELECT * FROM phone_changes ORDER BY id DESC LIMIT 50")]


def _approvals(conn) -> list[dict]:
    found = []
    for row in conn.execute("SELECT body FROM approval_records ORDER BY at_ms DESC, seq DESC LIMIT 50"):
        body = json.loads(row["body"])
        target = body["effect"].get("target")
        if target is not None and not isinstance(target, str):
            target = json.dumps(target, ensure_ascii=False)
        found.append({"id": body["id"], "agent": body["agent"], "verb": body["effect"]["verb"], "target": target or "",
                      "decision": body["decision"], "at": body["at"]})
    return found


def take(user: str) -> dict:
    today = date.today()
    with db.transaction(read_only=True) as conn:
        cellar, dining = bottles(conn), restaurants(conn)
        wardrobe = {"garments": garments(conn), "belongings": belongings(conn)}
        cards, payments = _cards()
        return {
            "version": 1, "level": LEVEL, "at": utc_now(), "today": today.isoformat(), "user": user,
            "modules": {
                "cellar": {"locations": locations(conn), "bottles": cellar, "log": stock_log(conn)},
                "dining": {"restaurants": dining},
                "travel": {"trips": trips(conn), "wishes": wishes(conn)},
                "remind": {"overdue": _overdue(today), "days": plan(today - timedelta(days=1), today, 14),
                           "reminders": reminders(conn), "goals": goals(conn), "busy": remind_repo.busy_days(conn)},
                "cards": {"cards": cards, "payments": payments},
                "signals": {"days": signal_days(conn)},
                "news": {"items": news(conn)},
                "wardrobe": {**wardrobe, "worn": worn(conn, today)},
                "training": {"plans": plans(conn), "workouts": workouts(conn), "exercises": own_exercises(conn), "weights": weights(conn),
                             "counted": [{**item, "manual": bool(item["manual"])} for item in counted(conn)]},
            },
            "inbox": _inbox(conn, cellar, dining, wardrobe), "changes": _changes(conn), "approvals": _approvals(conn),
        }
