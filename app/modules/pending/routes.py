from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app import db
from app.engine import sqlite3
from app.modules.ahead import repo as ahead
from app.modules.cellar import repo as cellar
from app.modules.pending import repo
from app.modules.phone import checks, repo as phone
from app.modules.wardrobe import routes as wardrobe
from app.web import render

router = APIRouter(prefix="/pending")
FIELDS = {"name": "酒名", "producer": "酒庄", "vintage": "年份", "type": "类型", "volume_ml": "容量", "position": "位置"}
SOURCES = {"camera": "拍照", "voice": "语音", "typed": "打字", "ai": "AI 建议", "device": "设备"}
STATUS = {"added": "已入库", "matched": "已有记录，库存没变", "skipped": "已跳过"}
MESSAGES = {"added": "已按你填的瓶数入库。", "matched": "已标为同一瓶，库存没有变。", "skipped": "已跳过，没有存任何内容。",
            "saved": "已保存到衣柜。"}
CLOSET = {"add_" + kind: fields for kind, fields in wardrobe.FIELDS.items()}


def _page(request: Request, error: str = "", status: int = 200):
    with db.transaction(read_only=True) as conn:
        locations = cellar.locations(conn)
        packing = ahead.advised(conn, date.today())
    return render(request, "pending.html", packing=packing, items=repo.open_items(), suggestions=phone.waiting(), sources=SOURCES,
                  modules={name: module["label"]["zh"] for name, module in checks.MODULES.items()}, decided=repo.decided(), locations=locations,
                  fields=FIELDS, closet=CLOSET, statuses=STATUS, error=error, status_code=status,
                  message=MESSAGES.get(request.query_params.get("notice")))


@router.get("")
def index(request: Request):
    return _page(request)


@router.post("/phone/{item_id:int}")
async def skip_suggestion(request: Request, item_id: int):
    try:
        phone.settle(f"item-{item_id}", "skipped")
    except checks.Refused as refusal:
        return _page(request, str(refusal), refusal.status)
    return RedirectResponse("/pending?notice=skipped", status_code=303)


@router.post("/phone/{item_id:int}/save")
async def save_to_closet(request: Request, item_id: int):
    form = await request.form()
    item = next((item for item in phone.waiting() if item["id"] == item_id), None)
    try:
        if item is None:
            raise checks.Refused("这条已经处理过了。", "This was already decided.", "conflict", 409)
        if item["module"] != "wardrobe" or item["action"] not in CLOSET:
            raise checks.Refused("这条请在手机应用里确认。", "Confirm this one in the phone app.")
        phone.confirm(f"item-{item_id}", wardrobe.form_args(form, CLOSET[item["action"]]))
    except checks.Refused as refusal:
        return _page(request, str(refusal), refusal.status)
    return RedirectResponse("/pending?notice=saved", status_code=303)


@router.post("/{item_id:int}")
async def decide(request: Request, item_id: int):
    form = await request.form()
    action = form.get("action")
    try:
        if action == "skip":
            repo.skip(item_id)
            notice = "skipped"
        elif action == "match":
            repo.match(item_id)
            notice = "matched"
        elif action == "add":
            place, _, number = str(form.get("target", "")).partition(":")
            if place not in {"bottle", "location"} or not number.isascii() or not number.isdigit() or int(number) >= 2**63:
                raise repo.PendingError("请选择加到哪条记录，或放进哪个仓位。")
            qty = str(form.get("qty", "")).strip()
            if not qty.isascii() or not qty.isdigit():
                raise repo.PendingError("请填写新增瓶数，须为 1 至 100,000 的整数。")
            repo.confirm(item_id, str(form.get("name", "")), int(qty[:9]), **{place + "_id": int(number)})
            notice = "added"
        else:
            raise repo.PendingError("请选择一种处理方式。")
    except cellar.ClassificationConflict:
        return _page(request, "这款酒已有不同的分类。请选择加到已有记录，或先在酒窖核对。", 409)
    except sqlite3.IntegrityError:
        return _page(request, "所选仓位已不存在。请重新选择。", 409)
    except repo.PendingError as error:
        return _page(request, str(error), 400)
    return RedirectResponse("/pending?notice=" + notice, status_code=303)
