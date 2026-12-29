"""The two short notations a plan and a workout are stored in, readable by a person, an app and an AI.

A workout has one line per exercise:      squat: w40x8 60x8@2 60x8@1 60x7
    60x8     60 kg, 8 times          12        12 times           45s     45 seconds
    20x40s   20 kg for 40 seconds    5.2km/31min, 5km, 30min      cardio
    w in front: a warm-up. @2 behind: two more would have been possible.
A plan has its days, then their exercises: # 推 | mon thu
                                           bench_press 3x8-12 rest 90
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import NamedTuple

LIBRARY = {item["id"]: item for item in json.loads((Path(__file__).parent / "exercises.json").read_text(encoding="utf-8"))}
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MUSCLES = {"quads": "大腿前侧", "hamstrings": "大腿后侧", "glutes": "臀", "calves": "小腿", "chest": "胸", "back": "背", "shoulders": "肩",
           "biceps": "二头", "triceps": "三头", "forearms": "前臂", "core": "核心", "lower_back": "下背", "cardio": "有氧", "mobility": "拉伸"}
MOST_LINES, MOST_SETS, MOST_DAYS, MOST_ITEMS = 40, 30, 14, 30

_NUMBER = r"[0-9]{1,5}(?:\.[0-9]{1,2})?"
_SET = re.compile(rf"(?P<warm>w)?(?:(?:(?P<kg>{_NUMBER})x)?(?P<count>[0-9]{{1,5}})(?P<s>s)?|(?P<km>{_NUMBER})km(?:/(?P<with>{_NUMBER})min)?|(?P<min>{_NUMBER})min)(?:@(?P<left>[0-5]))?")
_ITEM = re.compile(rf"(?P<key>\S+) (?P<sets>[0-9]{{1,2}})x(?P<low>{_NUMBER})(?:-(?P<high>{_NUMBER}))?(?P<unit>s|min|km)?(?: rest (?P<rest>[0-9]{{1,3}}))?")


class Set(NamedTuple):
    kg: float | None = None
    reps: int | None = None
    seconds: int | None = None
    km: float | None = None
    minutes: float | None = None
    left: int | None = None      # how many more would have been possible
    warmup: bool = False


class Item(NamedTuple):
    exercise: str
    sets: int
    low: float
    high: float
    unit: str                    # "" for repetitions, else s, min or km
    rest: int | None


class Day(NamedTuple):
    name: str
    weekdays: tuple[int, ...]
    items: tuple[Item, ...]


def known(key: str) -> bool:
    return key in LIBRARY or re.fullmatch(r"own-[1-9][0-9]{0,14}", key) is not None


def own_ids(text: str) -> set[int]:
    """The owner's own exercises used in a plan or a workout that was already checked."""
    return {int(number) for number in re.findall(r"^own-([0-9]+)[: ]", text, re.MULTILINE)}


def _plain(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _set(text: str) -> Set | None:
    match = _SET.fullmatch(text)
    if match is None:
        return None
    number = lambda name: float(match[name]) if match[name] else None
    count, timed = int(match["count"]) if match["count"] else None, bool(match["s"])
    made = Set(number("kg"), None if timed else count, count if timed else None, number("km"), number("min" if match["min"] else "with"),
               int(match["left"]) if match["left"] else None, bool(match["warm"]))
    fits = ((made.kg or 0) <= 1000 and (made.reps or 0) <= 1000 and (made.seconds or 0) <= 36000 and (made.km or 0) <= 1000
            and (made.minutes or 0) <= 1440 and made.seconds != 0 and made.minutes != 0)
    return made if fits else None


def write_set(one: Set) -> str:
    if one.km is not None:
        body = f"{_plain(one.km)}km" + (f"/{_plain(one.minutes)}min" if one.minutes else "")
    elif one.minutes is not None:
        body = f"{_plain(one.minutes)}min"
    else:
        body = (f"{_plain(one.kg)}x" if one.kg is not None else "") + (f"{one.seconds}s" if one.seconds is not None else str(one.reps))
    return ("w" if one.warmup else "") + body + (f"@{one.left}" if one.left is not None else "")


def read_sets(text: str) -> list[tuple[str, list[Set]]] | None:
    """Every exercise of a workout with its sets, or None when the text does not follow the notation."""
    found = []
    for line in filter(None, (line.strip() for line in text.split("\n"))):
        key, colon, rest = line.partition(":")
        sets = [_set(part) for part in rest.split()]
        if not colon or not known(key) or not 1 <= len(sets) <= MOST_SETS or None in sets:
            return None
        found.append((key, sets))
    return found if 1 <= len(found) <= MOST_LINES else None


def write_sets(lines) -> str:
    return "\n".join(f"{key}: {' '.join(map(write_set, sets))}" for key, sets in lines)


def read_days(text: str) -> list[Day] | None:
    days, taken = [], set()
    for line in filter(None, (" ".join(line.split()) for line in text.split("\n"))):
        if line.startswith("#"):
            name, bar, on = line[1:].partition("|")
            names = on.split()
            weekdays = tuple(sorted({WEEKDAYS.index(day) for day in names if day in WEEKDAYS}))
            # A weekday belongs to one day of the plan, or nobody could say what to do on it.
            if not 1 <= len(name.strip()) <= 40 or len(weekdays) != len(names) or bar and not names or taken & set(weekdays):
                return None
            taken |= set(weekdays)
            days.append((name.strip(), weekdays, []))
            continue
        match = _ITEM.fullmatch(line)
        if match is None or not days or not known(match["key"]):
            return None
        low = float(match["low"])
        high = float(match["high"] or low)
        sets, rest = int(match["sets"]), int(match["rest"]) if match["rest"] else None
        whole = (match["unit"] or "") in ("min", "km") or low == int(low) and high == int(high)
        if not 1 <= sets <= 20 or not 0 < low <= high <= 1000 or not whole or (rest or 0) > 900:
            return None
        days[-1][2].append(Item(match["key"], sets, low, high, match["unit"] or "", rest))
    if not 1 <= len(days) <= MOST_DAYS or not all(1 <= len(items) <= MOST_ITEMS for _, _, items in days):
        return None
    return [Day(name, weekdays, tuple(items)) for name, weekdays, items in days]


def write_days(days) -> str:
    lines = []
    for day in days:
        lines.append(f"# {day.name}" + (f" | {' '.join(WEEKDAYS[number] for number in day.weekdays)}" if day.weekdays else ""))
        lines += [f"{item.exercise} {item.sets}x{_plain(item.low)}" + (f"-{_plain(item.high)}" if item.high != item.low else "") + item.unit
                  + (f" rest {item.rest}" if item.rest is not None else "") for item in day.items]
    return "\n".join(lines)


def tidy(kind: str, text: str) -> str | None:
    """The one way a plan ('days') or a workout ('sets') is written, or None when it does not follow the notation."""
    read, write = (read_days, write_days) if kind == "days" else (read_sets, write_sets)
    found = read(text)
    return None if found is None else write(found)


def weekly_sets(workouts: list[str], muscle_of) -> dict[str, int]:
    """Working sets for each main muscle. Warm-ups and sets without one full repetition do not count."""
    counted: dict[str, int] = {}
    for text in workouts:
        for key, sets in read_sets(text) or ():
            muscle = muscle_of(key)
            if muscle and muscle not in ("cardio", "mobility"):
                counted[muscle] = counted.get(muscle, 0) + sum(not one.warmup and one.reps != 0 for one in sets)
    return counted
