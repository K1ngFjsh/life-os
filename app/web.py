"""Shared Jinja templates for one LIFE-OS instance."""
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

ROOT = Path(__file__).resolve().parent
MODULES = (
    ("cellar", "酒窖"), ("dining", "餐厅"), ("travel", "旅行"),
    ("remind", "提醒"), ("cards", "信用卡"), ("signals", "投资信号"), ("news", "新闻"),
)
templates = Jinja2Templates(directory=ROOT / "templates")


def csrf_field(request: Request) -> Markup:
    return Markup('<input type="hidden" name="csrf" value="{}">').format(request.state.csrf)


templates.env.globals.update(csrf_field=csrf_field, navigation=MODULES)


def render(request: Request, template: str, *, status_code: int = 200, **context):
    context.setdefault("navigation", request.app.state.navigation)
    return templates.TemplateResponse(request, template, context, status_code=status_code)
