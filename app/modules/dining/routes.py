from datetime import date

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from app.modules.dining import repo
from app.web import render

router = APIRouter()


def page(request: Request, error: str = "", status: int = 200):
    restaurants = repo.list_restaurants()
    selected = request.query_params.get("view", "all")
    views = {"all": "全部", "wish": "想去", "visited": "去过"}
    if selected not in views:
        selected = "all"
    visible = [r for r in restaurants if selected == "all" or r["status"] == selected]
    return render(request, "dining.html", restaurants=visible, views=views, selected=selected,
                  total=len(restaurants), visits=sum(r["visit_count"] for r in restaurants),
                  today=date.today().isoformat(), error=error, status_code=status)


@router.get("/dining")
def index(request: Request):
    return page(request)


@router.post("/dining/restaurants")
def save(request: Request, name: str = Form("")):
    name = name.strip()
    if not 1 <= len(name) <= 160:
        return page(request, "请输入 1 至 160 个字符的餐厅名称。", 400)
    repo.create_restaurant({"name": name})
    return RedirectResponse("/dining", status_code=303)


@router.post("/dining/restaurants/{rid:int}/visits")
def visit(request: Request, rid: int, visit_date: str = Form("")):
    if rid >= 2**63 or repo.get_restaurant(rid) is None:
        return page(request, "找不到这家餐厅。", 404)
    try:
        day = date.fromisoformat(visit_date)
    except ValueError:
        return page(request, "请选择有效的到访日期。", 400)
    if day > date.today():
        return page(request, "到访日期不能晚于今天。", 400)
    repo.add_visit(rid, {"date": day.isoformat()})
    return RedirectResponse("/dining", status_code=303)
