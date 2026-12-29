from __future__ import annotations

from datetime import date
from itertools import groupby
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from app import db
from app.engine import sqlite3
from app.modules.ahead import repo as ahead
from app.modules.cellar import repo
from app.paging import SIZE, back, part, search_words
from app.web import render

router = APIRouter()


GROUPS = {"type": "类型", "region": "产区", "country": "国家", "grape": "品种"}
TYPE_TONES = {"红葡萄酒": "red", "白葡萄酒": "gold", "起泡酒": "sage", "桃红葡萄酒": "pink"}


GROUPS_AT_ONCE, ROWS_IN_GROUP = 12, 8  # for a cellar that does not fit on one page


def page(request: Request, error: str = "", status: int = 200):
    dimension = request.query_params.get("group", "type")
    if dimension not in GROUPS:
        dimension = "type"
    words, opened = search_words(request), request.query_params.get("in", "")
    with db.transaction(read_only=True) as conn:
        locations = repo.locations(conn)
        selected = request.query_params.get("location", "")
        if selected not in {str(location["id"]) for location in locations}:
            selected = ""
        place = int(selected) if selected else None
        found = repo.summary(conn, dimension, place, words)
        groups = found["groups"]
        if opened not in {group["label"] for group in groups}:
            opened = ""
        if opened:
            # One group, all of it, in parts.
            shown = [group for group in groups if group["label"] == opened]
            position = part(request, shown[0]["records"], "/cellar")
            records = repo.bottles(conn, dimension, [opened], place, words, each=position.size, offset=position.offset)
        elif found["records"] <= SIZE:
            shown, position = groups, None
            records = repo.bottles(conn, dimension, [group["label"] for group in shown], place, words, each=SIZE)
        else:
            position = part(request, len(groups), "/cellar", size=GROUPS_AT_ONCE)
            shown = groups[position.offset:position.offset + position.size]
            records = repo.bottles(conn, dimension, [group["label"] for group in shown], place, words, each=ROWS_IN_GROUP)
        advice = ahead.for_page(conn, "cellar", date.today())
    for group in shown:
        rows = records[group["label"]]
        group["sections"] = [(section, list(bottles)) for section, bottles in groupby(rows, key=lambda row: row["section"])]
        group["tone"] = TYPE_TONES.get(group["label"], "accent")
        group["more"] = not opened and len(rows) < group["records"]
    segments, offset = [], 0
    for kind in found["types"]:
        if kind["qty"]:
            width = 1000 * kind["qty"] / found["qty"]
            segments.append({"label": kind["label"], "qty": kind["qty"], "start": offset, "width": width,
                             "tone": TYPE_TONES.get(kind["label"], "neutral")})
            offset += width
    kept = {"group": dimension, "location": selected, "q": words}
    return render(request, "cellar.html", advice=advice, locations=locations, selected=selected,
                  groups=shown, dimensions=GROUPS, dimension=dimension, segments=segments, wine_types=TYPE_TONES,
                  qty=found["qty"], kinds=found["kinds"], value=found["value"], part=position, opened=opened, q=words,
                  long=bool(words) or found["records"] > SIZE,
                  link=lambda **changes: "/cellar?" + urlencode({key: value for key, value in {**kept, **changes}.items() if value}),
                  error=error, status_code=status)


@router.get("/cellar")
def index(request: Request):
    return page(request)


@router.post("/cellar/locations")
def location(request: Request, name: str = Form("")):
    if not 1 <= len(name.strip()) <= 120:
        return page(request, "请输入 1 至 120 个字符的仓位名称。", 400)
    try:
        repo.create_location(name.strip())
    except sqlite3.IntegrityError:
        return page(request, "这个仓位已经存在。", 409)
    return RedirectResponse("/cellar", status_code=303)


@router.post("/cellar/bottles")
def stock(request: Request, name: str = Form(""), location_id: str = Form(""), qty: str = Form(""),
          wine_type: str = Form("", alias="type"), region: str = Form(""),
          country: str = Form(""), grape: str = Form("")):
    name = name.strip()
    if not 1 <= len(name) <= 160:
        return page(request, "请输入 1 至 160 个字符的酒款名称。", 400)
    try:
        location, count = int(location_id), int(qty)
    except ValueError:
        return page(request, "请选择仓位，并填写入库瓶数。", 400)
    if not 0 < location < 2**63 or not 1 <= count <= 100_000:
        return page(request, "请选择已有仓位。入库瓶数须为 1 至 100,000 的整数。", 400)
    classification = {key: value.strip() or None for key, value in (
        ("type", wine_type), ("region", region), ("country", country), ("grape", grape)
    )}
    if any(value and len(value) > 120 for value in classification.values()):
        return page(request, "类型、产区、国家和品种每项最多可填写 120 个字符。", 400)
    try:
        repo.add_or_merge({"name": name, "qty": count, "location_id": location, **classification})
    except repo.ClassificationConflict:
        return page(request, "这款酒已有不同的分类。请核对分类，或留空以沿用已有分类后再入库。", 409)
    except sqlite3.IntegrityError:
        return page(request, "所选仓位已不存在。请重新选择。", 409)
    return RedirectResponse("/cellar", status_code=303)


@router.post("/cellar/bottles/{bottle_id:int}/consume")
def consume(request: Request, bottle_id: int):
    if bottle_id >= 2**63 or repo.change_qty(bottle_id, -1, "consume") is None:
        return page(request, "找不到这条库存记录。", 404)
    return RedirectResponse(back(request, "/cellar"), status_code=303)
