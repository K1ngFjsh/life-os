"""Training sessions, entered by hand or sent by a device."""
from __future__ import annotations

import json
from contextlib import closing
from datetime import date, datetime, timezone

from app import db

INPUTS = ("color", "depth", "band")


class TrainingError(ValueError):
    """The session cannot be stored as submitted."""


def _count(value, limit: int, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= limit:
        raise TrainingError(f"{label}须为 0 至 {limit:,} 的整数。")
    return value


def add(entry: dict, source: str = "manual") -> bool:
    """Store one session. Return False when this sender already sent it."""
    allowed = {"id", "exercise", "day", "duration_s", "reps", "unclear_reps", "inputs", "note"}
    if not isinstance(entry, dict) or not set(entry) <= allowed:
        raise TrainingError("训练记录含有不认识的字段。")
    external = entry.get("id")
    if source != "manual" and (not isinstance(external, str) or not 1 <= len(external) <= 200):
        raise TrainingError("缺少训练编号。")
    exercise = entry.get("exercise")
    if not isinstance(exercise, str) or not 1 <= len(exercise.strip()) <= 60:
        raise TrainingError("请填写 1 至 60 个字符的动作名称。")
    try:
        day = date.fromisoformat(entry.get("day"))
    except (TypeError, ValueError) as error:
        raise TrainingError("请填写有效日期。") from error
    reps = _count(entry.get("reps"), 100_000, "次数")
    unclear = _count(entry.get("unclear_reps", 0), 100_000, "看不清的次数")
    duration = entry.get("duration_s")
    if duration is not None:
        _count(duration, 86_400, "时长（秒）")
    inputs = entry.get("inputs", [])
    if not isinstance(inputs, list) or not all(isinstance(name, str) and name in INPUTS for name in inputs):
        raise TrainingError("数据来源无效。")
    note = entry.get("note")
    if note is not None and (not isinstance(note, str) or len(note) > 1000):
        raise TrainingError("备注最多 1,000 个字符。")
    with closing(db.get_connection()) as conn, conn:
        return conn.execute(
            """INSERT INTO training_sessions
                   (source, external_id, exercise, day, duration_s, reps, unclear_reps, inputs, note, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(source, external_id) DO NOTHING""",
            (source, external if source != "manual" else None, exercise.strip(), day.isoformat(), duration, reps, unclear,
             json.dumps([name for name in INPUTS if name in inputs]), (note or "").strip() or None,
             datetime.now(timezone.utc).isoformat(timespec="seconds")),
        ).rowcount == 1


def history(limit: int = 100) -> list[dict]:
    with closing(db.get_connection()) as conn:
        rows = conn.execute("SELECT * FROM training_sessions ORDER BY day DESC, id DESC LIMIT ?", (limit,)).fetchall()
    return [{**dict(row), "inputs": json.loads(row["inputs"])} for row in rows]
