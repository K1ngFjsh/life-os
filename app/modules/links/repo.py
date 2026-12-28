"""知识图谱: walk the links between things, inside what the reader may see."""
from __future__ import annotations

import json

from app.places import plain

# These follow from a module's own record, so they change only when that record does.
RECORD_RELS = ("goes_to", "located_in", "visit_of", "drank", "trait")
OWN_KINDS = {"person": "people", "note": "notes"}  # kept only here
KINDS = {
    "trip": "行程", "city": "城市", "country": "国家或地区", "restaurant": "餐厅", "visit": "到访", "bottle": "酒",
    "reminder": "提醒", "card": "信用卡", "garment": "衣物", "belonging": "随身物品", "news": "新闻", "person": "人物", "note": "笔记",
    "wine_type": "酒的类型", "producer": "酒庄", "region": "产区", "grape": "品种", "cuisine": "菜系", "purpose": "出行目的", "topic": "新闻主题",
}
# Shared by several records. They have no record of their own, so an AI reads them only as links.
TRAITS = ("wine_type", "producer", "region", "grape", "cuisine", "purpose", "topic")
# How the modules offered to an AI number their records.
RECORD_IDS = {"garment": "garment-{}", "belonging": "belonging-{}", "city": "city-{}", "country": "country-{}"}
MAX_LINKS = 200


class LinkError(ValueError):
    """The change cannot be made. The owner sees the text."""


def get(conn, thing_id: int) -> dict | None:
    if not 1 <= thing_id < 2**63:
        return None
    row = conn.execute("SELECT * FROM things WHERE id = ?", (thing_id,)).fetchone()
    return dict(row) if row else None


def related(conn, start: int, steps: int = 1, grants: set[str] | None = None, limit: int = MAX_LINKS) -> list[dict]:
    """Return what can be reached over confirmed links. grants None is the owner, who sees everything.

    A thing the reader may not see is neither returned nor walked through. same_as costs no step.
    """
    allowed = None if grants is None else json.dumps(sorted(grants))
    # Two recursive arms let SQLite use an index for each direction. One arm over both is far slower.
    arm = """
        SELECT t.id, s.step + (l.rel <> 'same_as') FROM seen s
        JOIN links l ON l.{near} = s.id AND l.state = 'confirmed' JOIN things t ON t.id = l.{far}
        WHERE s.step + (l.rel <> 'same_as') <= :steps AND (:g IS NULL OR t.module IN (SELECT value FROM json_each(:g)))"""
    return [dict(row) for row in conn.execute(f"""
        WITH RECURSIVE seen(id, step) AS (
            SELECT id, 0 FROM things WHERE id = :start AND (:g IS NULL OR module IN (SELECT value FROM json_each(:g)))
            UNION {arm.format(near='from_id', far='to_id')}
            UNION {arm.format(near='to_id', far='from_id')})
        SELECT t.*, min(s.step) AS step FROM seen s JOIN things t ON t.id = s.id
        WHERE t.id <> :start GROUP BY t.id ORDER BY step, t.kind, t.label, t.id LIMIT :limit""",
        {"start": start, "g": allowed, "steps": steps, "limit": limit})]


def connections(conn, thing_id: int, grants: set[str] | None = None) -> list[dict]:
    """List the links of one thing, and of the records marked as the same thing, in words."""
    same = [thing_id, *(row["id"] for row in related(conn, thing_id, 0, grants))]
    allowed = None if grants is None else json.dumps(sorted(grants))
    return [dict(row) for row in conn.execute("""
        WITH near(link_id, near_id, far_id, forward) AS (
            SELECT l.id, l.from_id, l.to_id, 1 FROM json_each(:same) s JOIN links l ON l.from_id = s.value
            UNION ALL
            SELECT l.id, l.to_id, l.from_id, 0 FROM json_each(:same) s JOIN links l ON l.to_id = s.value)
        SELECT l.id AS link_id, l.rel, l.origin, l.reason, CASE WHEN near.forward THEN k.label ELSE k.back END AS words,
               t.id, t.kind, t.row_id, t.module, t.label, t.updated_at
        FROM near CROSS JOIN links l ON l.id = near.link_id AND l.state = 'confirmed'
        CROSS JOIN things me ON me.id = near.near_id CROSS JOIN things t ON t.id = near.far_id
        JOIN link_types k ON k.rel = l.rel AND k.from_kind IN ('*', CASE WHEN near.forward THEN me.kind ELSE t.kind END)
                                           AND k.to_kind IN ('*', CASE WHEN near.forward THEN t.kind ELSE me.kind END)
        WHERE (l.rel <> 'same_as' OR near.near_id = :start) AND (:g IS NULL OR t.module IN (SELECT value FROM json_each(:g)))
        ORDER BY l.rel = 'same_as' DESC, k.rowid, t.label, l.id LIMIT :limit""",
        {"same": json.dumps(same), "start": thing_id, "g": allowed, "limit": MAX_LINKS})]


def choices(conn, first: str, second: str) -> list[dict]:
    """List the links the owner can make by hand between two kinds, read from the first."""
    marks = ", ".join("?" * len(RECORD_RELS))
    found = []
    for row in conn.execute(f"SELECT * FROM link_types WHERE rel NOT IN ({marks}) ORDER BY rowid", RECORD_RELS):
        if row["rel"] == "same_as" and first != second:
            continue
        if row["from_kind"] in ("*", first) and row["to_kind"] in ("*", second):
            found.append({"value": row["rel"] + ":to", "label": row["label"]})
        elif row["from_kind"] in ("*", second) and row["to_kind"] in ("*", first):
            found.append({"value": row["rel"] + ":from", "label": row["back"]})
    return found


def add(conn, near: int, far: int, choice: str) -> None:
    """Make a link as the owner. It counts at once, also where an AI had suggested it or the owner had refused it."""
    first, second = get(conn, near), get(conn, far)
    if first is None or second is None or near == far:
        raise LinkError("找不到要连接的记录。请重新搜索。")
    if choice not in {option["value"] for option in choices(conn, first["kind"], second["kind"])}:
        raise LinkError("这两样东西不能这样连接。请换一种关系。")
    rel, _, way = choice.partition(":")
    a, b = (near, far) if way == "to" else (far, near)
    # These two read the same both ways, so the opposite link would only repeat this one.
    if rel in ("same_as", "related") and conn.execute(
            "SELECT 1 FROM links WHERE from_id = ? AND rel = ? AND to_id = ? AND state = 'confirmed'", (b, rel, a)).fetchone():
        return
    conn.execute("INSERT INTO links (from_id, rel, to_id, state, origin) VALUES (?, ?, ?, 'confirmed', 'owner') "
                 "ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'owner'", (a, rel, b))


def suggest(conn, a: int, rel: str, b: int, reason: str) -> None:
    """Keep an AI's idea until the owner answers. What the owner has already decided stays decided."""
    conn.execute("INSERT INTO links (from_id, rel, to_id, state, origin, reason) VALUES (?, ?, ?, 'suggested', 'ai', ?) "
                 "ON CONFLICT (from_id, rel, to_id) DO NOTHING", (a, rel, b, reason))


def remove(conn, link_id: int) -> None:
    row = conn.execute("SELECT origin FROM links WHERE id = ?", (link_id,)).fetchone()
    if row is None:
        raise LinkError("这条连接已经不在了。")
    if row["origin"] == "record":
        raise LinkError("这条连接来自记录本身。请到那条记录里修改。")
    conn.execute("DELETE FROM links WHERE id = ?", (link_id,))


# For an AI

def record_id(thing: dict) -> str | None:
    """The number under which the AI can read this thing with get_record. A visit is read with its restaurant."""
    if thing["kind"] == "visit" or thing["kind"] in TRAITS:
        return None
    return str(thing["id"]) if thing["kind"] in OWN_KINDS else RECORD_IDS.get(thing["kind"], "{}").format(thing["row_id"])


def by_record(conn, module: str, identifier: str) -> dict | None:
    """Find the thing behind a record's module and number, as the AI knows them."""
    prefix, dash, rest = identifier.partition("-")
    if dash and prefix + "-{}" in RECORD_IDS.values():
        row = conn.execute("SELECT * FROM things WHERE module = ? AND kind = ? AND row_id = ?", (module, prefix, rest)).fetchone()
    elif module in OWN_KINDS.values():
        row = conn.execute("SELECT * FROM things WHERE module = ? AND CAST(id AS TEXT) = ?", (module, identifier)).fetchone()
    else:
        row = conn.execute("SELECT * FROM things WHERE module = ? AND row_id = ? AND kind <> 'visit' "
                           "AND kind NOT IN (SELECT value FROM json_each(?))", (module, identifier, json.dumps(TRAITS))).fetchone()
    return dict(row) if row else None
