"""Calculate recurrence dates and feedback states without reading a database or clock."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


def d(s) -> date | None:
    if s is None or s == "":
        return None
    if isinstance(s, date):
        return s
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def parse_weekdays(s: str | None) -> list[int]:
    out = set()
    for part in str(s or "").replace("，", ",").split(","):
        part = part.strip()
        if part.isdigit() and 0 <= int(part) <= 6:
            out.add(int(part))
    return sorted(out)


def snap(target: date, wds: list[int]) -> date:
    """The allowed weekday nearest to target (3 days either side always holds one); ties go earlier."""
    for off in (0, -1, 1, -2, 2, -3, 3):
        k = target + timedelta(days=off)
        if k.weekday() in wds:
            return k
    return target


def in_pause(day: date, pauses) -> bool:
    """True when `day` falls inside any pause period (paused_on ≤ day < resumed_on)."""
    for paused_on, resumed_on in pauses:
        if resumed_on is None:
            if day >= paused_on:
                return True
        elif paused_on <= day < resumed_on:
            return True
    return False


def skip_pause(day: date, pauses) -> date | None:
    """If `day` is inside a pause period, the day to resume on (None = still paused); else `day`."""
    for paused_on, resumed_on in pauses:
        if resumed_on is None:
            if day >= paused_on:
                return None
        elif paused_on <= day < resumed_on:
            return resumed_on
    return day


def has_record(day: date, events, moves) -> bool:
    """True when this occurrence has feedback (done / cancelled) or a move.

    A pause must never hide an occurrence the user already acted on, so a recorded day
    inside a pause period is still emitted; only days with no record are skipped."""
    return day in events or day in moves


@dataclass(frozen=True)
class Occ:
    occ: date          # scheduled date (the key)
    day: date          # the day it happens on (differs when moved)
    n: int | None      # 第 n 次 (count_start + index + 1) for counted series


def scheduled(item: dict, until: date, events: dict[date, dict], moves: dict[date, date], pauses=()) -> list[Occ]:
    """Every occurrence of a recurring item from its start up to `until` (by scheduled date).

    `pauses` is a list of (paused_on, resumed_on) periods (resumed_on None = still paused):
    an occurrence whose scheduled day falls inside one does not exist. For fixed-date
    items (weekly weekdays / plain interval) the cadence is unchanged and paused days are
    simply skipped; for `from_done` and the flexible mode the chain restarts from the
    resume day, so the first occurrence after a resume is `resume + every_days` (snapped
    for the flexible mode). An occurrence the user already acted on (feedback done/cancelled
    or a move) is never dropped by a pause — only unrecorded days are skipped."""
    start = d(item.get("start_date"))
    if start is None or item.get("kind") != "repeat":
        return []
    end = d(item.get("end_date"))
    last = min(until, end) if end else until
    left = None
    if item.get("count_total"):
        left = max(0, int(item["count_total"]) - int(item.get("count_start") or 0))
    first_n = int(item.get("count_start") or 0) + 1
    out: list[Occ] = []
    wds = parse_weekdays(item.get("weekdays"))

    def add(k: date) -> bool:
        if left is not None and len(out) >= left:
            return False
        out.append(Occ(k, moves.get(k, k), first_n + len(out) if left is not None else None))
        return True

    if wds and item.get("every_days"):
        # flexible: about every N days from the last actual one, snapped to the nearest allowed weekday
        every = max(1, int(item["every_days"]))
        k = snap(start, wds)
        while k <= last:
            nxt = skip_pause(k, pauses)
            if nxt is None:
                if not has_record(k, events, moves):
                    break
                nxt = k
            elif nxt != k and not has_record(k, events, moves):
                k = max(snap(nxt + timedelta(days=every), wds), nxt + timedelta(days=1))
                continue
            if not add(k):
                break
            ev = events.get(k)
            completed = d(ev.get("done_on")) if ev and ev.get("status") == "done" else None
            base = completed or moves.get(k, k)
            k = max(snap(base + timedelta(days=every), wds), k + timedelta(days=1))
        return out
    if wds:
        k = start
        while k <= last:
            if k.weekday() in wds and (not in_pause(k, pauses) or has_record(k, events, moves)) and not add(k):
                break
            k += timedelta(days=1)
        return out
    every = max(1, int(item.get("every_days") or 1))
    k = start
    while k <= last:
        if item.get("from_done"):
            nxt = skip_pause(k, pauses)
            if nxt is None:
                if not has_record(k, events, moves):
                    break
                nxt = k
            elif nxt != k and not has_record(k, events, moves):
                k = nxt + timedelta(days=every)
                continue
        elif in_pause(k, pauses) and not has_record(k, events, moves):
            k += timedelta(days=every)
            continue
        if not add(k):
            break
        base = k
        if item.get("from_done"):
            ev = events.get(k)
            if ev and ev.get("status") == "done" and d(ev.get("done_on")):
                base = d(ev["done_on"])
            elif k in moves:
                base = moves[k]
        # Keep the cadence anchored to the actual date. If the occurrence moved
        # early, skip any interval boundaries already covered by this key.
        intervals = max(1, (k - base).days // every + 1)
        k = base + timedelta(days=intervals * every)
    return out


def state(o: Occ, today: date, events: dict[date, dict], moved: bool) -> str:
    ev = events.get(o.occ)
    if ev:
        st = ev.get("status")
        if st == "done":
            return "p" if moved else "d"
        if st == "cancelled":
            return "c"
        return "m"
    if o.day < today - timedelta(days=1):
        return "m"
    if o.day == today - timedelta(days=1):
        return "q"
    if o.day == today:
        return "t"
    return "f"


def states(item: dict, until: date, today: date, events: dict[date, dict], moves: dict[date, date], pauses=()) -> list[tuple[Occ, str]]:
    return [(o, state(o, today, events, o.occ in moves)) for o in scheduled(item, until, events, moves, pauses)]
