"""Carry out one checked change through the module it belongs to. Call it inside db.transaction()."""
from __future__ import annotations

import json
from datetime import date

from app.modules.cards import repo as cards
from app.engine import sqlite3
from app.modules.cellar import repo as cellar
from app.modules.dining import repo as dining
from app.modules.fitness import repo as fitness
from app.modules.news import repo as news
from app.modules.phone import snapshot
from app.modules.phone.checks import Refused, check_args, find
from app.modules.remind import repo as remind
from app.modules.signals import repo as signals
from app.modules.travel import repo as travel
from app.modules.wardrobe import repo as wardrobe


def record(conn, ref: str, identifier) -> dict:
    found = snapshot.RECORDS[ref](conn, identifier)
    if not found:
        raise Refused("这条记录已不存在。", "This record no longer exists.", "gone", 404)
    return found[0]


def _add_bottle(conn, args, old, today, reason="add"):
    key = cellar.match_key(args.get("producer"), args["name"], args.get("vintage"), None, args.get("volume_ml"))
    same = conn.execute("SELECT id FROM bottles WHERE match_key = ? AND location_id = ?", (key, args["location_id"])).fetchone()
    before = record(conn, "cellar.bottle", same["id"]) if same else None
    if before:
        # Adding to a known wine keeps its record, so different details must not vanish without a word.
        missing = {name: args[name] for name in ("price_hkd", "drink_window", "pairing", "scores", "notes") if name in args and before[name] != args[name]}
        if any(before[name] is not None for name in missing):
            raise Refused("这个仓位已有同一款酒，但价格、备注或其他说明不同。请先修改那条记录，或只增加瓶数。",
                          "This rack already has this wine with a different price, notes or other details. Edit that record first, or only add bottles.")
        cellar.edit_bottle(before["id"], missing)
    try:
        bottle, _ = cellar.add_or_merge(args, reason)
    except cellar.ClassificationConflict:
        raise Refused("这个仓位已有同一款酒，但类型、产区、国家或品种不同。请先核对那条记录。",
                      "This rack already has this wine with a different type, region, country or grape. Check that record first.") from None
    return bottle["id"], before


def _edit_bottle(conn, args, old, today):
    try:
        cellar.edit_bottle(args["id"], _changes(args))
    except cellar.SameWine:
        raise Refused("这个仓位已有同一款酒的另一条记录，不能改成一样的。请在那条记录上增减瓶数。",
                      "This rack already has another record of the same wine. Change the bottle count on that record.") from None


def _change_qty(conn, args, old, today):
    if old["qty"] + args["delta"] < 0:
        raise Refused(f"只剩 {old['qty']} 瓶，不能减少 {-args['delta']} 瓶。",
                      f"Bottles left: {old['qty']}. You cannot take away {-args['delta']}.")
    cellar.change_qty(args["id"], args["delta"], args.get("reason") or ("add" if args["delta"] > 0 else "consume"))


def _location(conn, args, old, today):
    try:
        if old:
            cellar.rename_location(args["id"], args["name"])
        else:
            return cellar.create_location(args["name"]), None
    except sqlite3.IntegrityError:
        raise Refused("这个仓位已经存在。", "A rack with this name already exists. Choose another name.") from None


def _restaurant(conn, args, old, today):
    details = {key: value for key, value in _changes(args).items() if key not in ("michelin", "city")}
    if "city" in args:
        details["city_id"] = dining.city_id(args["city"]) if args["city"] else None
    if old:
        dining.edit_restaurant(args["id"], details)
    number = args["id"] if old else dining.create_restaurant(details)["id"]
    if "michelin" in args:
        dining.set_michelin(number, args["michelin"])
    return number, old


def _add_visit(conn, args, old, today):
    details = {key: value for key, value in args.items() if key in dining.VISIT_FIELDS}
    place = args.get("restaurant_id")
    if place is None:
        name = cellar.normalize_token(args["restaurant_name"])
        known = [row["id"] for row in conn.execute("SELECT id, name FROM restaurants")
                 if cellar.normalize_token(row["name"]) == name]
        if len(known) > 1:
            raise Refused("有多家同名餐厅。请从列表里选一家。",
                          "More than one restaurant has this name. Pick one from the list.")
        place = known[0] if known else dining.create_restaurant({"name": args["restaurant_name"]})["id"]
    return dining.add_visit(place, details), None


def _edit_trip(conn, args, old, today):
    if args.get("end_date", old["end_date"]) < args.get("start_date", old["start_date"]):
        raise Refused("结束日期不能早于出发日期。", "A trip cannot end before it starts. Correct the dates.")
    travel.edit_trip(args["id"], _changes(args))


def _first_day(day: str) -> None:
    # Every day since the start is counted each time the plan is made.
    if day < "2000-01-01":
        raise Refused("重复提醒的开始日期不能早于 2000 年。", "A repeating reminder cannot start before the year 2000.")


def _add_reminder(conn, args, old, today):
    repeat = args["repeat"]
    if "weekdays" in args and repeat != "weekly":
        raise Refused("只有每周重复的提醒才能选星期几。", "Days of the week are only for weekly reminders.")
    if "end_date" in args and repeat == "once":
        raise Refused("一次性的提醒没有最后一天。", "A one-time reminder has no last day.")
    if "every_days" in args and repeat != "interval":
        raise Refused("只有「每隔几天」的提醒才能填几天一次。", "The number of days is only for reminders that repeat every few days.")
    if repeat != "once":
        _first_day(args["date"])
    end = args.get("end_date")
    return remind.create(args["title"], repeat, date.fromisoformat(args["date"]), time=args.get("time"),
                         weekdays=args.get("weekdays"), end=end and date.fromisoformat(end), note=args.get("note"),
                         every_days=args.get("every_days"), goal_id=args.get("goal_id")), None


def _edit_reminder(conn, args, old, today):
    once, changes = old["repeat"] == "once", _changes(args)
    if "weekdays" in changes:
        days = changes.pop("weekdays")
        if old["repeat"] == "weekly" and not days:
            raise Refused("每周重复的提醒至少要选一天。", "Pick at least one day for a weekly reminder.")
        if old["repeat"] != "weekly" and days:
            raise Refused("只有每周重复的提醒才能选星期几。", "Days of the week are only for weekly reminders.")
        if days:
            changes["weekdays"] = ",".join(map(str, days))
    if "every_days" in changes and old["repeat"] != "interval":
        if changes.pop("every_days"):
            raise Refused("只有「每隔几天」的提醒才能填几天一次。", "The number of days is only for reminders that repeat every few days.")
    elif "every_days" in changes and changes["every_days"] is None:
        raise Refused("请填写每几天一次。", "Fill in how many days apart it is.")
    if once and changes.pop("end_date", None):
        raise Refused("一次性的提醒没有最后一天。", "A one-time reminder has no last day.")
    if "date" in changes:
        if old["repeat"] == "other":
            raise Refused("这种重复方式的开始日期不能在手机上修改。",
                          "The start date of this repeat pattern cannot be changed on the phone.")
        if not once:
            _first_day(changes["date"])
        changes["due_date" if once else "start_date"] = changes.pop("date")
    if once and "time" in changes:
        changes["due_time"] = changes.pop("time")
    start, end = args.get("date", old["date"]), changes.get("end_date", old["end_date"])
    if start and end and end < start:
        raise Refused("最后一天不能早于开始日期。", "The last day cannot be before the first day. Correct the dates.")
    remind.edit(args["id"], changes)


def _set_done(conn, args, old, today):
    day = date.fromisoformat(args["date"])
    was = conn.execute("SELECT 1 FROM remind_events WHERE item_id = ? AND occ_date = ? AND status = 'done'",
                       (args["id"], args["date"])).fetchone()
    if "hours" in args and (old["repeat"] == "once" or not args["done"]):
        raise Refused("只有重复的提醒在完成时才能记时长。", "Hours can be written down only when a repeating reminder is done.")
    if not remind.set_done(args["id"], day, today, args["done"], hours=args.get("hours")):
        raise Refused("这一天没有这个提醒，或者还没到日子。", "This reminder is not on that day, or the day has not come yet.")
    return args["id"], {**old, "done": old["done"] or was is not None}


def _not_there():
    return Refused("这一天没有这个提醒。", "This reminder is not on that day.")


def _move_day(conn, args, old, today):
    if args["to"] < today.isoformat() and args["to"] != args["date"]:
        raise Refused("只能挪到今天或以后。", "Move it to today or a later day.")
    result = remind.move(args["id"], date.fromisoformat(args["date"]), date.fromisoformat(args["to"]))
    if result == "answered":
        raise Refused("这一次已经完成或跳过了，不用再挪。", "This one is already done or skipped, so it cannot be moved.")
    if not result:
        raise _not_there()


def _skip_day(conn, args, old, today):
    if old["repeat"] == "once":
        raise Refused("一次性的提醒不能跳过。可以挪到别的日子，或者删除。", "A one-time reminder cannot be skipped. Move it to another day or delete it.")
    result = remind.skip(args["id"], date.fromisoformat(args["date"]), args["skip"])
    if result == "answered":
        raise Refused("这一次已经标记完成了。先改回未完成，再跳过。", "This one is marked done. Mark it not done first, then skip it.")
    if not result:
        raise _not_there()


def _pause(conn, args, old, today):
    if old["repeat"] == "once":
        raise Refused("只有重复的提醒才能暂停。", "Only a repeating reminder can be paused.")
    remind.pause(args["id"], args["paused"], today)


def _set_busy(conn, args, old, today):
    remind.set_busy(date.fromisoformat(args["date"]), args["busy"])
    return args["date"], None


def _add_card(conn, args, old, today):
    extra = {key: args[key] for key in ("bank", "statement_day", "remind_days", "notes") if key in args}
    return cards.create_card(args["name"], args.get("last4"), args["due_day"], **extra), None


def _set_paid(conn, args, old, today):
    if "amount_hkd" in args and not args["paid"]:
        raise Refused("标记已还时才能填还款金额。", "The amount can be filled in only when the card is marked paid.")
    was = conn.execute("SELECT 1 FROM card_payments WHERE card_id = ? AND due_date = ?",
                       (args["id"], args["due_date"])).fetchone()
    if not cards.record_payment(args["id"], date.fromisoformat(args["due_date"]), args["paid"], today, args.get("amount_hkd")):
        raise Refused(f"这张卡现在待还的是 {old['due_date']} 到期的一期，请先处理那一期。",
                      f"The payment due on {old['due_date']} comes first. Mark that one.")
    return args["id"], {**old, "paid": was is not None}


def _record_day(conn, args, old, today):
    before = next(iter(snapshot.signal_days(conn, args["date"])), None)
    # Figures that are not mentioned stay as they were.
    figures = {key: args.get(key, before and before[key]) for key in ("close", "sma200", "flip_level")}
    signals.record_day(signals.Day(date.fromisoformat(args["date"]), int(args["exposure"]), **figures))
    return args["date"], before


def _delete_day(conn, args, old, today):
    signals.delete_day(date.fromisoformat(args["date"]))
    return args["date"], old


def _edit_note(conn, args, old, today):
    if not news.edit_local_item(args["id"], _changes(args)):
        raise Refused("只能修改自己写的内容，收录的新闻不能改。", "You can edit only your own notes, not collected news.")


def _wear(conn, args, old, today):
    conn.execute("INSERT OR IGNORE INTO worn (day, garment_id) VALUES (?, ?)" if args["worn"] else "DELETE FROM worn WHERE day = ? AND garment_id = ?",
                 (args["date"], args["id"]))


def _delete_garment(conn, args, old, today):
    days = [row[0] for row in conn.execute("SELECT day FROM worn WHERE garment_id = ? ORDER BY day", (args["id"],))]
    wardrobe.delete("garments", args["id"])
    return args["id"], {**old, "worn_days": days}  # The days go with the garment, so the history keeps them.


def _set_weight(conn, args, old, today):
    before = conn.execute("SELECT id, day AS date, weight_kg FROM fitness_weights WHERE day = ?", (args["date"],)).fetchone()
    return fitness.set_weight(conn, args["date"], args["weight_kg"]), dict(before) if before else None


def _fitness(change, table: str):
    """One change in 训练, with the reason in both languages when it cannot be made."""
    def run(conn, args, old, today):
        try:
            if change is fitness.create:
                return fitness.create(conn, table, args), None
            fitness.delete(conn, table, args["id"]) if change is fitness.delete else fitness.edit(conn, table, args["id"], _changes(args))
        except fitness.FitnessError as error:
            raise (Refused("还有计划或训练记录在用这个动作，不能删除。", "A plan or a workout still uses this exercise, so it cannot be deleted.") if str(error) == "used" else
                   Refused("里面有一个动作已不存在，请重新选择。", "One of these exercises no longer exists. Choose another one.")) from None
    return run


def _changes(args: dict) -> dict:
    return {key: value for key, value in args.items() if key != "id"}


# Each returns (id, record before the change), or nothing when both are those of args["id"].
HANDLERS = {
    "cellar.add_bottle": _add_bottle,
    "cellar.edit_bottle": _edit_bottle,
    "cellar.change_qty": _change_qty,
    "cellar.delete_bottle": lambda conn, args, old, today: cellar.delete_bottle(args["id"]) and None,
    "cellar.add_location": _location,
    "cellar.edit_location": _location,
    "dining.add_restaurant": _restaurant, "dining.edit_restaurant": _restaurant,
    "dining.delete_restaurant": lambda conn, args, old, today: dining.delete_restaurant(args["id"]),
    "dining.add_visit": _add_visit,
    "dining.edit_visit": lambda conn, args, old, today: dining.edit_visit(args["id"], _changes(args)),
    "dining.delete_visit": lambda conn, args, old, today: dining.delete_visit(args["id"]),
    "travel.add_trip": lambda conn, args, old, today: (travel.create_trip(args), None),
    "travel.edit_trip": _edit_trip,
    "travel.delete_trip": lambda conn, args, old, today: travel.delete_trip(args["id"]),
    "travel.add_stop": lambda conn, args, old, today: (travel.add_manual_stop(
        args["trip_id"], args["city"], args["country_code"], args.get("arrive"), args.get("depart")), None),
    "travel.delete_stop": lambda conn, args, old, today: travel.delete_stop(args["id"]),
    "travel.add_wish": lambda conn, args, old, today: (travel.add_wish(args), None),
    "travel.edit_wish": lambda conn, args, old, today: travel.edit_wish(args["id"], _changes(args)),
    "travel.delete_wish": lambda conn, args, old, today: travel.delete_wish(args["id"]),
    "remind.add_reminder": _add_reminder,
    "remind.edit_reminder": _edit_reminder,
    "remind.set_done": _set_done,
    "remind.delete_reminder": lambda conn, args, old, today: remind.delete(args["id"]),
    "remind.move_day": _move_day,
    "remind.skip_day": _skip_day,
    "remind.pause": _pause,
    "remind.set_busy": _set_busy,
    "remind.add_goal": lambda conn, args, old, today: (remind.add_goal(args), None),
    "remind.edit_goal": lambda conn, args, old, today: remind.edit_goal(args["id"], _changes(args)),
    "remind.delete_goal": lambda conn, args, old, today: remind.delete_goal(args["id"]),
    "remind.add_topic": lambda conn, args, old, today: (remind.add_topic(args["goal_id"], args["name"], args.get("pct", 0)), None),
    "remind.edit_topic": lambda conn, args, old, today: remind.edit_topic(args["id"], _changes(args)),
    "remind.delete_topic": lambda conn, args, old, today: remind.delete_topic(args["id"]),
    "cards.add_card": _add_card,
    "cards.edit_card": lambda conn, args, old, today: cards.edit_card(args["id"], _changes(args)),
    "cards.set_paid": _set_paid,
    "cards.delete_card": lambda conn, args, old, today: cards.delete_card(args["id"]),
    "signals.record_day": _record_day,
    "signals.delete_day": _delete_day,
    "news.add_note": lambda conn, args, old, today: (news.create_local_item(args["title"], args["summary"]), None),
    "news.edit_note": _edit_note,
    "news.delete_item": lambda conn, args, old, today: news.delete_item(args["id"]),
    "wardrobe.add_garment": lambda conn, args, old, today: (wardrobe.create("garments", args), None),
    "wardrobe.edit_garment": lambda conn, args, old, today: wardrobe.edit("garments", args["id"], _changes(args)),
    "wardrobe.delete_garment": _delete_garment,
    "wardrobe.add_belonging": lambda conn, args, old, today: (wardrobe.create("belongings", args), None),
    "wardrobe.edit_belonging": lambda conn, args, old, today: wardrobe.edit("belongings", args["id"], _changes(args)),
    "wardrobe.delete_belonging": lambda conn, args, old, today: wardrobe.delete("belongings", args["id"]),
    "wardrobe.wear": _wear,
    **{f"training.{word}_{name}": _fitness(change, table) for word, change in (("add", fitness.create), ("edit", fitness.edit), ("delete", fitness.delete))
       for name, table in (("plan", "fitness_plans"), ("workout", "fitness_workouts"), ("exercise", "fitness_exercises"))},
    "training.set_weight": _set_weight,
    "training.delete_weight": lambda conn, args, old, today: fitness.delete(conn, "fitness_weights", args["id"]),
}


def apply(conn, module: str, action: str, args, source: str, request_id: str | None = None, **extra):
    """Check, carry out and record one change. Return its id and the args as stored."""
    today = date.today()
    clean = check_args(module, action, args, today)
    old = None
    for field in find(module, action)["fields"]:
        if field["type"] == "ref" and clean.get(field["key"]) is not None:
            found = record(conn, field["ref"], clean[field["key"]])
            if field["key"] in {"id", "date"}:
                old = found
    identifier, before = HANDLERS[f"{module}.{action}"](conn, clean, old, today, **extra) or (clean["id"], old)
    conn.execute(
        "INSERT INTO phone_changes (request_id, at, source, module, action, args, before, result) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (request_id, cellar.utc_now(), source, module, action, json.dumps(clean, ensure_ascii=False),
         json.dumps(before, ensure_ascii=False) if before else None, json.dumps(identifier)))
    return identifier, clean
