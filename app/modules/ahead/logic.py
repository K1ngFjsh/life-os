"""Find a pattern in past records and test it on them, without reading a database or clock.

A pattern may speak only after it has guessed the later records from the earlier ones, at least as well as a simple guess.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from math import ceil
from statistics import mean, median

# First choices, to be adjusted with real use.
BEFORE = 2       # cases a guess needs before it
TESTS = 2        # guesses that must have been checked, so nothing speaks before four cases
SHARE = 2 / 3    # how often it must have been right
RECENT = 8       # older cases say little about today's habits
SOON = 30        # days ahead that a wine running out is worth saying


@dataclass(frozen=True)
class Check:
    """How the guesses did on records they had not seen."""
    right: int
    total: int
    simple: int  # how often the simple guess was right on the same records

    @property
    def holds(self) -> bool:
        return self.total >= TESTS and self.right >= SHARE * self.total and self.right >= self.simple


def check(cases: list, guess, simple, right) -> Check:
    """Hide each later case, guess it from the ones before it, then look."""
    tried = [(cases[:index], case) for index, case in enumerate(cases) if index >= BEFORE]
    return Check(sum(right(guess(past), case) for past, case in tried), len(tried), sum(right(simple(past), case) for past, case in tried))


# 节奏: how long a wine lasts

@dataclass(frozen=True)
class Pace:
    gap: float          # days between two openings
    each: float         # bottles at a time
    out: date           # when the last bottle goes at this pace
    times: int
    check: Check


def pace(opened: dict[date, int], left: int, today: date) -> Pace | None:
    """`opened` counts bottles by day. The simple guess is that the next wait is as long as the last one."""
    days = sorted(day for day in opened if day <= today)[-RECENT - 1:]
    gaps = [(second - first).days for first, second in zip(days, days[1:])]
    found = check(gaps, median, lambda past: past[-1], lambda guess, gap: abs(guess - gap) <= max(2, guess / 2))
    if not found.holds or left < 1:
        return None
    gap, each = median(gaps), mean(opened[day] for day in days)
    out = max(today, days[-1] + timedelta(days=round(ceil(left / each) * gap)))
    # A habit that has stopped says nothing about the bottles that are left.
    if (today - days[-1]).days > 2 * gap + 2 or (out - today).days > SOON:
        return None
    return Pace(gap, each, out, len(days), found)


# 先后: how late a chore is usually done

@dataclass(frozen=True)
class Late:
    days: int
    times: int          # of the recent times, how many were late
    total: int
    check: Check


def late(delays: list[int]) -> Late | None:
    """`delays` are days after the planned day, oldest first. The simple guess is that it is done on time.

    One day is not counted as late, because it may only have been ticked off the next morning.
    """
    delays = delays[-RECENT:]
    found = check(delays, median, lambda past: 0, lambda guess, delay: abs(guess - delay) <= 1)
    if not found.holds or median(delays) < 2:
        return None
    return Late(round(median(delays)), sum(delay >= 2 for delay in delays), len(delays), found)


# 同样场合: whether something was needed the other times

def habit(cases: list[bool]) -> tuple[int, int, Check] | None:
    """Return (times, of, check) when it usually is so. The simple guess is the same as last time."""
    cases = cases[-RECENT:]
    found = check(cases, _usually, lambda past: past[-1], lambda guess, case: guess == case)
    return (sum(cases), len(cases), found) if found.holds and _usually(cases) else None


def _usually(cases: list[bool]) -> bool:
    return sum(cases) >= SHARE * len(cases)


def warmth(low: float) -> int:
    """The warmth level of a garment (1 to 5) for the lowest temperature. A first guess, not a tested scale."""
    return 5 if low < 3 else 4 if low < 10 else 3 if low < 17 else 2 if low < 23 else 1


# 活动: what a trip is for beyond its purpose, read from the words the owner wrote

@dataclass(frozen=True)
class Activity:
    name: str
    said: str                       # words that name it in a trip
    needs: tuple[tuple[str, str], ...]  # what it usually takes, and the words that find it in the closet
    cold: bool = False


# A short common list, not learned from the owner. Each word is a pattern, so that "ski" is not found in "whisky".
ACTIVITIES = (
    Activity("滑雪", r"滑雪|雪场|(?<![a-z])(ski|skiing|snowboard|snowboarding)(?![a-z])", (
        ("滑雪外套", r"滑雪服|滑雪外套|滑雪衣|雪服|ski (jacket|coat)|snow jacket"),
        ("滑雪裤", r"滑雪裤|雪裤|ski pants|snow pants"),
        ("保暖内层", r"保暖内|速干内|thermal|base layer"),
        ("滑雪手套", r"手套|gloves?|mittens?"),
        ("雪镜", r"雪镜|护目镜|goggles?"),
        ("头盔", r"头盔|helmet"),
        ("厚袜", r"滑雪袜|厚袜|羊毛袜|(ski|wool|thick) socks?")), cold=True),
    Activity("下水", r"海边|海滩|海岛|游泳|潜水|浮潜|冲浪|(?<![a-z])(beach|swim|swimming|diving|snorkell?ing|surfing)(?![a-z])", (
        ("泳衣", r"泳衣|泳裤|比基尼|swim(suit|wear| shorts)|bikini"),
        ("防晒", r"防晒|遮阳|sun ?(screen|block|hat)"),
        ("拖鞋或凉鞋", r"拖鞋|凉鞋|sandals?|flip.?flops?|slippers?"))),
    Activity("徒步", r"徒步|登山|爬山|露营|(?<![a-z])(hike|hiking|trek|trekking|camping)(?![a-z])", (
        ("徒步鞋", r"徒步鞋|登山鞋|hiking (shoes|boots)"),
        ("防风或防雨外套", r"冲锋衣|防风|雨衣|shell jacket|rain ?(coat|jacket)|windbreaker"),
        ("双肩包", r"双肩包|背包|backpack|rucksack"))),
)


def activity(text: str) -> Activity | None:
    return next((item for item in ACTIVITIES if re.search(item.said, text, re.IGNORECASE)), None)


def named(pattern: str, name: str) -> bool:
    return re.search(pattern, name, re.IGNORECASE) is not None
