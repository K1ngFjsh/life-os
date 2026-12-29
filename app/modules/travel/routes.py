from datetime import date

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from app import db
from app.modules.ahead import repo as ahead
from app.modules.travel import repo
from app.web import render

router = APIRouter()
PURPOSES = {"leisure": "休闲", "work": "工作", "family": "家庭", "other": "其他"}


def page(request: Request, error: str = "", status: int = 200):
    trips = repo.list_itineraries()
    today = date.today().isoformat()
    views = {"all": "全部", "planned": "进行中与计划", "past": "已结束"}
    selected = request.query_params.get("view", "all")
    if selected not in views:
        selected = "all"
    visible = [trip for trip in trips if selected == "all" or
               (trip["end_date"] >= today) == (selected == "planned")]
    planned = request.query_params.get("planned", "")
    popup = None
    if planned.isascii() and planned.isdigit() and len(planned) <= 15:
        with db.transaction(read_only=True) as conn:
            popup = ahead.prompt(conn, int(planned), date.today())
    return render(request, "travel.html", popup=popup, trips=visible, total=len(trips), views=views,
                  selected=selected, purposes=PURPOSES, today=today, error=error, status_code=status)


@router.get("/travel")
def index(request: Request):
    return page(request)


@router.post("/travel/trips")
def trip(request: Request, title: str = Form(""), start_date: str = Form(""), end_date: str = Form(""),
         purpose: str = Form("leisure")):
    title = title.strip()
    if not 1 <= len(title) <= 160:
        return page(request, "请输入 1 至 160 个字符的行程名称。", 400)
    try:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    except ValueError:
        return page(request, "请选择有效的出发和结束日期。", 400)
    if end < start:
        return page(request, "结束日期不能早于出发日期。", 400)
    if end.year > 2200:
        return page(request, "请检查年份。", 400)
    if purpose not in PURPOSES:
        return page(request, "请选择行程的目的。", 400)
    trip_id = repo.create_trip({"title": title, "start_date": start.isoformat(), "end_date": end.isoformat(), "purpose": purpose})
    return RedirectResponse(f"/travel?planned={trip_id}", status_code=303)


@router.post("/travel/trips/{trip_id:int}/stops")
def stop(request: Request, trip_id: int, city: str = Form(""), country_code: str = Form("")):
    if trip_id >= 2**63 or repo.get_trip(trip_id) is None:
        return page(request, "找不到这段行程。", 404)
    city, code = city.strip(), country_code.strip().upper()
    if not 1 <= len(city) <= 120:
        return page(request, "请输入 1 至 120 个字符的城市名称。", 400)
    if len(code) != 2 or not code.isascii() or not code.isalpha():
        return page(request, "国家或地区代码须为两个英文字母。", 400)
    repo.add_manual_stop(trip_id, city, code)
    return RedirectResponse("/travel", status_code=303)
