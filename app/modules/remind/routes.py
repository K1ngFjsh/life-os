from datetime import date, timedelta

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app import db
from app.modules.ahead import repo as ahead
from app.modules.remind import repo
from app.web import render

router = APIRouter(prefix="/remind")
MESSAGES = {
    "created": "每日提醒已添加。", "done": "已标记完成。", "undo": "已撤销完成标记。",
    "title": "提醒名称须为 1 至 100 个字符。", "invalid": "找不到这次可操作的提醒，请核对周计划。",
}
LABELS = {"d": "已完成", "p": "已完成", "c": "已取消", "m": "未完成", "q": "待补记", "t": "待完成", "f": "待开始"}


def _week(value):
    try:
        offset = int(value)
    except (TypeError, ValueError):
        return 0
    return max(-52, min(52, offset))


def _monday(today, offset):
    return today + timedelta(days=7 * offset - today.weekday())


def page(request: Request, error: str = "", status: int = 200):
    today = date.today()
    offset = _week(request.query_params.get("week"))
    first = _monday(today, offset)
    with db.transaction(read_only=True) as conn:
        advice = ahead.for_page(conn, "remind", today)
    return render(request, "remind.html", advice=advice, days=repo.week_plan(first, today), today=today, offset=offset,
                  first=first, last=first + timedelta(days=6), labels=LABELS,
                  error=error, message=MESSAGES.get(request.query_params.get("notice")), status_code=status)


@router.get("")
def index(request: Request):
    return page(request)


@router.post("/new")
async def create(request: Request):
    form = await request.form()
    title = str(form.get("title", "")).strip()
    notice = "title"
    if 1 <= len(title) <= 100:
        repo.create_daily(title, date.today())
        notice = "created"
    return RedirectResponse("/remind?notice=" + notice, status_code=303)


@router.post("/{item_id:int}/feedback")
async def feedback(request: Request, item_id: int):
    form = await request.form()
    today = date.today()
    offset = _week(form.get("week"))
    action = form.get("action")
    notice = "invalid"
    if action in ("done", "undo"):
        try:
            key = date.fromisoformat(str(form.get("occ", "")))
        except ValueError:
            pass
        else:
            if repo.set_done(item_id, key, today, action == "done", _monday(today, offset)):
                notice = action
    return RedirectResponse(f"/remind?week={offset}&notice={notice}", status_code=303)
