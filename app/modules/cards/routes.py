from datetime import date
import re

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app.modules.cards import logic, repo
from app.web import render

router = APIRouter(prefix="/cards")
MESSAGES = {
    "created": "卡片已添加。", "paid": "本期已记为还款。", "undone": "已撤销该期的还款记录。",
    "name": "卡片名称须为 1 至 60 个字符。",
    "digits": "卡片名称不能包含完整卡号。尾号仅可填写 4 位数字。",
    "day": "每月还款日须为 1 至 31 的整数。", "cycle": "未找到这张卡或待还账期，请核对当前页面。",
}


@router.get("")
def index(request: Request):
    cards, payments = repo.overview(date.today())
    return render(request, "cards.html", cards=cards, payments=payments,
                  message=MESSAGES.get(request.query_params.get("notice")))


@router.post("/new")
async def create(request: Request):
    form = await request.form()
    name = str(form.get("name", "")).strip()
    tail = str(form.get("last4", "")).strip()
    raw_day = str(form.get("due_day", "")).strip()
    if not 1 <= len(name) <= 60:
        notice = "name"
    elif logic.has_long_digit_run(name) or (tail and not re.fullmatch(r"[0-9]{4}", tail)):
        notice = "digits"
    elif not re.fullmatch(r"[0-9]{1,2}", raw_day) or not 1 <= int(raw_day) <= 31:
        notice = "day"
    else:
        repo.create_card(name, tail or None, int(raw_day))
        notice = "created"
    return RedirectResponse("/cards?notice=" + notice, status_code=303)


async def _payment(request: Request, card_id: int, paid: bool):
    form = await request.form()
    try:
        due = date.fromisoformat(str(form.get("due_date", "")))
    except ValueError:
        accepted = False
    else:
        accepted = repo.record_payment(card_id, due, paid, date.today())
    notice = ("paid" if paid else "undone") if accepted else "cycle"
    return RedirectResponse("/cards?notice=" + notice, status_code=303)


@router.post("/{card_id:int}/paid")
async def mark(request: Request, card_id: int):
    return await _payment(request, card_id, True)


@router.post("/{card_id:int}/unpaid")
async def undo(request: Request, card_id: int):
    return await _payment(request, card_id, False)
