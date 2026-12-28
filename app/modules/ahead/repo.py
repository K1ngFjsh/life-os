"""想在前面: predictions from the owner's own records, worked out each time they are read."""
from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta

from app.modules.ahead import logic
from app.modules.links import repo as links
from app.modules.remind.logic import parse_weekdays

RULES = {"runout": "酒快喝完了", "late": "总是晚做的提醒", "trip": "出门清单"}
ANSWERS = {"useful": "有用", "later": "先不用", "wrong": "不对"}
PAUSE = 7        # days that 先不用 keeps a prediction quiet
TRIP_SOON = 30   # days before a trip that its list is offered
OUTCOMES = {"used": "带了，用上了", "unused": "带了，没用上", "forgot": "忘了带", "packed": "带了"}
STYLES = {"work": ("smart", "formal")}
WEEKDAYS = "一二三四五六日"


class AheadError(ValueError):
    """The change cannot be made. The owner sees the text."""


def _local(at: str | None) -> date | None:
    try:
        return datetime.fromisoformat(at or "").astimezone().date()
    except ValueError:
        return None


def _found(rule: str, thing_id: int, title: str, why: str, check: logic.Check | None, records: list[str], page: str) -> dict:
    return {"rule": rule, "thing_id": thing_id, "title": title, "why": why, "check": check, "records": records, "page": page}


# Wine

def _runout(conn, today: date) -> list[dict]:
    """Each wine by itself, then every group that shares a trait. A group speaks only where no single wine did."""
    bottles = {row["id"]: dict(row) for row in conn.execute(
        "SELECT b.id, b.name, b.qty, t.id AS thing_id FROM bottles b JOIN things t ON t.kind = 'bottle' AND t.row_id = CAST(b.id AS TEXT)")}
    opened: dict[int, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    for row in conn.execute("SELECT bottle_id, -delta AS n, at FROM stock_log WHERE delta < 0 AND reason = 'consume' ORDER BY at, id"):
        day = _local(row["at"])
        if row["bottle_id"] in bottles and day:
            opened[row["bottle_id"]][day] += row["n"]
    groups = [(bottle["thing_id"], bottle["name"], [number]) for number, bottle in bottles.items() if number in opened]
    shared: dict[int, tuple[str, str, list[int]]] = {}
    by_thing = {bottle["thing_id"]: number for number, bottle in bottles.items()}
    for row in conn.execute("""
            SELECT t.id, t.kind, t.label, l.from_id FROM things t JOIN links l ON l.to_id = t.id AND l.rel = 'trait'
            WHERE t.kind IN ('grape', 'region', 'producer', 'wine_type')
            ORDER BY CASE t.kind WHEN 'grape' THEN 1 WHEN 'region' THEN 2 WHEN 'producer' THEN 3 ELSE 4 END, t.id"""):
        if row["from_id"] in by_thing:
            shared.setdefault(row["id"], (row["kind"], row["label"], []))[2].append(by_thing[row["from_id"]])
    groups += [(thing_id, label if kind == "wine_type" else f"{label}的酒", members) for thing_id, (kind, label, members) in shared.items() if len(members) > 1]

    found, covered = [], set()
    for thing_id, label, members in groups:
        days: dict[date, int] = defaultdict(int)
        for number in members:
            for day, count in opened.get(number, {}).items():
                days[day] += count
        left = sum(bottles[number]["qty"] for number in members)
        pace = None if covered & set(members) else logic.pace(days, left, today)
        if pace:
            covered |= set(members)
            when = "这几天" if (pace.out - today).days <= 3 else f"{pace.out.month} 月 {pace.out.day} 日前后"
            found.append(_found(
                "runout", thing_id, f"「{label}」按你的节奏，{when}喝完",
                f"最近 {pace.times} 次，大约每 {pace.gap:g} 天开一次。还剩 {left} 瓶。", pace.check,
                [f"{day.isoformat()} · {'、'.join(bottles[n]['name'] for n in members if day in opened.get(n, {}))}"
                 for day in sorted(days)[-pace.times:]], "/cellar"))
    return found


# Chores

def _late(conn, today: date) -> list[dict]:
    done = defaultdict(list)
    for row in conn.execute("SELECT item_id, occ_date, at FROM remind_events WHERE status = 'done' ORDER BY occ_date"):
        day = _local(row["at"])
        if day:
            done[row["item_id"]].append((date.fromisoformat(row["occ_date"]), day))
    found = []
    for item in conn.execute("SELECT i.*, t.id AS thing_id FROM remind_items i JOIN things t ON t.kind = 'reminder' "
                             "AND t.row_id = CAST(i.id AS TEXT) WHERE i.kind = 'repeat' AND i.archived = 0 ORDER BY i.id"):
        weekdays = parse_weekdays(item["weekdays"])
        every = item["every_days"] or (7 / len(weekdays) if weekdays else 1)
        if every < 4 or item["end_date"] and item["end_date"] < today.isoformat():
            continue
        # Ticked off a whole round later is catching up on the records, not doing it late.
        cases = [(planned, day) for planned, day in done[item["id"]] if (day - planned).days < every]
        late = logic.late([max(0, (day - planned).days) for planned, day in cases])
        if late:
            usual = f"，多半在周{WEEKDAYS[(weekdays[0] + late.days) % 7]}" if len(weekdays) == 1 else ""
            found.append(_found(
                "late", item["thing_id"], f"「{item['title']}」通常晚 {late.days} 天才做，要不要改日子？",
                f"最近 {late.total} 次里有 {late.times} 次晚了 2 天以上{usual}。按你点「完成」的那天算。", late.check,
                [f"计划 {planned.isoformat()}，完成 {day.isoformat()}" for planned, day in cases[-late.total:]], "/remind"))
    return found


# Trips

def _trip(conn, trip_id: int) -> dict | None:
    row = conn.execute("SELECT r.*, t.id AS thing_id FROM trips r JOIN things t ON t.kind = 'trip' AND t.row_id = CAST(r.id AS TEXT) "
                       "WHERE r.id = ?", (trip_id,)).fetchone() if 1 <= trip_id < 2**63 else None
    return dict(row) if row else None


def outcomes(conn, trip_thing: int) -> dict[int, str]:
    """What the owner said about each thing on one trip. The clearest answer wins where several were given."""
    said = {}
    for rel in ("packed", "unused", "used", "forgot"):
        for row in conn.execute("SELECT to_id FROM links WHERE from_id = ? AND rel = ? AND state = 'confirmed'", (trip_thing, rel)):
            said[row["to_id"]] = rel
    return said


def _places(conn, trip_thing: int) -> set[int]:
    cities = {row["to_id"] for row in conn.execute("SELECT to_id FROM links WHERE from_id = ? AND rel = 'goes_to'", (trip_thing,))}
    return cities | {row["id"] for city in cities for row in links.related(conn, city, 0)}


def _comparable(conn, trip: dict) -> tuple[str, list[dict]]:
    """Earlier trips with notes on what was used: to the same place, else for the same purpose, else all of them."""
    earlier = [{**dict(row), "said": outcomes(conn, row["thing_id"])} for row in conn.execute(
        "SELECT r.id, r.title, r.start_date, r.purpose, t.id AS thing_id FROM trips r JOIN things t ON t.kind = 'trip' "
        "AND t.row_id = CAST(r.id AS TEXT) WHERE r.start_date < ? AND r.id <> ? ORDER BY r.start_date, r.id", (trip["start_date"], trip["id"]))]
    earlier = [item for item in earlier if set(item["said"].values()) & {"used", "unused", "forgot"}]
    here = _places(conn, trip["thing_id"])
    enough = logic.BEFORE + logic.TESTS
    same_place = [item for item in earlier if here & _places(conn, item["thing_id"])]
    if len(same_place) >= enough:
        return "去同一个地方", same_place
    same_purpose = [item for item in earlier if item["purpose"] == trip["purpose"] != "other"]
    return ("同样目的的行程", same_purpose) if len(same_purpose) >= enough else ("以前的行程", earlier)


def _learned(conn, trip: dict) -> tuple[dict[int, dict], set[int]]:
    """Things the owner usually needed on comparable trips, and those they usually carried for nothing."""
    words, trips = _comparable(conn, trip)
    wrong = {row["thing_id"] for row in conn.execute("SELECT thing_id FROM ahead_answers WHERE rule = 'item' AND answer = 'wrong'")}
    needed, idle = {}, set()
    for thing_id in {thing for item in trips for thing in item["said"]} - wrong:
        # Packed, without a word on whether it was used, says nothing either way.
        known = [item for item in trips if item["said"].get(thing_id) != "packed"]
        habit = logic.habit([item["said"].get(thing_id) in ("used", "forgot") for item in known])
        if habit:
            needed[thing_id] = {"times": habit[0], "of": habit[1], "check": habit[2], "words": words}
        elif logic.habit([item["said"][thing_id] == "unused" for item in known if thing_id in item["said"]]):
            idle.add(thing_id)
    return needed, idle


def _things(conn) -> dict[int, dict]:
    return {row["thing_id"]: dict(row) for row in conn.execute("""
        SELECT t.id AS thing_id, 'garment' AS kind, g.id, g.name, g.category, g.warmth, g.formality, g.for_rain, g.qty, g.status, NULL AS expires_on,
               0 AS every_trip, (SELECT count(*) FROM worn w WHERE w.garment_id = g.id) AS times
        FROM garments g JOIN things t ON t.kind = 'garment' AND t.row_id = CAST(g.id AS TEXT)
        UNION ALL
        SELECT t.id, 'belonging', b.id, b.name, NULL, NULL, NULL, 0, 1, 'ready', b.expires_on, b.every_trip, 0
        FROM belongings b JOIN things t ON t.kind = 'belonging' AND t.row_id = CAST(b.id AS TEXT) ORDER BY 2, 3""")}


def worn_with(conn, garment_id: int) -> dict[int, int]:
    """How many days each other garment was worn together with this one."""
    return {row["garment_id"]: row["days"] for row in conn.execute(
        "SELECT b.garment_id, count(*) AS days FROM worn a JOIN worn b ON b.day = a.day AND b.garment_id <> a.garment_id "
        "WHERE a.garment_id = ? GROUP BY b.garment_id", (garment_id,))}


def trip_list(conn, trip_id: int, today: date, low: float | None = None, rain: bool = False) -> dict | None:
    """What to bring, what is missing, and what falls inside the trip. The weather is only what the owner typed."""
    trip = _trip(conn, trip_id)
    if trip is None:
        return None
    first, last = date.fromisoformat(trip["start_date"]), date.fromisoformat(trip["end_date"])
    days = (last - first).days + 1
    needed, idle = _learned(conn, trip)
    owned, items, missing = _things(conn), {}, []

    def take(thing: dict, qty: int, why: str) -> None:
        if thing["thing_id"] in items:
            return
        learned = needed.get(thing["thing_id"])
        if learned:
            why = f"{learned['words']}，{learned['of']} 次里有 {learned['times']} 次用得上" + (f"；{why}" if why else "")
        items[thing["thing_id"]] = {**thing, "take": qty, "why": why, "learned": learned}

    # Clothes: first what was needed before, then what is worn most, then what is worn together with what is already chosen.
    level = None if low is None else logic.warmth(low)
    together: dict[int, int] = defaultdict(int)

    def pick(category: str, need: int, why: str, warm: tuple = (), style: tuple = (), wet: bool = False) -> None:
        fits = [thing for thing in owned.values() if thing["category"] == category and thing["thing_id"] not in items
                and (not warm or thing["warmth"] in (None, *warm)) and (not style or thing["formality"] in (None, *style))
                and (not wet or thing["for_rain"])]
        ready = sorted((thing for thing in fits if thing["status"] == "ready" and (wet or thing["thing_id"] not in idle)),
                       key=lambda thing: (thing["thing_id"] not in needed, -together[thing["id"]], -thing["times"], thing["id"]))
        for thing in ready:
            if need <= 0:
                return
            count = min(need, thing["qty"])
            need -= count
            take(thing, count, why)
            for number, times in worn_with(conn, thing["id"]).items():
                together[number] += times
        if need > 0:
            away = [thing["name"] for thing in fits if thing["status"] != "ready"]
            missing.append(f"{why}，还差 {need} 件" + (f"（{'、'.join(away)}在洗或借出）" if away else ""))

    if any(thing["kind"] == "garment" for thing in owned.values()):
        style = STYLES.get(trip["purpose"], ())
        pick("top", min(days, 7), f"上衣：{days} 天，每天一件" if days <= 7 else "上衣：先备 7 天，中间洗一次", warm=(level - 1, level) if level else (), style=style)
        pick("bottom", (min(days, 7) + 1) // 2, "下装：两天换一条", style=style)
        if level and level > 1:
            pick("outer", 1, f"外套：最低 {low:g}°C", warm=(level, level + 1))
        pick("shoes", 1, "鞋子：一双", style=style)
        if any(thing["category"] == "underwear" for thing in owned.values()):
            pick("underwear", min(days, 7), "内衣：每天一套")
        if rain and not any(item["for_rain"] for item in items.values()):
            pick("accessory", 1, "雨具：会下雨", wet=True)  # Rain this time outweighs the dry trips before.

    here = _places(conn, trip["thing_id"])
    forgotten = {}
    for row in conn.execute("SELECT l.to_id, r.id, r.title, t.id AS trip_thing FROM links l JOIN things t ON t.id = l.from_id JOIN trips r "
                            "ON r.id = CAST(t.row_id AS INTEGER) WHERE l.rel = 'forgot' AND l.state = 'confirmed' AND r.start_date < ? "
                            "ORDER BY r.start_date, r.id", (trip["start_date"],)):
        if here & _places(conn, row["trip_thing"]) or row["to_id"] not in forgotten:
            forgotten[row["to_id"]] = row["title"]
    for thing in owned.values():
        number = thing["thing_id"]
        why = [text for text, true in ((f"「{forgotten.get(number)}」那次忘了带", number in forgotten), ("每次都带", thing["every_trip"])) if true]
        if number in needed or (thing["kind"] == "belonging" and why and (thing["every_trip"] or number not in idle)):
            if thing["status"] == "ready":
                take(thing, 1, "，".join(why))
            elif number not in items:
                missing.append(f"「{thing['name']}」常用得上，但在洗或借出")
        if number in items and thing["expires_on"] and thing["expires_on"] <= trip["end_date"]:
            missing.append(f"「{thing['name']}」{thing['expires_on']} 到期，在行程结束之前")

    known = outcomes(conn, trip["thing_id"])
    order = {"garment": 0, "belonging": 1}
    return {"trip": trip, "days": days, "items": sorted(items.values(), key=lambda item: order[item["kind"]]), "missing": missing,
            "left_out": [thing["name"] for number, thing in owned.items() if number in idle and number not in items], "known": known, "owned": list(owned.values()), "todo": _todo(conn, trip, today),
            "cards": _cards_due(conn, first, last), "learned": len([item for item in items.values() if item["learned"]])}


def _todo(conn, trip: dict, today: date) -> list[dict]:
    """Reminders not done yet that are for this trip, or fall inside it."""
    return [dict(row) for row in conn.execute("""
        SELECT i.title, i.due_date, EXISTS (SELECT 1 FROM links l WHERE l.from_id = t.id AND l.rel = 'for' AND l.to_id = :trip) AS linked
        FROM remind_items i JOIN things t ON t.kind = 'reminder' AND t.row_id = CAST(i.id AS TEXT)
        WHERE i.kind = 'once' AND i.archived = 0 AND i.done_at IS NULL AND i.due_date <= :last AND (linked OR i.due_date >= :first)
        ORDER BY i.due_date, i.id""", {"trip": trip["thing_id"], "first": max(trip["start_date"], today.isoformat()), "last": trip["end_date"]})]


def _cards_due(conn, first: date, last: date) -> list[dict]:
    found = []
    for card in conn.execute("SELECT id, name, due_day FROM cards ORDER BY id"):
        month = first.replace(day=1)
        while month <= last:
            due = month.replace(day=min(card["due_day"], calendar.monthrange(month.year, month.month)[1]))
            if first <= due <= last and not conn.execute("SELECT 1 FROM card_payments WHERE card_id = ? AND due_date = ?",
                                                         (card["id"], due.isoformat())).fetchone():
                found.append({"name": card["name"], "due": due.isoformat()})
            month = (month + timedelta(days=31)).replace(day=1)
    return found


def _next_trips(conn, today: date) -> list[dict]:
    found = []
    for row in conn.execute("SELECT id FROM trips WHERE start_date > ? AND start_date <= ? ORDER BY start_date, id",
                            (today.isoformat(), (today + timedelta(days=TRIP_SOON)).isoformat())).fetchall():
        plan = trip_list(conn, row["id"], today)
        if not plan["items"]:
            continue
        learned = [item for item in plan["items"] if item["learned"]]
        ahead = (date.fromisoformat(plan["trip"]["start_date"]) - today).days
        found.append(_found(
            "trip", plan["trip"]["thing_id"], f"「{plan['trip']['title']}」{ahead} 天后出发，先看看带什么",
            f"按你以前的行程，用得上：{'、'.join(item['name'] for item in learned)}。" if learned
            else "你还没有记下足够多的行程，所以这张清单只按天数、每次都带和忘带过的东西来列。", None,
            [f"{item['name']} · {item['why']}" for item in plan["items"]], f"/ahead/trip/{row['id']}"))
    return found


# What the owner sees and answers

def off(conn) -> set[str]:
    return {row["rule"] for row in conn.execute("SELECT rule FROM ahead_off")}


def predictions(conn, today: date) -> list[dict]:
    """Everything worth saying now, leaving out what the owner turned off, put aside or called wrong."""
    closed = off(conn)
    answers = {(row["rule"], row["thing_id"]): row for row in conn.execute("SELECT * FROM ahead_answers")}
    found = []
    for rule, find in (("trip", _next_trips), ("runout", _runout), ("late", _late)):
        for item in find(conn, today) if rule not in closed else ():
            given = answers.get((rule, item["thing_id"]))
            quiet = given and (given["answer"] == "wrong" or given["answer"] == "later"
                               and today < date.fromisoformat(given["day"]) + timedelta(days=PAUSE))
            if not quiet:
                found.append({**item, "useful": bool(given and given["answer"] == "useful")})
    return found


def answered(conn) -> list[dict]:
    """The predictions the owner stopped, so that they can be let back in."""
    return [dict(row) for row in conn.execute("SELECT * FROM ahead_answers WHERE answer = 'wrong' ORDER BY day DESC, title")]


def answer(conn, rule: str, thing_id: int, given: str, today: date) -> None:
    if given not in ANSWERS:
        raise AheadError("请选择有用、先不用或不对。")
    if rule == "item":
        thing = links.get(conn, thing_id)
        title = f"出门清单里的「{thing['label']}」" if thing and thing["kind"] in ("garment", "belonging") else None
    else:
        title = next((item["title"] for item in predictions(conn, today) if (item["rule"], item["thing_id"]) == (rule, thing_id)), None)
    if title is None:
        raise AheadError("这条建议已经不在了。")
    conn.execute("INSERT INTO ahead_answers (rule, thing_id, answer, title, day) VALUES (?, ?, ?, ?, ?) ON CONFLICT (rule, thing_id) "
                 "DO UPDATE SET answer = excluded.answer, title = excluded.title, day = excluded.day",
                 (rule, thing_id, given, title, today.isoformat()))


def undo(conn, rule: str, thing_id: int) -> None:
    conn.execute("DELETE FROM ahead_answers WHERE rule = ? AND thing_id = ?", (rule, thing_id))


def switch(conn, rule: str, on: bool) -> None:
    if rule not in RULES:
        raise AheadError("没有这一种建议。")
    conn.execute("DELETE FROM ahead_off WHERE rule = ?" if on else "INSERT OR IGNORE INTO ahead_off VALUES (?)", (rule,))


def set_outcomes(conn, trip_id: int, said: dict[int, str]) -> None:
    """Replace what the owner said about the given things on this trip. An empty word means it was not taken."""
    trip = _trip(conn, trip_id)
    if trip is None:
        raise AheadError("找不到这段行程。")
    owned = _things(conn)
    for thing_id, word in said.items():
        if thing_id not in owned or word and word not in OUTCOMES:
            raise AheadError("请重新选择带了什么。")
        conn.execute("DELETE FROM links WHERE from_id = ? AND to_id = ? AND rel IN ('packed', 'used', 'unused', 'forgot')", (trip["thing_id"], thing_id))
        if word:
            conn.execute("INSERT INTO links (from_id, rel, to_id, state, origin) VALUES (?, ?, ?, 'confirmed', 'owner')", (trip["thing_id"], word, thing_id))


def set_worn(conn, day: date, garments: list[int], today: date) -> None:
    """Replace what was worn on one day."""
    if day > today:
        raise AheadError("只能记今天或以前穿的。")
    known = {row["id"] for row in conn.execute("SELECT id FROM garments")}
    if not set(garments) <= known:
        raise AheadError("有一件衣物已经不在衣柜里了。请重新选择。")
    conn.execute("DELETE FROM worn WHERE day = ?", (day.isoformat(),))
    conn.executemany("INSERT INTO worn (day, garment_id) VALUES (?, ?)", [(day.isoformat(), number) for number in sorted(set(garments))])


def together(conn, thing: dict) -> list[dict]:
    """What usually comes with this thing, counted from the days and visits on record. At least twice."""
    if thing["kind"] == "garment":
        counts = worn_with(conn, int(thing["row_id"]))
        rows = [{"id": row["id"], "label": row["label"], "words": f"一起穿过 {counts[int(row['row_id'])]} 天", "times": counts[int(row["row_id"])]}
                for row in conn.execute("SELECT id, label, row_id FROM things WHERE kind = 'garment'") if int(row["row_id"]) in counts]
    elif thing["kind"] == "person":
        rows = [{**dict(row), "words": f"一起吃过 {row['times']} 次"} for row in conn.execute("""
            SELECT c.id, c.label, count(DISTINCT w.from_id) AS times FROM links w JOIN links v ON v.from_id = w.from_id AND v.rel = 'visit_of'
            JOIN links k ON k.from_id = v.to_id AND k.rel = 'trait' JOIN things c ON c.id = k.to_id
            WHERE w.to_id = ? AND w.rel = 'with' AND w.state = 'confirmed' GROUP BY c.id""", (thing["id"],))]
    else:
        return []
    return sorted((row for row in rows if row["times"] >= 2), key=lambda row: (-row["times"], row["label"]))[:12]
