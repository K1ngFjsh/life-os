from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from app.modules.news import repo
from app.web import render

router = APIRouter()


def page(request: Request, q: str = "", error: str = "", status: int = 200):
    return render(request, "news.html", items=repo.list_items(q), q=q, item=None,
                  error=error, status_code=status)


@router.get("/news")
def index(request: Request, q: str = ""):
    q = q.strip()
    if len(q) > 180:
        return page(request, error="搜索词最多可输入 180 个字符。", status=400)
    return page(request, q)


@router.get("/news/items/{item_id}")
def detail(request: Request, item_id: str):
    item = repo.get_item(item_id)
    if item is None:
        return page(request, error="找不到这条新闻。", status=404)
    return render(request, "news.html", item=item, q="", error="", items=[])


@router.post("/news/items")
def create(request: Request, title: str = Form(""), summary: str = Form("")):
    title, summary = title.strip(), summary.strip()
    if not 1 <= len(title) <= 180 or not 1 <= len(summary) <= 10_000:
        return page(request, error="请输入标题和正文。标题上限为 180 字，正文上限为 10,000 字。", status=400)
    item_id = repo.create_local_item(title, summary)
    return RedirectResponse("/news/items/" + item_id, status_code=303)
