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


def create(title: str, repeat: str, day: date, *, time: str | None = None, weekdays: list[int] | None = None,
           end: date | None = None, note: str | None = None) -> int:
    """Add a reminder that happens once, every day, or on chosen days of the week."""
    values = {"title": title, "note": note, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if repeat == "once":
        values |= {"kind": "once", "due_date": day.isoformat(), "due_time": time}
    else:
        values |= {"kind": "repeat", "start_date": day.isoformat(), "end_date": end and end.isoformat(), "time": time}
        values |= {"every_days": 1} if repeat == "daily" else {"weekdays": ",".join(map(str, weekdays))}
    with closing(db.get_connection()) as conn, conn:
        return conn.execute(f"INSERT INTO remind_items ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                            tuple(values.values())).lastrowid


def edit(item_id: int, changes: dict) -> None:
    """Change only the given columns. A single reminder moved to another day is no longer done."""
    with closing(db.get_connection()) as conn, conn:
        if "due_date" in changes:
            conn.execute("UPDATE remind_items SET done_at = NULL WHERE id = ? AND due_date IS NOT ?",
                         (item_id, changes["due_date"]))
        db.update_row(conn, "remind_items", item_id, changes)


def delete(item_id: int) -> None:
    """Delete a reminder. The schema removes its feedback, moves and pauses with it."""
    with closing(db.get_connection()) as conn, conn:
        conn.execute("DELETE FROM remind_items WHERE id = ?", (item_id,))


def _history(conn, item_id):
    events = {date.fromisoformat(r["occ_date"]): dict(r) for r in
              conn.execute("SELECT * FROM remind_events WHERE item_id = ?", (item_id,))}
    moves = {date.fromisoformat(r["from_date"]): date.fromisoformat(r["to_date"]) for r in
             conn.execute("SELECT from_date, to_date FROM remind_moves WHERE item_id = ?", (item_id,))}
    pauses = [(date.fromisoformat(r["paused_on"]), logic.d(r["resumed_on"])) for r in conn.execute(
        "SELECT paused_on, resumed_on FROM remind_pauses WHERE item_id = ? ORDER BY paused_on", (item_id,)
    )]
    return events, moves, pauses


def _histories(conn) -> dict:
    """The same as _history for every reminder, in three queries."""
    found = {}
    def of(item_id):
        return found.setdefault(item_id, ({}, {}, []))
    for row in conn.execute("SELECT * FROM remind_events"):
        of(row["item_id"])[0][date.fromisoformat(row["occ_date"])] = dict(row)
    for row in conn.execute("SELECT * FROM remind_moves"):
        of(row["item_id"])[1][date.fromisoformat(row["from_date"])] = date.fromisoformat(row["to_date"])
    for row in conn.execute("SELECT * FROM remind_pauses ORDER BY paused_on"):
        of(row["item_id"])[2].append((date.fromisoformat(row["paused_on"]), logic.d(row["resumed_on"])))
    return found


def week_plan(first: date, today: date, length: int = 7) -> dict:
    last = first + timedelta(days=length - 1)
    days = {first + timedelta(days=i): [] for i in range(length)}
    with closing(db.get_connection()) as conn:
        histories = _histories(conn)
        for row in conn.execute("SELECT * FROM remind_items WHERE kind = 'repeat' AND archived = 0 ORDER BY title, id"):
            item = dict(row)
            events, moves, pauses = histories.get(item["id"], ({}, {}, []))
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


def overdue(before: date) -> list[dict]:
    """List reminders for a single day before the given one that were never done, oldest first."""
    with closing(db.get_connection()) as conn:
        return [dict(row) for row in conn.execute(
            "SELECT id, title, due_date, due_time FROM remind_items WHERE kind = 'once' AND archived = 0 "
            "AND done_at IS NULL AND due_date < ? ORDER BY due_date, due_time, id", (before.isoformat(),))]


def set_done(item_id: int, key: date, today: date, done: bool, first: date | None = None) -> bool:
    """Mark one occurrence, in the week that starts on `first` or, without it, on any day up to today."""
    last = min(today, first + timedelta(days=6)) if first else today
    first = first or date.min
    if not 1 <= item_id < 2**63:
        return False
    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM remind_items WHERE id = ? AND archived = 0", (item_id,)).fetchone()
        if row is None:
            return False
        if row["kind"] == "once":
            if key.isoformat() != row["due_date"] or not first <= key <= last:
                return False
            timestamp = (row["done_at"] or datetime.now(timezone.utc).isoformat(timespec="seconds")) if done else None
            conn.execute("UPDATE remind_items SET done_at = ? WHERE id = ?", (timestamp, item_id))
            return True
        events, moves, pauses = _history(conn, item_id)
        actual = moves.get(key, key)
        if not first <= actual <= last:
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
