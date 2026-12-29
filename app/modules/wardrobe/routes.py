from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app import db
from app.modules.ahead import repo as ahead
from app.modules.phone import actions, checks
from app.modules.wardrobe import repo
from app.paging import MAX_SEARCH, SIZE, back, part, search_words
from app.web import render

router = APIRouter(prefix="/wardrobe")
KINDS = {"garment": "衣物", "belonging": "随身物品"}
FIELDS = {kind: checks.ACTIONS["wardrobe", "add_" + kind]["fields"] for kind in KINDS}
WORDS = {kind: {field["key"]: {option["value"]: option["label"]["zh"] for option in field["options"]}
                for field in fields if field["type"] == "enum"} for kind, fields in FIELDS.items()}
MESSAGES = {"add": "已添加。", "edit": "已保存修改。", "delete": "已删除。", "worn": "已记下穿了什么。"}
OFTEN = 180  # days back that count for what is worn often
SOON = 90  # days ahead that an expiry date is pointed out


def form_args(form, fields) -> dict:
    """Read a form drawn by fields.html. A box that is not ticked sends nothing, which means no."""
    return {field["key"]: form.get(field["key"]) == "yes" if field["type"] == "boolean" else str(form.get(field["key"], ""))
            for field in fields}


def _day(value, today: date) -> date:
    try:
        return min(today, date.fromisoformat(str(value)))
    except ValueError:
        return today


def page(request: Request, error: str = "", status: int = 200):
    category, words, find = request.query_params.get("category", ""), search_words(request), request.query_params.get("find", "").strip()[:MAX_SEARCH]
    today = date.today()
    order = list(WORDS["garment"]["category"])
    with db.transaction(read_only=True) as conn:
        totals = repo.totals(conn)
        clothes = part(request, repo.count(conn, category, words), "/wardrobe", place="#garments")
        garments = repo.garments(conn, category, words, order, clothes.size, clothes.offset)
        things = part(request, totals["belongings"], "/wardrobe", name="things", place="#belongings")
        belongings = repo.belongings(conn, things.size, things.offset)
        day = _day(request.query_params.get("day"), today)
        worn = {row["garment_id"] for row in conn.execute("SELECT garment_id FROM worn WHERE day = ?", (day.isoformat(),))}
        since = (day - timedelta(days=OFTEN)).isoformat()
        to_tick = [] if category else repo.to_tick(conn, day.isoformat(), since, find, order, SIZE)
        advice = ahead.for_page(conn, "wardrobe", today)
    records = sum(totals["records"].values())
    return render(request, "wardrobe.html", advice=advice, garments=garments, to_tick=to_tick, day=day.isoformat(), worn=worn, records=records,
                  belongings=belongings, belongings_total=totals["belongings"], total=totals["pieces"], fields=FIELDS, words=WORDS, category=category,
                  clothes=clothes, things=things, q=words, find=find, long=records > SIZE,
                  used=set(totals["records"]), today=today.isoformat(), soon=(today + timedelta(days=SOON)).isoformat(),
                  error=error, message=MESSAGES.get(request.query_params.get("notice")), status_code=status)


@router.get("")
def index(request: Request):
    return page(request)


async def _change(request: Request, change: str, kind: str, item_id: int | None = None):
    if kind not in KINDS:
        return page(request, "没有这一类。", 404)
    args = form_args(await request.form(), FIELDS[kind]) if change != "delete" else {}
    if item_id is not None:
        args["id"] = str(item_id)
    try:
        # The same checks and change history as for the phone app.
        with db.transaction() as conn:
            actions.apply(conn, "wardrobe", f"{change}_{kind}", args, "owner")
    except checks.Refused as refusal:
        return page(request, str(refusal), refusal.status)
    return RedirectResponse(back(request, "/wardrobe", notice=change), status_code=303)


@router.post("/worn")
async def worn(request: Request):
    form = await request.form()
    try:
        day = date.fromisoformat(str(form.get("day", "")))
        numbers = [int(value) for value in map(str, form.getlist("garment")) if value.isascii() and value.isdigit() and len(value) <= 15]
        with db.transaction() as conn:
            ahead.set_worn(conn, day, numbers, date.today())
    except ahead.AheadError as error:
        return page(request, str(error), 400)
    except ValueError:
        return page(request, "请选择有效的日期。", 400)
    return RedirectResponse(back(request, "/wardrobe", notice="worn", day=day.isoformat()), status_code=303)


@router.post("/{kind}")
async def add(request: Request, kind: str):
    return await _change(request, "add", kind)


@router.post("/{kind}/{item_id:int}")
async def edit(request: Request, kind: str, item_id: int):
    return await _change(request, "edit", kind, item_id)


@router.post("/{kind}/{item_id:int}/delete")
async def delete(request: Request, kind: str, item_id: int):
    return await _change(request, "delete", kind, item_id)
