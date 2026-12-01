from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from app.modules.cellar import repo
from app.web import render

router = APIRouter()


def page(request: Request, error: str = "", status: int = 200):
    locations, bottles = repo.inventory()
    return render(request, "cellar.html", locations=locations, bottles=bottles, error=error, status_code=status)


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
def stock(request: Request, name: str = Form(""), location_id: str = Form(""), qty: str = Form("")):
    name = name.strip()
    if not 1 <= len(name) <= 160:
        return page(request, "请输入 1 至 160 个字符的酒款名称。", 400)
    try:
        location, count = int(location_id), int(qty)
    except ValueError:
        return page(request, "请选择仓位，并填写入库瓶数。", 400)
    if not 0 < location < 2**63 or not 1 <= count <= 100_000:
        return page(request, "请选择已有仓位。入库瓶数须为 1 至 100,000 的整数。", 400)
    try:
        repo.add_or_merge({"name": name, "qty": count, "location_id": location})
    except sqlite3.IntegrityError:
        return page(request, "所选仓位已不存在。请重新选择。", 409)
    return RedirectResponse("/cellar", status_code=303)


@router.post("/cellar/bottles/{bottle_id:int}/consume")
def consume(request: Request, bottle_id: int):
    if bottle_id >= 2**63 or repo.change_qty(bottle_id, -1, "consume") is None:
        return page(request, "找不到这条库存记录。", 404)
    return RedirectResponse("/cellar", status_code=303)
