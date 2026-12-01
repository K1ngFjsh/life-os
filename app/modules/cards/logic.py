"""Due-date logic for credit cards. Pure functions, no I/O — fully unit-tested.

A card is due on `due_day` every month (clamped to the month's last day, so
day 31 means 30 Apr / 28 or 29 Feb). A cycle is "settled" once a payment row
exists for that exact due date. Cycles before the card was added are ignored.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from typing import Iterable, Literal

Status = Literal["overdue", "due_today", "soon", "ok"]


@dataclass(frozen=True)
class CardStatus:
    status: Status
    due_date: date        # the cycle this status is about (oldest unpaid, or next upcoming)
    days: int             # overdue: days late (>0); otherwise days left (>=0)

    @property
    def alert(self) -> bool:
        return self.status != "ok"

    @property
    def label(self) -> str:
        if self.status == "overdue":
            return f"逾期 {self.days} 天"
        if self.status == "due_today":
            return "今天到期"
        return f"{self.days} 天后"

    @property
    def tone(self) -> str:
        return {"overdue": "urgent", "due_today": "urgent", "soon": "info", "ok": "neutral"}[self.status]


def due_in_month(year: int, month: int, due_day: int) -> date:
    return date(year, month, min(due_day, calendar.monthrange(year, month)[1]))


def _shift(year: int, month: int, delta: int) -> tuple[int, int]:
    m = year * 12 + (month - 1) + delta
    return m // 12, m % 12 + 1


LOOKBACK_MONTHS = 12


def cycles_around(today: date, due_day: int) -> list[date]:
    """Due dates from LOOKBACK_MONTHS ago through next month, oldest first."""
    return [due_in_month(*_shift(today.year, today.month, d), due_day)
            for d in range(-LOOKBACK_MONTHS, 2)]


def card_status(today: date, due_day: int, remind_days: int,
                paid: Iterable[date], since: date) -> CardStatus:
    """Status of one card on `today`.

    `paid` = due dates already settled; `since` = the date the card was added
    (cycles before it are never reported overdue).
    """
    settled = set(paid)
    cycles = cycles_around(today, due_day)
    overdue = [d for d in cycles if since <= d < today and d not in settled]
    if overdue:
        d = overdue[0]
        return CardStatus("overdue", d, (today - d).days)
    later = [d for d in cycles if d >= today and d not in settled]
    upcoming = later[0] if later else due_in_month(*_shift(today.year, today.month, 2), due_day)
    left = (upcoming - today).days
    if left == 0:
        return CardStatus("due_today", upcoming, 0)
    if left <= remind_days:
        return CardStatus("soon", upcoming, left)
    return CardStatus("ok", upcoming, left)


def has_long_digit_run(text: str | None, limit: int = 8) -> bool:
    """True if `text` holds more than `limit` digits in a row (ignoring spaces/dashes) —
    i.e. something that looks like a full card number."""
    if not text:
        return False
    run = 0
    for ch in text:
        if ch.isdigit():
            run += 1
            if run > limit:
                return True
        elif ch not in " -":
            run = 0
    return False
