"""Single-owner authentication and request protection for a local instance."""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import sqlite3
import time
import traceback
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response

from app import db
from app.instance import Instance
from app.modules.access import repo as access
from app.modules.phone import repo as phone

ITERATIONS = 600_000
# These paths use a key of their own instead of the owner's browser session.
KEYED_PATHS = {"/mcp": "reader", "/api/inbox/": "writer"}
# The phone app signs in with the owner's password, then uses a token that opens nothing else.
APP_PATH = "/api/app/"
SESSION_SECONDS = 14 * 24 * 3600
MAX_FORM_BYTES = 512 * 1024


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _password(password: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


def _session_cookie(instance: Instance) -> str:
    return "lifeos_session_" + instance.identifier


def owner_exists(instance: Instance) -> bool:
    with closing(sqlite3.connect(instance.database)) as conn:
        return conn.execute("SELECT 1 FROM instance_owner WHERE id=1").fetchone() is not None


def claim_owner(instance: Instance, claim: str, username: str, password: str) -> bool:
    if instance.mode != "private" or not claim or len(claim) > 128:
        return False
    username = username.strip()
    if not 1 <= len(username) <= 80 or not 12 <= len(password) <= 1024:
        return False
    with closing(sqlite3.connect(instance.database)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT claim_digest FROM instance_info WHERE id = 1").fetchone()
        if not row or not row[0] or not hmac.compare_digest(row[0], _digest(claim)):
            return False
        salt = secrets.token_bytes(16)
        conn.execute("INSERT INTO instance_owner VALUES (1, ?, ?, ?, ?)",
                     (username, salt, ITERATIONS, _password(password, salt, ITERATIONS)))
        conn.execute("UPDATE instance_info SET claim_digest=NULL WHERE id=1")
    # The hash is already invalidated even when local permissions prevent removal.
    try:
        instance.claim_file.unlink(missing_ok=True)
    except OSError:
        logging.getLogger(__name__).warning("认领码已经作废。请从实例目录手动删除认领码文件。")
    return True


def check_password(instance: Instance, username: str, password: str) -> bool:
    if not 1 <= len(username) <= 80 or not 1 <= len(password) <= 1024:
        return False
    with closing(sqlite3.connect(instance.database)) as conn:
        row = conn.execute("SELECT username, salt, iterations, password_hash FROM instance_owner WHERE id=1").fetchone()
    if row is None:
        return False
    match = hmac.compare_digest(_password(password, row[1], row[2]), row[3])
    return match and hmac.compare_digest(username.strip().encode("utf-8"), row[0].encode("utf-8"))


def issue_session(response: Response, request: Request, instance: Instance) -> None:
    token = secrets.token_hex(32)
    now = int(time.time())
    old = request.cookies.get(_session_cookie(instance), "")
    with closing(sqlite3.connect(instance.database)) as conn, conn:
        conn.execute("DELETE FROM instance_sessions WHERE expires <= ? OR digest = ?", (now, _digest(old)))
        conn.execute("INSERT INTO instance_sessions VALUES (?, ?)", (_digest(token), now + SESSION_SECONDS))
    response.set_cookie(_session_cookie(instance), token, max_age=SESSION_SECONDS, path="/",
                        secure=request.url.scheme == "https", httponly=True, samesite="strict")


def logout(response: Response, request: Request, instance: Instance) -> None:
    token = request.cookies.get(_session_cookie(instance), "")
    with closing(sqlite3.connect(instance.database)) as conn, conn:
        conn.execute("DELETE FROM instance_sessions WHERE digest = ?", (_digest(token),))
    response.delete_cookie(_session_cookie(instance), path="/", secure=request.url.scheme == "https",
                           httponly=True, samesite="strict")


def _user(instance: Instance, token: str) -> str | None:
    if len(token) != 64:
        return None
    with closing(sqlite3.connect(instance.database)) as conn:
        row = conn.execute(
            "SELECT o.username FROM instance_sessions s CROSS JOIN instance_owner o "
            "WHERE s.digest=? AND s.expires>? AND o.id=1", (_digest(token), int(time.time())),
        ).fetchone()
    return row[0] if row else None


def _same_origin(request: Request, origin_expected: str) -> bool:
    origin = request.headers.get("origin")
    if origin is not None:
        return origin == origin_expected
    reference = request.headers.get("referer")
    if not reference:
        return True
    try:
        parts = urlsplit(reference)
        return parts.scheme + "://" + parts.netloc == origin_expected
    except ValueError:
        return False


def _keyed(path: str) -> str | None:
    return next((kind for prefix, kind in KEYED_PATHS.items()
                 if path == prefix or prefix.endswith("/") and path.startswith(prefix)), None)


def _bearer(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


def _key(instance: Instance, request: Request, kind: str) -> dict | None:
    with db.use_space(instance.database):
        return access.authenticate(_bearer(request), kind)


def _phone(instance: Instance, request: Request) -> dict | None:
    with db.use_space(instance.database):
        return phone.authenticate(_bearer(request))


def app_error(status: int, message: str, english: str, code: str) -> JSONResponse:
    """Answer the phone app. It trusts an answer only when it carries the lifeos marker."""
    return JSONResponse({"lifeos": 1, "error": message, "error_en": english, "code": code}, status,
                        {"WWW-Authenticate": "Bearer"} if status == 401 else None)


class InstanceSecurity:
    def __init__(self, app, instance: Instance):
        self.app = app
        self.instance = instance
        self.hosts = {f"127.0.0.1:{instance.port}", f"localhost:{instance.port}"}
        if instance.public_origin:
            authority = urlsplit(instance.public_origin).netloc
            self.hosts = {authority}
            if ":" not in authority:
                self.hosts.add(authority + ":443")
        elif instance.port == 80:
            self.hosts.update(("127.0.0.1", "localhost"))

    async def _app(self, request: Request, hosts: list[str], host_ok: bool, send) -> None:
        """Serve the phone app's paths. Every answer is JSON with the marker, whatever goes wrong."""
        scope, instance, started = request.scope, self.instance, False

        async def private_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        try:
            answer = None
            origin = request.headers.get("origin")
            if not host_ok:
                answer = app_error(400, "地址和 LIFE-OS 的设置不符。请核对应用里填写的地址，以及启动时的 --public-origin。",
                                   "This address does not match the LIFE-OS settings. Check the address in the app and --public-origin.", "host")
            elif origin is not None and origin != self._origin(scope, hosts):
                answer = app_error(403, "来源不符。", "This request did not come from LIFE-OS or its app.", "origin")
            elif (request.method, scope["path"]) != ("POST", APP_PATH + "v1/session"):
                scope.setdefault("state", {})["phone"] = await run_in_threadpool(_phone, instance, request)
                if scope["state"]["phone"] is None:
                    answer = app_error(401, "登录已失效，请重新登录。", "You are signed out. Sign in again.", "signed_out")
            await (answer or self.app)(scope, request.receive, private_send)
        except Exception as error:
            # The message or the traceback could hold a record, so only the kind and the place are logged.
            place = traceback.extract_tb(error.__traceback__)[-1]
            logging.getLogger(__name__).error("手机应用的请求失败：%s（%s:%s）",
                                              type(error).__name__, Path(place.filename).name, place.lineno)
            if not started:
                await app_error(500, "LIFE-OS 出错了，这次没有完成。", "Something went wrong in LIFE-OS. This was not finished.",
                                "server")(scope, request.receive, private_send)

    def _origin(self, scope, hosts: list[str]) -> str:
        return self.instance.public_origin or scope["scheme"] + "://" + hosts[0].lower()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        instance = self.instance
        request = Request(scope, receive)
        hosts = request.headers.getlist("host")
        host_ok = (len(hosts) == 1 and hosts[0].lower() in self.hosts
                   and not (instance.public_origin and scope["scheme"] != "https"))
        if scope["path"].startswith(APP_PATH):
            return await self._app(request, hosts, host_ok, send)
        if not host_ok:
            return await PlainTextResponse("请求的主机或协议与实例设置不符。", 400)(scope, receive, send)
        kind = _keyed(scope["path"])
        if kind:
            origin = request.headers.get("origin")
            if origin is not None and origin != self._origin(scope, hosts):
                return await PlainTextResponse("来源不符。", 403)(scope, receive, send)
            key = await run_in_threadpool(_key, instance, request, kind)
            if key is None:
                return await PlainTextResponse("钥匙无效或已收回。", 401, {"WWW-Authenticate": "Bearer"})(
                    scope, receive, send)
            scope.setdefault("state", {})["reader" if kind == "reader" else "device"] = key

            async def private_send(message):
                if message["type"] == "http.response.start":
                    headers = MutableHeaders(scope=message)
                    headers["Cache-Control"] = "no-store"
                    headers["X-Content-Type-Options"] = "nosniff"
                await send(message)

            return await self.app(scope, receive, private_send)
        session = request.cookies.get(_session_cookie(instance), "")
        request.state.user = _user(instance, session) if instance.mode == "private" else None
        seed_name = "lifeos_browser_" + instance.identifier
        seed = request.cookies.get(seed_name, "")
        fresh = len(seed) != 64 or any(char not in "0123456789abcdef" for char in seed)
        if fresh:
            seed = secrets.token_hex(32)
        csrf = hmac.digest(instance.csrf_key, (seed + "|" + session).encode("utf-8"), "sha256").hex()
        request.state.csrf = csrf
        downstream_receive = receive
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            expected = self._origin(scope, hosts)
            if fresh or not _same_origin(request, expected):
                return await PlainTextResponse("来源不符或表单已过期。请重新打开本页。", 403)(scope, receive, send)
            token = request.headers.get("x-csrf-token", "")
            if not token:
                if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/x-www-form-urlencoded":
                    return await PlainTextResponse("表单验证失败。请刷新后重试。", 403)(scope, receive, send)
                body = bytearray()
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    body.extend(message.get("body", b""))
                    if len(body) > MAX_FORM_BYTES:
                        return await PlainTextResponse("表单太大。", 413)(scope, receive, send)
                    if not message.get("more_body", False):
                        break
                try:
                    values = parse_qs(body.decode("utf-8"), max_num_fields=256).get("csrf", [])
                except (ValueError, UnicodeError):
                    values = []
                token = values[0] if len(values) == 1 else ""
                replay = {"type": "http.request", "body": bytes(body), "more_body": False}

                async def replay_form():
                    nonlocal replay
                    if replay is not None:
                        message, replay = replay, None
                        return message
                    return await receive()

                downstream_receive = replay_form
            if not hmac.compare_digest(csrf.encode("ascii"), token.encode("utf-8")):
                return await PlainTextResponse("表单验证失败。请刷新后重试。", 403)(scope, receive, send)

        async def secure_send(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["Referrer-Policy"] = "same-origin"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Content-Security-Policy"] = (
                    "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
                    "object-src 'none'; img-src 'self' data:; form-action 'self'"
                )
                if fresh:
                    cookie = Response()
                    cookie.set_cookie(seed_name, seed, max_age=SESSION_SECONDS, path="/",
                                      httponly=True, secure=scope["scheme"] == "https", samesite="strict")
                    headers.append("set-cookie", cookie.headers["set-cookie"])
            await send(message)

        public = scope["path"] in {"/login", "/setup"} or scope["path"].startswith("/static/")
        if instance.mode == "private" and not request.state.user and not public:
            dest = "/login" if owner_exists(instance) else "/setup"
            return await RedirectResponse(dest, 303)(scope, downstream_receive, secure_send)
        return await self.app(scope, downstream_receive, secure_send)


def configure(app, instance: Instance) -> None:
    from app.auth_routes import router
    app.add_middleware(InstanceSecurity, instance=instance)
    app.include_router(router)
