from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app import db
from app.modules.phone import actions, checks, snapshot
from app.web import render

router = APIRouter(prefix="/wardrobe")
KINDS = {"garment": "衣物", "belonging": "随身物品"}
FIELDS = {kind: checks.ACTIONS["wardrobe", "add_" + kind]["fields"] for kind in KINDS}
WORDS = {kind: {field["key"]: {option["value"]: option["label"]["zh"] for option in field["options"]}
                for field in fields if field["type"] == "enum"} for kind, fields in FIELDS.items()}
MESSAGES = {"add": "已添加。", "edit": "已保存修改。", "delete": "已删除。"}
SOON = 90  # days ahead that an expiry date is pointed out


def form_args(form, fields) -> dict:
    """Read a form drawn by fields.html. A box that is not ticked sends nothing, which means no."""
    return {field["key"]: form.get(field["key"]) == "yes" if field["type"] == "boolean" else str(form.get(field["key"], ""))
            for field in fields}


def _page(request: Request, error: str = "", status: int = 200):
    category = request.query_params.get("category", "")
    with db.transaction(read_only=True) as conn:
        garments, belongings = snapshot.garments(conn), snapshot.belongings(conn)
    order = list(WORDS["garment"]["category"])
    garments.sort(key=lambda item: order.index(item["category"]))
    today = date.today()
    return render(request, "wardrobe.html", garments=[item for item in garments if category in ("", item["category"])],
                  belongings=belongings, total=sum(item["qty"] for item in garments), fields=FIELDS, words=WORDS, category=category,
                  used={item["category"] for item in garments}, today=today.isoformat(), soon=(today + timedelta(days=SOON)).isoformat(),
                  error=error, message=MESSAGES.get(request.query_params.get("notice")), status_code=status)


@router.get("")
def index(request: Request):
    return _page(request)


async def _change(request: Request, change: str, kind: str, item_id: int | None = None):
    if kind not in KINDS:
        return _page(request, "没有这一类。", 404)
    args = form_args(await request.form(), FIELDS[kind]) if change != "delete" else {}
    if item_id is not None:
        args["id"] = str(item_id)
    try:
        # The same checks and change history as for the phone app.
        with db.transaction() as conn:
            actions.apply(conn, "wardrobe", f"{change}_{kind}", args, "owner")
    except checks.Refused as refusal:
        return _page(request, str(refusal), refusal.status)
    return RedirectResponse(f"/wardrobe?notice={change}", status_code=303)


@router.post("/{kind}")
async def add(request: Request, kind: str):
    return await _change(request, "add", kind)


@router.post("/{kind}/{item_id:int}")
async def edit(request: Request, kind: str, item_id: int):
    return await _change(request, "edit", kind, item_id)


@router.post("/{kind}/{item_id:int}/delete")
async def delete(request: Request, kind: str, item_id: int):
    return await _change(request, "delete", kind, item_id)
