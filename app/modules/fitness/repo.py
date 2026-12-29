"""Plans, workouts, own exercises and body weight. Call the changes inside db.transaction()."""
from __future__ import annotations

from contextlib import closing
from datetime import date, timedelta

from app import db
from app.modules.cellar.repo import utc_now
from app.modules.fitness import logic

COLUMNS = {
    "fitness_plans": ("name", "days", "active", "note"),
    "fitness_workouts": ("day", "name", "plan_id", "sets", "minutes", "feeling", "note"),
    "fitness_exercises": ("name", "muscle", "equipment", "measure", "note"),
}


class FitnessError(ValueError):
    """The change cannot be made."""


def _values(conn, table: str, given: dict) -> dict:
    data = {"day" if key == "date" else key: value for key, value in given.items()}
    data = {key: data[key] for key in COLUMNS[table] if key in data}
    own = logic.own_ids(data.get("days") or data.get("sets") or "")
    if own - {row["id"] for row in conn.execute("SELECT id FROM fitness_exercises")}:
        raise FitnessError("own")
    if data.get("active"):
        conn.execute("UPDATE fitness_plans SET active = 0 WHERE active = 1")  # One plan is followed at a time.
    return data


def create(conn, table: str, given: dict) -> int:
    now = utc_now()
    data = {**_values(conn, table, given), "created_at": now, "updated_at": now}
    return conn.execute(f"INSERT INTO {table} ({', '.join(data)}) VALUES ({', '.join('?' * len(data))})", tuple(data.values())).lastrowid


def edit(conn, table: str, row_id: int, given: dict) -> None:
    data = {**_values(conn, table, given), "updated_at": utc_now()}
    conn.execute(f"UPDATE {table} SET {', '.join(key + ' = ?' for key in data)} WHERE id = ?", (*data.values(), row_id))


def delete(conn, table: str, row_id: int) -> None:
    if table == "fitness_exercises":
        texts = [row[0] for row in conn.execute("SELECT days FROM fitness_plans UNION ALL SELECT sets FROM fitness_workouts")]
        if any(row_id in logic.own_ids(text) for text in texts):
            raise FitnessError("used")
    conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))


def set_weight(conn, day: str, weight_kg: float) -> int:
    now = utc_now()
    conn.execute("INSERT INTO fitness_weights (day, weight_kg, created_at, updated_at) VALUES (?, ?, ?, ?) ON CONFLICT (day) DO UPDATE SET "
                 "weight_kg = excluded.weight_kg, updated_at = excluded.updated_at", (day, weight_kg, now, now))
    return conn.execute("SELECT id FROM fitness_weights WHERE day = ?", (day,)).fetchone()[0]


WEEKLY_SETS = 10   # ACSM 2026 for muscle growth: about 10 sets for each muscle group a week
FEELINGS = {"easy": "轻松", "right": "刚好", "hard": "吃力"}


def _words(one: logic.Set) -> str:
    text = logic.write_set(one._replace(left=None, warmup=False)).replace("x", " kg × ", 1 if one.kg is not None else 0).replace("min", " 分钟")
    text = text[:-1] + " 秒" if one.seconds is not None else text.replace("km", " 公里").replace("/", "，")
    return ("热身 " if one.warmup else "") + text + (" 次" if one.reps is not None else "")


def page(today: date) -> dict:
    """What the web page shows, with names in place of the short notation."""
    with closing(db.get_connection()) as conn:
        own = {f"own-{row['id']}": dict(row) for row in conn.execute("SELECT id, name, muscle FROM fitness_exercises")}
        plan = conn.execute("SELECT * FROM fitness_plans WHERE active = 1").fetchone()
        plans = conn.execute("SELECT count(*) FROM fitness_plans").fetchone()[0]
        workouts = [dict(row) for row in conn.execute("SELECT * FROM fitness_workouts ORDER BY day DESC, id DESC LIMIT 60")]
        week = [row["sets"] for row in conn.execute("SELECT sets FROM fitness_workouts WHERE day > ? AND day <= ?",
                                                    ((today - timedelta(days=7)).isoformat(), today.isoformat()))]
        weight = conn.execute("SELECT day, weight_kg FROM fitness_weights ORDER BY day DESC LIMIT 1").fetchone()

    def name(key: str) -> str:
        return logic.LIBRARY[key]["name"]["zh"] if key in logic.LIBRARY else own.get(key, {}).get("name", key)

    muscles = logic.weekly_sets(week, lambda key: logic.LIBRARY[key]["muscle"] if key in logic.LIBRARY else own.get(key, {}).get("muscle"))
    days = [{"name": day.name, "when": "、".join("周" + "一二三四五六日"[number] for number in day.weekdays), "items": [
        {"name": name(item.exercise), "sets": item.sets, "target": f"{item.low:g}" + (f" 至 {item.high:g}" if item.high != item.low else "")
         + {"": " 次", "s": " 秒", "min": " 分钟", "km": " 公里"}[item.unit]} for item in day.items]} for day in logic.read_days(plan["days"]) or ()] if plan else []
    return {"plan": plan, "plans": plans, "days": days, "weight": weight, "goal": WEEKLY_SETS,
            "muscles": sorted(((logic.MUSCLES.get(muscle, muscle), count) for muscle, count in muscles.items()), key=lambda row: -row[1]),
            "workouts": [{**row, "feeling": FEELINGS.get(row["feeling"]), "lines": [
                (name(key), "、".join(map(_words, sets))) for key, sets in logic.read_sets(row["sets"]) or ()]} for row in workouts]}
