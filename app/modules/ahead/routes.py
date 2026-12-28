from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app import db
from app.modules.ahead import repo
from app.web import render

router = APIRouter(prefix="/ahead")
MESSAGES = {"useful": "记下了，这条有用。", "later": "好，7 天内不再提。", "wrong": "好，不再这样猜。可以在页面下方改回来。",
            "undo": "已改回来。", "on": "已打开。", "off": "已关闭。", "packed": "已记下带了什么。回来后再说说哪些用上了。",
            "used": "已记下。下次同样的行程会用到。"}


def _page(request: Request, error: str = "", status: int = 200):
    with db.transaction(read_only=True) as conn:
        found, stopped, off = repo.predictions(conn, date.today()), repo.answered(conn), repo.off(conn)
    return render(request, "ahead.html", found=found, stopped=stopped, off=off, rules=repo.RULES, answers=repo.ANSWERS, error=error,
                  message=MESSAGES.get(request.query_params.get("notice")), status_code=status)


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
        return _page(request, "找不到这段行程。", 404)
    return render(request, "ahead_trip.html", **plan, low=low, rain=rain, started=plan["trip"]["start_date"] <= today.isoformat(),
                  outcomes=repo.OUTCOMES, error=error or bad, message=MESSAGES.get(request.query_params.get("notice")),
                  status_code=400 if bad and status == 200 else status)


@router.get("")
def index(request: Request):
    return _page(request)


@router.get("/trip/{trip_id:int}")
def trip(request: Request, trip_id: int):
    return _trip(request, trip_id)


def _number(value) -> int:
    value = str(value or "")
    return int(value) if value.isascii() and value.isdigit() and len(value) <= 15 else 0


@router.post("/trip/{trip_id:int}/{action}")
async def record(request: Request, trip_id: int, action: str):
    form = await request.form()
    if action == "packed":
        said = {_number(value): "packed" for value in form.getlist("thing")}
    elif action == "used":
        said = {_number(key[6:]): str(value) for key, value in form.items() if key.startswith("thing-")}
    else:
        return _trip(request, trip_id, "请选择一种处理方式。", 400)
    try:
        with db.transaction() as conn:
            repo.set_outcomes(conn, trip_id, said)
    except repo.AheadError as error:
        return _trip(request, trip_id, str(error), 400)
    return RedirectResponse(f"/ahead/trip/{trip_id}?notice={action}", status_code=303)


@router.post("/{action}")
async def change(request: Request, action: str):
    form = await request.form()
    rule, thing_id, notice = str(form.get("rule", "")), _number(form.get("thing")), action
    try:
        with db.transaction() as conn:
            if action == "answer":
                notice = str(form.get("answer", ""))
                repo.answer(conn, rule, thing_id, notice, date.today())
            elif action == "undo":
                repo.undo(conn, rule, thing_id)
            elif action in ("on", "off"):
                repo.switch(conn, rule, action == "on")
            else:
                raise repo.AheadError("请选择一种处理方式。")
    except repo.AheadError as error:
        return _page(request, str(error), 400)
    return RedirectResponse(f"/ahead?notice={notice}", status_code=303)
