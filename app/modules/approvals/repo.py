"""Append-only approval records with a verifiable hash chain."""
from __future__ import annotations

import hashlib
import json
import math
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from app import db

GENESIS = "0" * 64
DECISIONS = {"approved": {"user", "allowance"}, "rejected": {"user"}, "expired": {"timer"}, "withdrawn": {"agent"}}
REQUIRED = {"id", "agent", "effect", "digest", "decision", "by", "at", "heldMs"}
MAX_BODY = 32 * 1024


class RecordError(ValueError):
    """The submitted decision is incomplete or inconsistent."""


class RecordConflict(RecordError):
    """A different decision is already stored under this identifier."""


def _number(value: float) -> str:
    """Write a float the way JavaScript's JSON.stringify does."""
    if not math.isfinite(value):
        raise RecordError("数字无效。")
    if value == 0:
        return "0"
    sign, digits, exponent = Decimal(repr(value)).normalize().as_tuple()
    text, point = "".join(map(str, digits)), len(digits) + exponent
    if 0 < point <= 21:
        out = text.ljust(point, "0") if len(text) <= point else text[:point] + "." + text[point:]
    elif -6 < point <= 0:
        out = "0." + "0" * -point + text
    else:
        out = text[0] + ("." + text[1:] if len(text) > 1 else "") + "e" + ("+" if point > 0 else "-") + str(abs(point - 1))
    return ("-" if sign else "") + out


def canonical(value) -> str:
    """Match the approval engine's canonical(): sorted keys, no spaces, JavaScript numbers."""
    if isinstance(value, dict):
        keys = sorted(value, key=lambda key: key.encode("utf-16-be", "surrogatepass"))
        return "{" + ",".join(canonical(key) + ":" + canonical(value[key]) for key in keys) + "}"
    if isinstance(value, list):
        return "[" + ",".join(map(canonical, value)) + "]"
    if isinstance(value, float):
        return _number(value)
    if isinstance(value, int) and not isinstance(value, bool) and abs(value) >= 2**53:
        raise RecordError("数字超出可精确保存的范围。")
    return json.dumps(value, ensure_ascii=False)


def digest(value) -> str:
    try:
        return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()
    except UnicodeEncodeError as error:
        raise RecordError("文字编码无效。") from error


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2**53


def _validated(entry: dict) -> dict:
    if not isinstance(entry, dict):
        raise RecordError("一条批准记录必须是一个对象。")
    # The engine's own chain fields describe its log, not this one.
    body = {key: value for key, value in entry.items() if key not in {"prev", "hash"}}
    if not REQUIRED <= set(body) <= REQUIRED | {"allowance"}:
        raise RecordError("批准记录的字段不完整，或含有不认识的字段。")
    for key, limit in (("id", 200), ("agent", 200), ("digest", 64)):
        if not isinstance(body[key], str) or not 1 <= len(body[key]) <= limit:
            raise RecordError(f"字段 {key} 无效。")
    effect = body["effect"]
    if not isinstance(effect, dict) or not isinstance(effect.get("verb"), str) or not effect["verb"]:
        raise RecordError("缺少真实动作。")
    if not isinstance(body["decision"], str) or body["by"] not in DECISIONS.get(body["decision"], ()):
        raise RecordError("决定和决定人对不上。")
    if (body["by"] == "allowance") != isinstance(body.get("allowance"), str):
        raise RecordError("额度放行须写明额度编号，其他决定不能写。")
    if not _is_int(body["at"]) or body["at"] > 253_402_214_400_000 or not _is_int(body["heldMs"]):
        raise RecordError("时间无效。")
    if len(canonical(body).encode("utf-8", "replace")) > MAX_BODY:
        raise RecordError("这条批准记录太长。")
    if digest(effect) != body["digest"]:
        raise RecordError("动作和它的指纹对不上。")
    return body


def append(entry: dict) -> bool:
    """Store one decision. Return False when the identical decision is already stored."""
    body = _validated(entry)
    text = canonical(body)
    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        known = conn.execute("SELECT body FROM approval_records WHERE record_id = ?", (body["id"],)).fetchone()
        if known is not None:
            if known["body"] != text:
                raise RecordConflict("同一编号已有另一条不同的记录。")
            return False
        last = conn.execute("SELECT hash FROM approval_records ORDER BY seq DESC LIMIT 1").fetchone()
        prev = last["hash"] if last else GENESIS
        conn.execute(
            "INSERT INTO approval_records (record_id, body, prev, hash, recorded_at) VALUES (?, ?, ?, ?, ?)",
            (body["id"], text, prev, digest({**body, "prev": prev}),
             datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        return True


def verify() -> tuple[int, str | None]:
    """Return the number of records and the first identifier that breaks the chain, if any."""
    prev, count, last_seq = GENESIS, 0, 0
    with closing(db.get_connection()) as conn:
        for row in conn.execute("SELECT seq, record_id, body, prev, hash FROM approval_records ORDER BY seq"):
            count += 1
            try:
                body = json.loads(row["body"])
                sound = (row["seq"] == last_seq + 1 and body["id"] == row["record_id"] and row["prev"] == prev
                         and digest({**body, "prev": prev}) == row["hash"])
            except (ValueError, TypeError, KeyError):
                sound = False
            if not sound:
                return count, row["record_id"]
            prev, last_seq = row["hash"], row["seq"]
        highest = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'approval_records'").fetchone()
    if highest and highest["seq"] != last_seq:
        return count, "（末尾少了记录）"
    return count, None


def _midnight_ms(day: date) -> int:
    return int(datetime.combine(day, time.min).timestamp() * 1000)


def search(agent: str = "", verb: str = "", first: date | None = None, last: date | None = None,
           limit: int = 200) -> list[dict]:
    where, args = ["1=1"], []
    if agent:
        where.append("agent = ?")
        args.append(agent)
    if verb:
        where.append("verb = ?")
        args.append(verb)
    if first:
        where.append("at_ms >= ?")
        args.append(_midnight_ms(first))
    if last:
        where.append("at_ms < ?")
        args.append(_midnight_ms(last + timedelta(days=1)))
    with closing(db.get_connection()) as conn:
        rows = conn.execute(
            f"SELECT seq, body FROM approval_records WHERE {' AND '.join(where)} ORDER BY at_ms DESC, seq DESC LIMIT ?",
            (*args, limit),
        ).fetchall()
    return [{"seq": row["seq"], **json.loads(row["body"])} for row in rows]


def choices() -> tuple[list[str], list[str]]:
    with closing(db.get_connection()) as conn:
        return tuple([row[0] for row in conn.execute(
            f"SELECT DISTINCT {column} FROM approval_records ORDER BY {column}")] for column in ("agent", "verb"))
