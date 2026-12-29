"""Scanned items that wait for the owner's decision."""
from __future__ import annotations

import json
from contextlib import closing

from app import db
from app.modules.cellar import repo as cellar
from app.text import clean_text

TEXT_LIMITS = {"name": 160, "producer": 120, "vintage": 20, "type": 120, "position": 120}
FIELDS = {*TEXT_LIMITS, "volume_ml"}


class PendingError(ValueError):
    """The scan or the decision cannot be used as submitted."""


def _clean(entry: dict) -> dict:
    if not isinstance(entry, dict) or not set(entry) <= FIELDS | {"id", "kind", "unsure"}:
        raise PendingError("扫描结果含有不认识的字段。原图不能存。")
    if entry.get("kind") != "wine":
        raise PendingError("目前只接收酒（wine）。")
    if not isinstance(entry.get("id"), str) or not 1 <= len(entry["id"]) <= 200:
        raise PendingError("缺少扫描编号。")
    clean = {"id": entry["id"]}
    for key, limit in TEXT_LIMITS.items():
        value = entry.get(key)
        if value is not None and (not isinstance(value, str) or len(value) > limit):
            raise PendingError(f"字段 {key} 无效或太长。")
        clean[key] = clean_text(value or "") or None
    volume = entry.get("volume_ml")
    if volume is not None and (isinstance(volume, bool) or not isinstance(volume, int) or not 1 <= volume <= 100_000):
        raise PendingError("容量须为毫升整数。")
    clean["volume_ml"] = volume
    unsure = entry.get("unsure", [])
    if not isinstance(unsure, list) or not all(isinstance(key, str) and key in FIELDS for key in unsure):
        raise PendingError("看不准的字段清单无效。")
    clean["unsure"] = json.dumps(sorted(set(unsure)))
    return clean


def add(entry: dict, source: str) -> bool:
    """Queue one scan. Return False when this sender already sent it."""
    item, now = _clean(entry), cellar.utc_now()
    with closing(db.get_connection()) as conn, conn:
        return conn.execute(
            """INSERT INTO pending_items (kind, source, external_id, name, producer, vintage, type, volume_ml,
                   position, unsure, created_at, updated_at)
               VALUES ('wine', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source, external_id) DO NOTHING""",
            (source, item["id"], item["name"], item["producer"], item["vintage"], item["type"], item["volume_ml"],
             item["position"], item["unsure"], now, now),
        ).rowcount == 1


def _similar(item: dict, bottles: list[dict]) -> list[dict]:
    wanted = cellar.normalize_token(item["name"])
    if not wanted:
        return []
    found = []
    for bottle in bottles:
        name = cellar.normalize_token(bottle["name"])
        if name == wanted or (min(len(name), len(wanted)) >= 2 and (name in wanted or wanted in name)):
            found.append(bottle)
    return found


def open_items() -> list[dict]:
    """List undecided scans with stock records that may be the same wine."""
    with closing(db.get_connection()) as conn:
        rows = [dict(row) for row in conn.execute("SELECT * FROM pending_items WHERE status = 'open' ORDER BY id")]
        if not rows:
            return []  # The whole cellar is only read when there is something to compare with it.
        _, bottles = cellar.inventory()
        updated = dict(conn.execute("SELECT id, updated_at FROM bottles").fetchall())
    names = [cellar.normalize_token(row["name"]) for row in rows]
    for row, name in zip(rows, names):
        row["unsure"] = json.loads(row["unsure"])
        row["similar"] = [{**bottle, "updated_at": updated.get(bottle["id"])} for bottle in _similar(row, bottles)]
        row["repeats"] = names.count(name) - 1 if name else 0
    return rows


def decided(limit: int = 30) -> list[dict]:
    with closing(db.get_connection()) as conn:
        return [dict(row) for row in conn.execute(
            "SELECT * FROM pending_items WHERE status <> 'open' ORDER BY updated_at DESC, id DESC LIMIT ?", (limit,))]


def claim(item_id: int, status: str) -> dict:
    """Move an open scan to its decision once, so a double click cannot add stock twice."""
    if not 0 < item_id < 2**63:
        raise PendingError("找不到这条待确认的扫描。")
    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM pending_items WHERE id = ? AND status = 'open'", (item_id,)).fetchone()
        if row is None:
            raise PendingError("这条扫描已经处理过，或不存在。")
        conn.execute("UPDATE pending_items SET status = ?, updated_at = ? WHERE id = ?",
                     (status, cellar.utc_now(), item_id))
        return dict(row)


def finish(item_id: int, status: str, bottle_id: int | None = None, qty: int | None = None) -> None:
    with closing(db.get_connection()) as conn, conn:
        conn.execute("UPDATE pending_items SET status = ?, bottle_id = ?, qty_added = ?, updated_at = ? WHERE id = ?",
                     (status, bottle_id, qty, cellar.utc_now(), item_id))


def skip(item_id: int) -> None:
    claim(item_id, "skipped")


def match(item_id: int) -> None:
    """The bottle is already on record. Stock stays as it is."""
    claim(item_id, "matched")


def confirm(item_id: int, name: str, qty: int, *, location_id: int | None = None, bottle_id: int | None = None) -> None:
    """Add an explicit number of new bottles, to an existing record or as a new one."""
    name = name.strip()
    if not 1 <= qty <= 100_000:
        raise PendingError("请填写新增瓶数，须为 1 至 100,000 的整数。")
    if (location_id is None) == (bottle_id is None):
        raise PendingError("请选择加到哪条记录，或放进哪个仓位。")
    if location_id is not None and not 1 <= len(name) <= TEXT_LIMITS["name"]:
        raise PendingError("请填写 1 至 160 个字符的酒名。")
    item = claim(item_id, "added")
    try:
        if bottle_id is not None:
            if cellar.change_qty(bottle_id, qty, "scan") is None:
                raise PendingError("这条酒窖记录已不存在，请重新选择。")
        else:
            bottle, _ = cellar.add_or_merge(
                {"name": name, "producer": item["producer"], "vintage": item["vintage"], "type": item["type"],
                 "volume_ml": item["volume_ml"], "qty": qty, "location_id": location_id}, reason="scan")
            bottle_id = bottle["id"]
    except BaseException:
        finish(item_id, "open")
        raise
    finish(item_id, "added", bottle_id, qty)
