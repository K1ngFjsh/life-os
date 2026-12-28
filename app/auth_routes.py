"""Local first-owner setup and login pages."""
from collections import deque
from time import monotonic

from fastapi import APIRouter, Form, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import RedirectResponse, Response

from app import accounts, db, vault
from app.instance import InstanceError
from app.web import render

router = APIRouter()


def _page(request: Request, template: str, error: str = "", status: int = 200):
    response = render(request, template, error=error, locked=db.is_locked(request.app.state.instance.database))
    response.status_code = status
    return response


def _signed_in(request: Request, instance, recovery: str | None, again: bool = False):
    """Go on to LIFE-OS, or first show a recovery key. This answer is the only time it can be read."""
    session = Response()
    accounts.issue_session(session, request, instance)
    response = render(request, "setup.html", recovery=recovery, again=again) if recovery else RedirectResponse("/", 303)
    response.headers.append("set-cookie", session.headers["set-cookie"])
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
    try:
        recovery = await run_in_threadpool(accounts.claim_owner, instance, str(form.get("claim", "")).strip(),
                                           username, password)
    except (vault.VaultError, InstanceError) as error:
        return _page(request, "setup.html", str(error), 409)
    if not recovery:
        return _page(request, "setup.html", "认领码无效或已使用。", 403)
    request.app.state.login_attempts.clear()
    return _signed_in(request, instance, recovery)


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
    password = str(form.get("password", ""))
    try:
        ok = await run_in_threadpool(accounts.check_password, instance, str(form.get("username", "")), password)
        recovery = await run_in_threadpool(accounts.new_recovery, instance, password) if ok else None
    except (vault.VaultError, InstanceError) as error:
        return _page(request, "login.html", str(error), 409)
    if not ok:
        return _page(request, "login.html", "用户名或密码有误。", 401)
    request.app.state.login_attempts.clear()
    return _signed_in(request, instance, recovery, again=True)


@router.post("/recovery-saved")
def recovery_saved(request: Request, recovery: str = Form("", max_length=128)):
    instance = request.app.state.instance
    if instance.mode == "private" and not vault.confirm(instance.database.parent, recovery):
        response = render(request, "setup.html", replaced=True)
        response.status_code = 409
        return response
    return RedirectResponse("/", 303)


@router.post("/logout")
async def logout_submit(request: Request):
    instance = request.app.state.instance
    response = RedirectResponse("/login" if instance.mode == "private" else "/", 303)
    if instance.mode == "private":
        accounts.logout(response, request, instance)
    return response
