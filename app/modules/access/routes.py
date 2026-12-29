"""The owner's permission page, and the add-only entrance for devices."""
from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from app.modules.access import reader, repo
from app.modules.approvals import repo as approvals
from app.modules.pending import repo as pending
from app.modules.phone import repo as phone
from app.modules.training import repo as training
from app.web import render

router = APIRouter()
MESSAGES = {"saved": "授权已更新，马上生效。", "revoked": "钥匙已收回，下一次查询就会失败。",
            "signed_out": "已退出那台手机。它下一次连接就要重新登录。"}
MAX_ENTRY_BYTES = 64 * 1024


def _page(request: Request, error: str = "", status: int = 200, token: str = "", kind: str = ""):
    instance = request.app.state.instance
    return render(request, "access.html", phones=phone.sessions() if instance.mode == "private" else None, keys=repo.listing(), token=token, token_kind=kind, health=repo.HEALTH, suggest=repo.SUGGEST,
                  readable=repo.READABLE, writable=repo.WRITABLE, error=error, status_code=status,
                  labels={name: source.label for name, source in reader.SOURCES.items()},
                  address=instance.url, message=MESSAGES.get(request.query_params.get("notice")))


@router.get("/access")
def index(request: Request):
    return _page(request)


@router.post("/access/keys")
async def create(request: Request):
    form = await request.form()
    kind = str(form.get("kind", ""))
    try:
        token = repo.issue(str(form.get("name", "")), kind)
    except repo.AccessError as error:
        return _page(request, str(error), 400)
    # Shown in this response only. A redirect would have to store it.
    return _page(request, token=token, kind=kind)


@router.post("/access/keys/{key_id:int}")
async def update(request: Request, key_id: int):
    form = await request.form()
    if key_id >= 2**63:
        return _page(request, "这把钥匙已经收回。", 404)
    if form.get("action") == "revoke":
        repo.revoke(key_id)
        return RedirectResponse("/access?notice=revoked", status_code=303)
    try:
        repo.set_modules(key_id, {str(name) for name in form.getlist("module")},
                         health_confirmed=form.get("health_confirmed") == "yes")
    except repo.AccessError as error:
        return _page(request, str(error), 400)
    return RedirectResponse("/access?notice=saved", status_code=303)


@router.post("/access/phones/{session_id:int}")
async def sign_out_phone(request: Request, session_id: int):
    if session_id < 2**63:
        phone.sign_out(session_id)
    return RedirectResponse("/access?notice=signed_out", status_code=303)


def _store(key: dict, module: str, entry) -> bool:
    if module == "approvals":
        return approvals.append(entry)
    return (pending if module == "pending" else training).add(entry, key["name"])


@router.post("/api/inbox/{module}")
async def receive(request: Request, module: str):
    """Accept one new record from a device key. The security layer has already checked the key."""
    key = request.state.device
    if not await run_in_threadpool(repo.allowed, key["id"], module):
        return JSONResponse({"error": "这把钥匙不能写这个模块。"}, 403)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_ENTRY_BYTES:
            return JSONResponse({"error": "内容太大。"}, 413)
    try:
        created = await run_in_threadpool(_store, key, module, json.loads(body))
    except approvals.RecordConflict as error:
        return JSONResponse({"error": str(error)}, 409)
    except (approvals.RecordError, pending.PendingError, training.TrainingError) as error:
        return JSONResponse({"error": str(error)}, 400)
    except (ValueError, RecursionError):
        return JSONResponse({"error": "内容不是有效的 JSON。"}, 400)
    return JSONResponse({"stored": True, "new": created}, 201 if created else 200)
