"""Store daily signal observations in the explicitly selected space."""
from __future__ import annotations

import math
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone

from app import db


@dataclass(frozen=True)
class Day:
    date: date
    exposure: int
    close: float | None = None
    sma200: float | None = None
    flip_level: float | None = None


def _number(value: float | None) -> float | None:
    if value is None:
        return None
    if type(value) not in (int, float):
        raise ValueError("Signal measurements must be finite numbers or None.")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError("Signal measurement is outside the supported range.") from exc
    if not math.isfinite(number):
        raise ValueError("Signal measurements must be finite numbers or None.")
    return number


def record_day(day: Day) -> bool:
    """Insert or correct a date. Return whether the stored observation changed."""
    if type(day.date) is not date:
        raise ValueError("A daily signal requires a calendar date.")
    if type(day.exposure) is not int or day.exposure not in (0, 1):
        raise ValueError("Exposure must be 0 or 1.")
    values = (day.date.isoformat(), day.exposure, _number(day.close), _number(day.sma200),
              _number(day.flip_level), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    with closing(db.get_connection()) as connection, connection:
        result = connection.execute(
            """INSERT INTO signal_days (date, exposure, close, sma200, flip_level, seen_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(date) DO UPDATE SET
                   exposure = excluded.exposure, close = excluded.close,
                   sma200 = excluded.sma200, flip_level = excluded.flip_level
               WHERE (signal_days.exposure, signal_days.close, signal_days.sma200, signal_days.flip_level)
                     IS NOT (excluded.exposure, excluded.close, excluded.sma200, excluded.flip_level)""",
            values,
        )
        return result.rowcount == 1


def delete_day(day: date) -> None:
    with closing(db.get_connection()) as connection, connection:
        connection.execute("DELETE FROM signal_days WHERE date = ?", (day.isoformat(),))


def history(limit: int = 60) -> list[dict]:
    """Read stored days newest first. An absent database is never created by this query."""
    if type(limit) is not int or limit < 0:
        raise ValueError("History limit must be a nonnegative integer.")
    uri = db.db_path().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute("SELECT * FROM signal_days ORDER BY date DESC LIMIT ?", (limit,))
        return [dict(row) for row in rows]
