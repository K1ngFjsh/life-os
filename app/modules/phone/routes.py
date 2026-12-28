"""The phone app's own entrance. accounts.InstanceSecurity has already checked Host, Origin and the token."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from app import accounts, db
from app.auth_routes import allow_attempt
from app.modules.ahead import repo as ahead
from app.modules.phone import repo, snapshot
from app.modules.phone.checks import Refused

router = APIRouter(prefix=accounts.APP_PATH.rstrip("/"))
MAX_BODY_BYTES = 256 * 1024


def _not_json() -> Refused:
    return Refused("内容不是有效的 JSON。", "LIFE-OS cannot read this request. Update the app or LIFE-OS.")


async def _body(request: Request) -> dict:
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_BODY_BYTES:
            raise Refused("内容太大。", "This is too large to send. Shorten it.", "too_large", 413)

    def constant(name):
        raise ValueError(name)

    try:
        data = json.loads(body, parse_constant=constant)
        json.dumps(data, ensure_ascii=False).encode("utf-8")  # Half of a character pair cannot be stored.
    except (ValueError, RecursionError):
        raise _not_json() from None
    if not isinstance(data, dict):
        raise _not_json()
    return data


async def _answer(request: Request, work) -> Response:
    """Run one change, then answer with its id and a fresh snapshot."""
    try:
        data = await _body(request)
        identifier = await run_in_threadpool(work, data)
    except Refused as refusal:
        return accounts.app_error(refusal.status, str(refusal), refusal.english, refusal.code)
    fresh = await run_in_threadpool(snapshot.take, request.state.phone["user"])
    return JSONResponse({"lifeos": 1, "id": identifier, "snapshot": fresh})


@router.post("/v1/session")
async def sign_in(request: Request):
    instance = request.app.state.instance
    if instance.mode != "private":
        return accounts.app_error(403, "演示不能用手机应用登录。请使用你自己的 LIFE-OS。",
                                  "The demo has no app sign-in. Use your own LIFE-OS.", "demo")
    if not accounts.owner_exists(instance):
        return accounts.app_error(403, "这个 LIFE-OS 还没有主人。请先在电脑上打开网页完成设置。",
                                  "This LIFE-OS has no owner yet. Finish the setup on its web page first.", "no_owner")
    try:
        data = await _body(request)
    except Refused as refusal:
        return accounts.app_error(refusal.status, str(refusal), refusal.english, refusal.code)
    username, password = data.get("username"), data.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        return accounts.app_error(400, "请填写用户名和密码。", "Enter your username and password.", "refused")
    if not allow_attempt(request):
        return accounts.app_error(429, "尝试次数过多，请一分钟后再试。", "Too many tries. Wait a minute, then try again.", "busy")
    if not await run_in_threadpool(accounts.check_password, instance, username, password):
        return accounts.app_error(401, "用户名或密码有误。", "The username or password is wrong.", "wrong_password")
    request.app.state.login_attempts.clear()
    token, expires = await run_in_threadpool(repo.sign_in, data.get("device"))
    return JSONResponse({"lifeos": 1, "token": token, "user": username.strip(),
                         "expires": datetime.fromtimestamp(expires, timezone.utc).isoformat()}, 201)


@router.delete("/v1/session")
def sign_out(request: Request):
    repo.sign_out(request.state.phone["id"])
    return Response(status_code=204)


@router.get("/v1/snapshot")
def read(request: Request):
    return JSONResponse({"lifeos": 1, "snapshot": snapshot.take(request.state.phone["user"])})


@router.get("/v1/plan")
def plan(request: Request):
    """The reminders of any week or month up to a year away, for the calendar."""
    today = date.today()
    try:
        first = date.fromisoformat(request.query_params.get("first", ""))
        length = int(request.query_params.get("days", ""))
    except ValueError:
        first, length = date.min, 0
    if not 1 <= length <= 42 or abs(first - today) > timedelta(days=400):
        return accounts.app_error(400, "日历只能看前后一年，每次最多 42 天。",
                                  "The calendar shows one year back and ahead, up to 42 days at a time.", "refused")
    return JSONResponse({"lifeos": 1, "days": snapshot.plan(first, today, length)})


@router.get("/v1/advice")
def advice(request: Request):
    """What LIFE-OS would tell the owner now, each with the module it belongs to."""
    with db.transaction(read_only=True) as conn:
        found = ahead.predictions(conn, date.today())
    return JSONResponse({"lifeos": 1, "advice": [
        {"kind": item["rule"], "module": ahead.HOMES[item["rule"]], "title": item["title"], "why": item["why"], "records": item["records"],
         "trip_id": int(item["page"].rsplit("/", 1)[1]) if item["rule"] == "trip" else None} for item in found]})


def _closet(trip_id: int) -> dict | None:
    with db.transaction(read_only=True) as conn:
        plan = ahead.trip_list(conn, trip_id, date.today())
    if plan is None:
        return None
    why = {item["thing_id"]: item["why"] for item in plan["items"]}
    return {"trip_id": trip_id, "title": plan["trip"]["title"], "days": plan["days"], "activity": plan["activity"], "missing": plan["missing"],
            "things": [{"thing_id": thing["thing_id"], "kind": thing["kind"], "id": thing["id"], "name": thing["name"], "status": thing["status"],
                        "why": why.get(thing["thing_id"]), "said": plan["known"].get(thing["thing_id"])} for thing in plan["owned"]]}


@router.get("/v1/trips/{trip_id:int}/closet")
def closet(trip_id: int):
    """The whole closet for one trip, so that the app or its helper can organize it."""
    found = _closet(trip_id)
    if found is None:
        return accounts.app_error(404, "找不到这段行程。", "This trip is not on record any more.", "gone")
    return JSONResponse({"lifeos": 1, "closet": found})


@router.post("/v1/trips/{trip_id:int}/closet")
async def pack(request: Request, trip_id: int):
    """Keep what the owner chose to bring."""
    def save(data):
        things, left = data.get("things"), data.get("left", [])
        if not all(isinstance(some, list) and len(some) <= 500 and all(isinstance(number, int) and not isinstance(number, bool) for number in some)
                   for some in (things, left)):
            raise Refused("请重新选择要带的东西。", "Choose what to bring again.")
        try:
            with db.transaction() as conn:
                said = {**dict.fromkeys(left, ""), **dict.fromkeys(things, "packed")}  # Left at home after all.
                known = (ahead.trip_list(conn, trip_id, date.today()) or {"known": {}})["known"]
                # What the owner said after the trip (used, not used, missed) is worth more than the list, so it stays.
                ahead.set_outcomes(conn, trip_id, {thing: word for thing, word in said.items() if known.get(thing) in (None, "", "packed")})
                ahead.drop_advice(conn, trip_id)
        except ahead.AheadError:
            raise Refused("这段行程或其中一样东西已不在记录里。", "This trip or one of these things is not on record any more.", "gone", 404) from None
        return trip_id
    return await _answer(request, save)


@router.post("/v1/actions")
async def act(request: Request):
    return await _answer(request, repo.act)


@router.post("/v1/inbox")
async def propose(request: Request):
    return await _answer(request, lambda data: repo.propose(data.get("items")))


@router.post("/v1/inbox/{identifier}/confirm")
async def confirm(request: Request, identifier: str):
    return await _answer(request, lambda data: repo.confirm(identifier, data.get("args")))


@router.post("/v1/inbox/{identifier}/settle")
async def settle(request: Request, identifier: str):
    return await _answer(request, lambda data: repo.settle(identifier, data.get("as")))


@router.api_route("/{rest:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def missing(rest: str):
    return accounts.app_error(404, "LIFE-OS 没有这个接口。请更新应用或 LIFE-OS。",
                              "LIFE-OS does not know this address. Update the app or LIFE-OS.", "missing")
