from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from app import db
from app.engine import sqlite3
from app.modules.ahead import repo as ahead
from app.modules.cellar import repo
from app.web import render

router = APIRouter()


GROUPS = {"type": "类型", "region": "产区", "country": "国家", "grape": "品种"}
TYPE_TONES = {"红葡萄酒": "red", "白葡萄酒": "gold", "起泡酒": "sage", "桃红葡萄酒": "pink"}


def page(request: Request, error: str = "", status: int = 200):
    locations, bottles = repo.inventory()
    selected = request.query_params.get("location", "")
    if selected not in {str(location["id"]) for location in locations}:
        selected = ""
    dimension = request.query_params.get("group", "type")
    if dimension not in GROUPS:
        dimension = "type"
    rows = [row for row in bottles if not selected or str(row["location_id"]) == selected]
    buckets = {}
    type_totals = {}
    for row in rows:
        label = row[dimension] or "未分类"
        buckets.setdefault(label, []).append(row)
        wine_type = row["type"] or "未分类"
        type_totals[wine_type] = type_totals.get(wine_type, 0) + row["qty"]
    groups = []
    for label, records in buckets.items():
        subfield = "country" if dimension == "region" else "region"
        sections = {}
        for record in records:
            sections.setdefault(record[subfield] or "", []).append(record)
        groups.append({"label": label, "qty": sum(row["qty"] for row in records),
                       "kinds": len({row["match_key"] for row in records}),
                       "sections": sorted(sections.items()), "tone": TYPE_TONES.get(label, "accent")})
    groups.sort(key=lambda item: (-item["qty"], item["label"]))
    total = sum(type_totals.values())
    segments = []
    offset = 0
    for wine_type, qty in sorted(type_totals.items(), key=lambda item: -item[1]):
        if qty:
            width = 1000 * qty / total
            segments.append({"label": wine_type, "qty": qty, "start": offset, "width": width,
                             "tone": TYPE_TONES.get(wine_type, "neutral")})
            offset += width
    priced = [row for row in rows if row["qty"] and row["price_hkd"] is not None]
    value = sum(row["qty"] * row["price_hkd"] for row in priced) if priced else None
    with db.transaction(read_only=True) as conn:
        advice = ahead.for_page(conn, "cellar", date.today())
    return render(request, "cellar.html", advice=advice, locations=locations, selected=selected,
                  groups=groups, dimensions=GROUPS, dimension=dimension, segments=segments, wine_types=TYPE_TONES,
                  qty=total, kinds=len({row["match_key"] for row in rows}), value=value,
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
    return RedirectResponse("/cellar", status_code=303)
