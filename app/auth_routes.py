"""Local first-owner setup and login pages."""
from collections import deque
from time import monotonic

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import RedirectResponse

from app import accounts, db
from app.web import render

router = APIRouter()


def _page(request: Request, template: str, error: str = "", status: int = 200):
    response = render(request, template, error=error, locked=db.is_locked(request.app.state.instance.database))
    response.status_code = status
    return response


def _redirect(request: Request, setup: bool):
    instance = request.app.state.instance
    if instance.mode == "demo" or request.state.user:
        return RedirectResponse("/", 303)
    has_owner = accounts.owner_exists(instance)
    if has_owner == setup:
        return RedirectResponse("/login" if has_owner else "/setup", 303)
    return None


def allow_attempt(request: Request) -> bool:
    # This server runs one event loop and accepts only local connections.
    state = request.app.state
    if not hasattr(state, "login_attempts"):
        state.login_attempts = deque()
    attempts = state.login_attempts
    now = monotonic()
    while attempts and attempts[0] < now - 60:
        attempts.popleft()
    if len(attempts) >= 12:
        return False
    attempts.append(now)
    return True


@router.get("/setup")
async def setup_page(request: Request):
    return _redirect(request, True) or _page(request, "setup.html")


@router.post("/setup")
async def create_account(request: Request):
    redirect = _redirect(request, True)
    if redirect:
        return redirect
    if not allow_attempt(request):
        return _page(request, "setup.html", "尝试次数过多，请一分钟后再试。", 429)
    form = await request.form()
    username = str(form.get("username", "")).strip()
    password = str(form.get("password", ""))
    if not 1 <= len(username) <= 80 or not 12 <= len(password) <= 1024:
        return _page(request, "setup.html", "请填写用户名，并使用至少 12 个字符的密码。", 422)
    instance = request.app.state.instance
    recovery = await run_in_threadpool(accounts.claim_owner, instance, str(form.get("claim", "")).strip(),
                                       username, password)
    if not recovery:
        return _page(request, "setup.html", "认领码无效或已使用。", 403)
    request.app.state.login_attempts.clear()
    response = render(request, "setup.html", recovery=recovery)  # The only time it can be read.
    accounts.issue_session(response, request, instance)
    return response


@router.get("/login")
async def login_page(request: Request):
    return _redirect(request, False) or _page(request, "login.html")


@router.post("/login")
async def login_submit(request: Request):
    redirect = _redirect(request, False)
    if redirect:
        return redirect
    if not allow_attempt(request):
        return _page(request, "login.html", "尝试次数过多，请一分钟后再试。", 429)
    instance = request.app.state.instance
    form = await request.form()
    ok = await run_in_threadpool(accounts.check_password, instance, str(form.get("username", "")),
                                 str(form.get("password", "")))
    if not ok:
        return _page(request, "login.html", "用户名或密码有误。", 401)
    request.app.state.login_attempts.clear()
    response = RedirectResponse("/", 303)
    accounts.issue_session(response, request, instance)
    return response


@router.post("/logout")
async def logout_submit(request: Request):
    instance = request.app.state.instance
    response = RedirectResponse("/login" if instance.mode == "private" else "/", 303)
    if instance.mode == "private":
        accounts.logout(response, request, instance)
    return response
