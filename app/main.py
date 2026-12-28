"""Application factory for one independently managed LIFE-OS instance."""
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from importlib import import_module

from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles

from app import accounts, db, mcp_server
from app.modules.access import routes as access_routes
from app.modules.ahead import repo as ahead_repo, routes as ahead_routes
from app.modules.cards import repo as cards_repo
from app.modules.links import repo as links_repo
from app.modules.phone import routes as phone_routes
from app.modules.remind import repo as reminder_repo
from app.web import MODULES, ROOT, render


@dataclass(frozen=True)
class Tile:
    value: int | str
    unit: str
    detail: str
    alerts: int = 0


def _dashboard(today: date) -> dict:
    yesterday = today - timedelta(days=1)
    plan = reminder_repo.week_plan(yesterday, today)
    cards, _ = cards_repo.overview(today)
    card_alerts = [
        (card["name"], f"到期 {status.due_date.isoformat()}", status.label, "/cards")
        for card, status in cards if status.alert
    ]
    labels = {"q": "待补记", "m": "已过期", "t": "今天待完成"}
    reminder_alerts = []
    for day in (yesterday, today):
        week = -1 if day == yesterday and today.weekday() == 0 else 0
        target = f"/remind?week={week}#day-{day.isoformat()}"
        for item, _, state in plan[day]:
            if state in labels:
                reminder_alerts.append((item["title"], day.isoformat(), labels[state], target))
    with closing(db.get_connection()) as conn:
        cellar = conn.execute("""
            SELECT coalesce(sum(qty), 0), count(DISTINCT location_id)
            FROM bottles WHERE qty > 0
        """).fetchone()
        dining = conn.execute("""
            SELECT count(*) AS total, count(CASE WHEN status = 'wish' THEN 1 END) AS wanted,
                   count(CASE WHEN status = 'visited' OR prior_visits > 0 OR EXISTS
                     (SELECT 1 FROM visits v WHERE v.restaurant_id = r.id) THEN 1 END) AS visited
            FROM restaurants r
        """).fetchone()
        month_visits = conn.execute(
            "SELECT count(*) FROM visits WHERE date BETWEEN ? AND ?",
            (today.replace(day=1).isoformat(), today.isoformat()),
        ).fetchone()[0]
        footprint = conn.execute("""
            WITH known_cities(id) AS (
                SELECT city_id FROM visited_cities UNION
                SELECT s.city_id FROM trip_stops s JOIN trips t ON t.id = s.trip_id
                WHERE coalesce(s.arrive, t.start_date) <= ?
            ), known_places(iso2) AS (
                SELECT iso2 FROM visited_countries UNION
                SELECT c.country_iso2 FROM cities c JOIN known_cities v ON v.id = c.id
            )
            SELECT count(CASE WHEN c.region_kind = 'country' THEN 1 END) AS countries,
                   count(CASE WHEN c.region_kind <> 'country' THEN 1 END) AS regions,
                   (SELECT count(*) FROM known_cities) AS cities
            FROM known_places v JOIN countries c ON c.iso2 = v.iso2
        """, (today.isoformat(),)).fetchone()
        trips = conn.execute("SELECT count(*) FROM trips").fetchone()[0]
        trip = conn.execute("""
            SELECT id, title, start_date, end_date, CAST(julianday(start_date) - julianday(?) AS INTEGER) AS ahead FROM trips
            WHERE end_date >= ? ORDER BY start_date, id LIMIT 1
        """, (today.isoformat(), today.isoformat())).fetchone()
        reminders = conn.execute("SELECT count(*) FROM remind_items WHERE archived = 0").fetchone()[0]
        signal = conn.execute("SELECT date, exposure, close FROM signal_days ORDER BY date DESC LIMIT 1").fetchone()
        approvals = conn.execute("SELECT count(*), max(at_ms) FROM approval_records").fetchone()
        waiting = conn.execute("SELECT (SELECT count(*) FROM pending_items WHERE status = 'open') + "
                               "(SELECT count(*) FROM phone_inbox WHERE status = 'open')").fetchone()[0]
        session = conn.execute(
            "SELECT title, day, count(*) OVER () AS total FROM (SELECT exercise AS title, day, created_at FROM training_sessions UNION ALL "
            "SELECT coalesce(name, '训练'), day, created_at FROM fitness_workouts) ORDER BY day DESC, created_at DESC LIMIT 1").fetchone()
        clothes = conn.execute("SELECT coalesce(sum(qty), 0), coalesce(sum(CASE WHEN status <> 'ready' THEN qty END), 0), "
                               "(SELECT count(*) FROM belongings) FROM garments").fetchone()
        closet = {item["page"]: item["title"] for item in ahead_repo.predictions(conn, today, ("trip",))}
        advised = len(ahead_repo.advised(conn, today))
        news_count = conn.execute("SELECT count(*) FROM news_items").fetchone()[0]
        news = conn.execute("""
            SELECT id, title, source FROM news_items ORDER BY published_at DESC, id DESC LIMIT 1
        """).fetchone()

    waiting += advised
    thing_total, link_total = links_repo.totals()
    today_pending = sum(state == "t" for _, _, state in plan[today])
    if trip and trip["ahead"] is not None and trip["ahead"] > 0:
        trip_detail = f"下一程：{trip['title']} · {trip['ahead']} 天后"
    elif trip:
        trip_detail = f"当前行程：{trip['title']}"
    else:
        trip_detail = "尚未安排下一程" if trips else "创建行程后可添加停靠站"
    if footprint["countries"] or footprint["regions"] or footprint["cities"]:
        places = f"{footprint['countries']} 国" if footprint["countries"] else ""
        if footprint["regions"]:
            places = (places + " + " if places else "") + f"{footprint['regions']} 地区"
        travel_value = (places + " · " if places else "") + f"{footprint['cities']} 城"
    else:
        travel_value = "尚无足迹"

    next_titles = (item["title"] for day, entries in plan.items() if day > today
                   for item, _, state in entries if state == "f")
    next_title = next(next_titles, None)
    reminder_detail = f"接下来：{next_title}" if next_title else (
        "查看周计划" if reminders else "添加提醒后查看周计划"
    )
    if signal:
        signal_detail = signal["date"]
        if signal["close"] is not None:
            signal_detail += f" · 收盘 {signal['close']:g}"
        signal_tile = Tile("持有" if signal["exposure"] else "空仓", "", signal_detail)
    else:
        signal_tile = Tile(0, "条记录", "还未登记信号")

    if cards:
        card, status = cards[0]
        card_tile = Tile(status.label, "", f"{card['name']} · {status.due_date.isoformat()}", len(card_alerts))
    else:
        card_tile = Tile(0, "张卡", "还未添加卡片")

    tiles = {
        "cellar": Tile(cellar[0], "瓶", f"分布在 {cellar[1]} 个仓位" if cellar[0] else "暂无在库酒款"),
        "dining": Tile(f"去过 {dining['visited']} 家" if dining["total"] else "尚无餐厅", "",
                       f"想去 {dining['wanted']} 家 · 本月 {month_visits} 次" if dining["total"] else "收藏餐厅，记录到访"),
        "travel": Tile(travel_value, "", trip_detail),
        "remind": Tile(f"今天 {today_pending} 项" if today_pending else "今天没有", "",
                       reminder_detail, len(reminder_alerts)),
        "cards": card_tile,
        "signals": signal_tile,
        "approvals": Tile(approvals[0], "条", f"最近 {datetime.fromtimestamp(approvals[1] / 1000):%Y-%m-%d %H:%M}"
                          if approvals[0] else "AI 请求的决定会记在这里"),
        "pending": Tile(waiting, "件", "等你点过才保存" if waiting else "没有等你确认的内容", waiting),
        "training": Tile(session["total"], "次", f"最近：{session['title']} · {session['day']}")
        if session else Tile(0, "次", "还未记录训练"),
        "wardrobe": Tile(clothes[0], "件", f"在洗或借出 {clothes[1]} 件 · 随身物品 {clothes[2]} 样"
                         if clothes[0] or clothes[2] else "记下衣服和出门要带的东西"),
        "links": Tile(link_total, "条连接", f"连起 {thing_total} 样东西" if thing_total else "记录之间的关系会列在这里"),
        "news": Tile(news_count, "篇", news["source"] if news else "还未收录新闻"),
    }
    return dict(tiles=tiles, trip=trip, news=news, card_alerts=card_alerts, reminder_alerts=reminder_alerts, closet=closet)


def create_app(instance) -> FastAPI:
    app = FastAPI(title="LIFE-OS", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.instance = instance
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.get("/favicon.ico")
    def favicon():
        return Response(status_code=204)

    @app.get("/")
    def home(request: Request):
        now = datetime.now()
        greeting = "早上好" if now.hour < 12 else "下午好" if now.hour < 18 else "晚上好"
        return render(request, "home.html", today=now.date(), greeting=greeting, **_dashboard(now.date()))

    for slug, _ in MODULES:
        routes = import_module(f"app.modules.{slug}.routes")
        app.include_router(routes.router)
    app.include_router(ahead_routes.router)
    app.include_router(access_routes.router)
    app.include_router(phone_routes.router)
    mcp_server.install(app, instance)

    @app.middleware("http")
    async def select_space(request, call_next):
        with db.use_space(instance.database):
            return await call_next(request)

    accounts.configure(app, instance)
    return app
