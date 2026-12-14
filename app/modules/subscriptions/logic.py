"""Exact subscription prices and recurrence dates, independent of storage and clocks."""
import re
from collections.abc import Iterator
from datetime import date, timedelta

from app.modules.cards.logic import due_in_month

FREQUENCIES = {
    "weekly": "每周", "biweekly": "每两周", "monthly": "每月",
    "quarterly": "每季度", "semiannual": "每半年", "yearly": "每年",
}
_DAYS = {"weekly": 7, "biweekly": 14}
_MONTHS = {"monthly": 1, "quarterly": 3, "semiannual": 6, "yearly": 12}
CURRENCIES = {
    "SGD": 2, "USD": 2, "CNY": 2, "HKD": 2, "EUR": 2,
    "GBP": 2, "JPY": 0, "AUD": 2, "TWD": 2, "CAD": 2,
}


def parse_amount(value: str, currency: str) -> int:
    """Parse plain decimal input without rounding or converting through floats."""
    if currency not in CURRENCIES:
        raise ValueError("请选择支持的币种。")
    precision = CURRENCIES[currency]
    text = value.strip()
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", text):
        raise ValueError("请填写正数金额，整数部分最多 9 位，小数部分最多 2 位。")
    whole, _, fraction = text.partition(".")
    if len(fraction) > precision:
        raise ValueError("日元金额须为整数。")
    minor = int(whole + fraction.ljust(precision, "0"))
    if not minor:
        raise ValueError("每期金额须大于零。")
    return minor


def format_amount(minor: int, currency: str) -> str:
    precision = CURRENCIES[currency]
    if not precision:
        return f"{minor:,}"
    whole, fraction = divmod(minor, 10**precision)
    return f"{whole:,}.{fraction:0{precision}d}"


def _schedule(anchor: date, frequency: str, start: date) -> Iterator[date]:
    """Jump to the first relevant cycle, retaining the original billing day."""
    start = max(start, anchor)
    if frequency in _DAYS:
        days = _DAYS[frequency]
        due = start + timedelta(days=(anchor - start).days % days)
        while True:
            yield due
            due += timedelta(days=days)

    if frequency not in _MONTHS:
        raise ValueError("请选择有效的扣款频率。")
    months = _MONTHS[frequency]
    elapsed = (start.year - anchor.year) * 12 + start.month - anchor.month
    offset = elapsed - elapsed % months
    while True:
        years, month = divmod(anchor.month - 1 + offset, 12)
        due = due_in_month(anchor.year + years, month + 1, anchor.day)
        if due >= start:
            yield due
        offset += months


def next_due(anchor: date, frequency: str, today: date) -> date:
    return next(_schedule(anchor, frequency, today))


def occurrences(anchor: date, frequency: str, start: date, end: date) -> list[date]:
    """Return all planned charges in the closed interval [start, end]."""
    dates = []
    for due in _schedule(anchor, frequency, start):
        if due > end:
            break
        dates.append(due)
    return dates
