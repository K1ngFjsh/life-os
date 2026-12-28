"""知识图谱: walk the links between things, inside what the reader may see."""
from __future__ import annotations

import json
import re
from contextlib import closing
from urllib.parse import quote

from app import db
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


def _like(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def search(conn, query: str = "", kind: str = "", limit: int = 50) -> list[dict]:
    return [dict(row) for row in conn.execute("""
        SELECT t.*, (SELECT count(*) FROM links WHERE from_id = t.id AND state = 'confirmed')
                  + (SELECT count(*) FROM links WHERE to_id = t.id AND state = 'confirmed') AS links
        FROM (SELECT * FROM things WHERE (?1 = '' OR kind = ?1) AND (label LIKE ?2 ESCAPE '\\' OR note LIKE ?2 ESCAPE '\\')
              ORDER BY updated_at DESC, id DESC LIMIT ?3) t
        ORDER BY t.updated_at DESC, t.id DESC""", (kind, _like(query), limit))]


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


# People and notes live only here.

def _own(conn, thing_id: int) -> dict:
    thing = get(conn, thing_id)
    if thing is None or thing["kind"] not in OWN_KINDS:
        raise LinkError("只有人物和笔记可以在这里修改。")
    return thing


def _name(conn, kind: str, label: str, own_id: int | None = None) -> str:
    label = " ".join(label.split())
    if not 1 <= len(label) <= 120:
        raise LinkError("请填写 1 至 120 个字符的名称。")
    if kind == "person" and find_person(conn, label) not in (None, own_id):
        raise LinkError("已有同名的人物。请加上区别，例如「小林（同事）」。")
    return label


def find_person(conn, name: str) -> int | None:
    return next((row["id"] for row in conn.execute("SELECT id, label FROM things WHERE kind = 'person' ORDER BY id")
                 if plain(row["label"]) == plain(name)), None)


def add_own(conn, kind: str, label: str, note: str = "") -> int:
    if kind not in OWN_KINDS:
        raise LinkError("请选择人物或笔记。")
    return conn.execute("INSERT INTO things (kind, module, label, note) VALUES (?, ?, ?, ?)",
                        (kind, OWN_KINDS[kind], _name(conn, kind, label), _note(note))).lastrowid


def edit_own(conn, thing_id: int, label: str, note: str = "") -> None:
    kind = _own(conn, thing_id)["kind"]
    conn.execute("UPDATE things SET label = ?, note = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
                 (_name(conn, kind, label, thing_id), _note(note), thing_id))


def delete_own(conn, thing_id: int) -> None:
    _own(conn, thing_id)
    conn.execute("DELETE FROM things WHERE id = ?", (thing_id,))


def _note(text: str) -> str | None:
    text = text.replace("\r\n", "\n").strip()
    if len(text) > 5000:
        raise LinkError("内容最多 5000 个字符。")
    return text or None


def unlinked_people(conn, thing: dict) -> list[str]:
    """Names written in a trip or a visit that are not linked to a person yet. Nothing is stored by looking."""
    table = {"trip": "trips", "visit": "visits"}.get(thing["kind"])
    row = conn.execute(f"SELECT companions FROM {table} WHERE id = ?", (thing["row_id"],)).fetchone() if table else None
    names = [" ".join(name.split()) for name in re.split(r"[,，、;；/&＆\n]", row["companions"] or "")] if row else []
    linked = {plain(found["label"]) for found in conn.execute(
        "SELECT t.label FROM links l JOIN things t ON t.id = l.to_id WHERE l.from_id = ? AND l.rel = 'with' AND l.state = 'confirmed'",
        (thing["id"],))}
    return [name for name in dict.fromkeys(names) if name and len(name) <= 120 and plain(name) not in linked]


def link_person(conn, thing_id: int, name: str) -> None:
    thing = get(conn, thing_id)
    if thing is None or name not in unlinked_people(conn, thing):
        raise LinkError("这条记录里没有这个名字，或者已经连接过了。")
    add(conn, thing_id, find_person(conn, name) or add_own(conn, "person", name), "with:to")


# For an AI

def record_id(thing: dict) -> str | None:
    """The number under which the AI can read this thing with get_record. A visit is read with its restaurant."""
    if thing["kind"] == "visit" or thing["kind"] in TRAITS:
        return None
    return RECORD_IDS.get(thing["kind"], "{}").format(thing["row_id"]) if thing["row_id"] is not None else str(thing["id"])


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


def owner_page(thing: dict) -> str | None:
    """Where the owner reads and changes the record itself."""
    if thing["kind"] in TRAITS:
        return None
    if thing["kind"] == "news":
        return "/news/items/" + quote(thing["row_id"], safe="")
    return "/" + thing["module"] if thing["module"] in {"travel", "dining", "cellar", "remind", "cards", "wardrobe"} else None


def totals() -> tuple[int, int]:
    with closing(db.get_connection()) as conn:
        return tuple(conn.execute("SELECT (SELECT count(*) FROM things), (SELECT count(*) FROM links WHERE state = 'confirmed')").fetchone())
