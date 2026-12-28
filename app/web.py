"""Shared Jinja templates for one LIFE-OS instance."""
import unicodedata
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

ROOT = Path(__file__).resolve().parent
MODULES = (
    ("cellar", "酒窖"), ("dining", "餐厅"), ("travel", "旅行"),
    ("remind", "提醒"), ("cards", "信用卡"), ("signals", "投资信号"), ("news", "新闻"),
    ("approvals", "批准记录"), ("pending", "待确认"), ("training", "训练"),
    ("wardrobe", "衣柜"), ("links", "知识图谱"), ("ahead", "想在前面"),
)
templates = Jinja2Templates(directory=ROOT / "templates")


def visible(value) -> str:
    """Spell out characters that hide or reorder text, so a record reads as what it is."""
    return "".join(f"⟨U+{ord(ch):04X}⟩" if unicodedata.category(ch) in {"Cc", "Cf", "Co", "Cn", "Zl", "Zp"} else ch
                   for ch in str(value))


def csrf_field(request: Request) -> Markup:
    return Markup('<input type="hidden" name="csrf" value="{}">').format(request.state.csrf)


templates.env.filters["visible"] = visible
templates.env.globals.update(csrf_field=csrf_field, navigation=MODULES)


def render(request: Request, template: str, *, status_code: int = 200, **context):
    return templates.TemplateResponse(request, template, context, status_code=status_code)
