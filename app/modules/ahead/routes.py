"""The closet page of one trip, and the owner's answers to advice shown in other modules. Advice has no page of its own."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app import db
from app.modules.ahead import repo
from app.modules.cellar.routes import page as cellar_page
from app.modules.remind.routes import page as remind_page
from app.modules.wardrobe.routes import page as closet_page
from app.web import render

router = APIRouter()
PAGES = {"cellar": cellar_page, "remind": remind_page, "wardrobe": closet_page}
MESSAGES = {"packed": "已记下带了什么。回来后再说说哪些用上了。", "used": "已记下。下次同样的行程会用到。",
            "dropped": "已去掉 AI 的清单。", "learned": "好，不再这样猜。可以在衣柜里改回来。"}


def _low(value: str) -> tuple[float | None, str]:
    """Read a temperature the owner typed. Anything else is refused rather than guessed."""
    if not value.strip():
        return None, ""
    try:
        low = float(value)
    except ValueError:
        low = 999.0
    return (low, "") if -60 <= low <= 60 else (None, "最低气温请填 -60 至 60 之间的数字。")


def _trip(request: Request, trip_id: int, error: str = "", status: int = 200):
    low, bad = _low(request.query_params.get("low", "")[:20])
    rain, today = request.query_params.get("rain") == "yes", date.today()
    with db.transaction(read_only=True) as conn:
        plan = repo.trip_list(conn, trip_id, today, low, rain)
    if plan is None:
        return closet_page(request, "找不到这段行程。", 404)
    return render(request, "trip_closet.html", **plan, low=low, rain=rain, started=plan["trip"]["start_date"] <= today.isoformat(),
                  outcomes=repo.OUTCOMES, error=error or bad, message=MESSAGES.get(request.query_params.get("notice")),
                  status_code=400 if bad and status == 200 else status)


@router.get("/wardrobe/trip/{trip_id:int}")
def trip(request: Request, trip_id: int):
    return _trip(request, trip_id)


def _number(value) -> int:
    value = str(value or "")
    return int(value) if value.isascii() and value.isdigit() and len(value) <= 15 else 0


@router.post("/wardrobe/trip/{trip_id:int}/{action}")
async def record(request: Request, trip_id: int, action: str):
    form = await request.form()
    said, notice = {}, action
    if action == "packed":
        said = {_number(value): "packed" for value in form.getlist("thing")}
    elif action == "used":
        said = {_number(key[6:]): str(value) for key, value in form.items() if key.startswith("thing-")}
    elif action not in ("dropped", "learned"):
        return _trip(request, trip_id, "请选择一种处理方式。", 400)
    try:
        with db.transaction() as conn:
            if action == "learned":
                repo.answer(conn, "item", _number(form.get("thing")), "wrong", date.today())
            elif action != "dropped":
                repo.set_outcomes(conn, trip_id, said)
            if action in ("packed", "dropped") and trip_id < 2**63:
                repo.drop_advice(conn, trip_id)
    except repo.AheadError as error:
        return _trip(request, trip_id, str(error), 400)
    return RedirectResponse(f"/wardrobe/trip/{trip_id}?notice={notice}", status_code=303)


@router.post("/advice/{action}")
async def change(request: Request, action: str):
    """Answer one piece of advice, or turn a kind on or off, then go back to the page it was on."""
    form = await request.form()
    rule, thing_id = str(form.get("rule", "")), _number(form.get("thing"))
    home = repo.HOMES.get("trip" if rule == "item" else rule, "wardrobe")
    try:
        with db.transaction() as conn:
            if action == "answer":
                repo.answer(conn, rule, thing_id, str(form.get("answer", "")), date.today())
            elif action == "undo":
                repo.undo(conn, rule, thing_id)
            elif action in ("on", "off"):
                repo.switch(conn, rule, action == "on")
            else:
                raise repo.AheadError("请选择一种处理方式。")
    except repo.AheadError as error:
        return PAGES[home](request, str(error), 400)
    return RedirectResponse(f"/{home}", status_code=303)
