"""Local recurring reminders, week plans and occurrence feedback."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta, timezone

from app import db
from app.modules.remind import logic


def create_daily(title: str, start: date) -> int:
    with closing(db.get_connection()) as conn, conn:
        row = conn.execute(
            "INSERT INTO remind_items (title, kind, every_days, start_date, created_at) "
            "VALUES (?, 'repeat', 1, ?, ?)",
            (title, start.isoformat(), datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        return row.lastrowid


def _history(conn, item_id):
    events = {date.fromisoformat(r["occ_date"]): dict(r) for r in
              conn.execute("SELECT * FROM remind_events WHERE item_id = ?", (item_id,))}
    moves = {date.fromisoformat(r["from_date"]): date.fromisoformat(r["to_date"]) for r in
             conn.execute("SELECT from_date, to_date FROM remind_moves WHERE item_id = ?", (item_id,))}
    pauses = [(date.fromisoformat(r["paused_on"]), logic.d(r["resumed_on"])) for r in conn.execute(
        "SELECT paused_on, resumed_on FROM remind_pauses WHERE item_id = ? ORDER BY paused_on", (item_id,)
    )]
    return events, moves, pauses


def week_plan(first: date, today: date) -> dict:
    last = first + timedelta(days=6)
    days = {first + timedelta(days=i): [] for i in range(7)}
    with closing(db.get_connection()) as conn:
        for row in conn.execute("SELECT * FROM remind_items WHERE kind = 'repeat' AND archived = 0 ORDER BY title, id"):
            item = dict(row)
            events, moves, pauses = _history(conn, item["id"])
            # Include a later occurrence moved into this week.
            until = max([last] + [key for key, day in moves.items() if first <= day <= last])
            for occurrence, status in logic.states(item, until, today, events, moves, pauses):
                if occurrence.day in days:
                    days[occurrence.day].append((item, occurrence, status))
        for row in conn.execute(
            "SELECT id, kind, title, due_date, due_time, done_at FROM remind_items "
            "WHERE kind = 'once' AND archived = 0 AND due_date BETWEEN ? AND ? ORDER BY due_time, title, id",
            (first.isoformat(), last.isoformat()),
        ):
            day = logic.d(row["due_date"])
            if day in days:
                occurrence = logic.Occ(day, day, None)
                status = "d" if row["done_at"] else ("m" if day < today else "t" if day == today else "f")
                days[day].append((dict(row), occurrence, status))
    return days


def set_done(item_id: int, key: date, today: date, done: bool, first: date) -> bool:
    if not 1 <= item_id < 2**63:
        return False
    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM remind_items WHERE id = ? AND archived = 0", (item_id,)).fetchone()
        if row is None:
            return False
        if row["kind"] == "once":
            if key.isoformat() != row["due_date"] or not first <= key <= min(today, first + timedelta(days=6)):
                return False
            timestamp = (row["done_at"] or datetime.now(timezone.utc).isoformat(timespec="seconds")) if done else None
            conn.execute("UPDATE remind_items SET done_at = ? WHERE id = ?", (timestamp, item_id))
            return True
        events, moves, pauses = _history(conn, item_id)
        actual = moves.get(key, key)
        if not first <= actual <= min(today, first + timedelta(days=6)):
            return False
        occurrences = logic.scheduled(dict(row), key, events, moves, pauses)
        if not occurrences or occurrences[-1].occ != key:
            return False
        if done:
            conn.execute(
                "INSERT INTO remind_events (item_id, occ_date, status, done_on, at) VALUES (?, ?, 'done', ?, ?) "
                "ON CONFLICT(item_id, occ_date) DO UPDATE SET status='done', done_on=excluded.done_on, at=excluded.at "
                "WHERE remind_events.status <> 'done'",
                (item_id, key.isoformat(), actual.isoformat(), datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
        else:
            conn.execute("DELETE FROM remind_events WHERE item_id = ? AND occ_date = ? AND status = 'done'",
                         (item_id, key.isoformat()))
        return True
