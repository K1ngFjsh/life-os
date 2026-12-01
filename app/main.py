"""Application factory for one independently managed LIFE-OS instance."""
from contextlib import closing
from datetime import date
from importlib import import_module

from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles

from app import accounts, db
from app.web import MODULES, ROOT, render

_COUNTS = {
    "cellar": ("SELECT COALESCE(SUM(qty), 0) FROM bottles", "瓶在库"),
    "dining": ("SELECT COUNT(*) FROM restaurants", "家餐厅"),
    "travel": ("SELECT COUNT(*) FROM trips", "段行程"),
    "remind": ("SELECT COUNT(*) FROM remind_items WHERE archived = 0", "项提醒"),
    "cards": ("SELECT COUNT(*) FROM cards", "张卡片"),
    "signals": ("SELECT COUNT(*) FROM signal_days", "天记录"),
    "news": ("SELECT COUNT(*) FROM news_items", "篇新闻"),
}


def create_app(instance) -> FastAPI:
    app = FastAPI(title="LIFE-OS", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.instance = instance
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.get("/favicon.ico")
    def favicon():
        return Response(status_code=204)

    @app.get("/")
    def home(request: Request):
        with closing(db.get_connection()) as connection:
            tiles = []
            for slug, title in MODULES:
                query, unit = _COUNTS[slug]
                number = connection.execute(query).fetchone()[0]
                tiles.append((slug, title, number, unit))
            today = date.today()
            trip = connection.execute(
                "SELECT title, start_date, end_date FROM trips WHERE end_date >= ? "
                "ORDER BY start_date, id LIMIT 1", (today.isoformat(),)
            ).fetchone()
            news = connection.execute(
                "SELECT id, title, source FROM news_items ORDER BY published_at DESC, id DESC LIMIT 1"
            ).fetchone()
        return render(request, "home.html", tiles=tiles, trip=trip, news=news, today=today)

    for slug, _ in MODULES:
        routes = import_module(f"app.modules.{slug}.routes")
        app.include_router(routes.router)

    @app.middleware("http")
    async def select_space(request, call_next):
        with db.use_space(instance.database):
            return await call_next(request)

    accounts.configure(app, instance)
    return app
