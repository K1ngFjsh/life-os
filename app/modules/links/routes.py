from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app import db
from app.modules.ahead.repo import together
from app.modules.links import repo
from app.web import render

router = APIRouter(prefix="/links")
MESSAGES = {"linked": "已连接。", "removed": "已取消连接。", "saved": "已保存。", "deleted": "已删除。"}


def _page(request: Request, error: str = "", status: int = 200):
    query, kind = request.query_params.get("q", "").strip()[:120], request.query_params.get("kind", "")
    with db.transaction(read_only=True) as conn:
        things = repo.search(conn, query, kind, 60)
        used = {row[0] for row in conn.execute("SELECT DISTINCT kind FROM things")}
    return render(request, "links.html", things=things, query=query, kind=kind, kinds=repo.KINDS, used=used, totals=repo.totals(),
                  error=error, message=MESSAGES.get(request.query_params.get("notice")), status_code=status)


def _facts(conn, thing_id: int, query: str) -> dict | None:
    thing = repo.get(conn, thing_id)
    if thing is None:
        return None
    links = repo.connections(conn, thing_id)
    near = {link["id"] for link in links}
    found = repo.search(conn, query, limit=20) if query else []
    return {
        "thing": thing, "links": links, "names": repo.unlinked_people(conn, thing), "together": together(conn, thing),
        "further": [item for item in repo.related(conn, thing_id, 2) if item["step"] == 2 and item["id"] not in near],
        "found": [{**item, "choices": repo.choices(conn, thing["kind"], item["kind"])} for item in found if item["id"] != thing_id],
        "own": thing["kind"] in repo.OWN_KINDS, "page": repo.owner_page(thing),
    }


def _thing(request: Request, thing_id: int, error: str = "", status: int = 200):
    query = request.query_params.get("q", "").strip()[:120]
    with db.transaction(read_only=True) as conn:
        facts = _facts(conn, thing_id, query)
    if facts is None:
        return _page(request, error or "这条记录已经不在了。", 404)
    return render(request, "thing.html", **facts, query=query, kinds=repo.KINDS, error=error,
                  message=MESSAGES.get(request.query_params.get("notice")), status_code=status)


@router.get("")
def index(request: Request):
    return _page(request)


@router.get("/{thing_id:int}")
def one(request: Request, thing_id: int):
    return _thing(request, thing_id)


@router.post("/new")
async def new(request: Request):
    form = await request.form()
    try:
        with db.transaction() as conn:
            thing_id = repo.add_own(conn, str(form.get("kind", "")), str(form.get("label", "")), str(form.get("note", "")))
    except repo.LinkError as error:
        return _page(request, str(error), 400)
    return RedirectResponse(f"/links/{thing_id}?notice=saved", status_code=303)


@router.post("/{thing_id:int}/{action}")
async def change(request: Request, thing_id: int, action: str):
    form = await request.form()
    target = f"/links/{thing_id}"

    def number(key: str) -> int:
        value = str(form.get(key, ""))
        return int(value) if value.isascii() and value.isdigit() and len(value) <= 15 else 0

    try:
        with db.transaction() as conn:
            if action == "link":
                repo.add(conn, thing_id, number("to"), str(form.get("choice", "")))
                notice = "linked"
            elif action == "person":
                repo.link_person(conn, thing_id, str(form.get("name", "")))
                notice = "linked"
            elif action == "unlink":
                repo.remove(conn, number("link"))
                notice = "removed"
            elif action == "edit":
                repo.edit_own(conn, thing_id, str(form.get("label", "")), str(form.get("note", "")))
                notice = "saved"
            elif action == "delete":
                repo.delete_own(conn, thing_id)
                notice, target = "deleted", "/links"
            else:
                raise repo.LinkError("请选择一种处理方式。")
    except repo.LinkError as error:
        return _thing(request, thing_id, str(error), 400)
    return RedirectResponse(f"{target}?notice={notice}", status_code=303)
