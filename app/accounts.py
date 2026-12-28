"""Single-owner authentication and request protection for a local instance."""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time
import traceback
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response

from app import db, vault
from app.instance import APPLICATION_ID, FORMAT, Instance, InstanceError
from app.modules.access import repo as access
from app.modules.phone import repo as phone
from app.owner import hashed, is_named, is_owner, set_password

# These paths use a key of their own instead of the owner's browser session.
KEYED_PATHS = {"/mcp": "reader", "/api/inbox/": "writer"}
# The phone app signs in with the owner's password, then uses a token that opens nothing else.
APP_PATH = "/api/app/"
SESSION_SECONDS = 14 * 24 * 3600
MAX_FORM_BYTES = 512 * 1024


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _session_cookie(instance: Instance) -> str:
    return "lifeos_session_" + instance.identifier


def owner_exists(instance: Instance) -> bool:
    """Known without opening the database: the setup key's box goes when the first owner is made."""
    return instance.mode == "private" and "setup" not in vault.read(instance.database.parent)["boxes"]


def claim_owner(instance: Instance, claim: str, username: str, password: str) -> str | None:
    """Make the first owner and open the database. Returns the recovery key, which is shown once and kept nowhere."""
    username = username.strip()
    if (instance.mode != "private" or not claim or len(claim) > 128
            or not 1 <= len(username) <= 80 or not 12 <= len(password) <= 1024):
        return None
    with vault.changing:
        return _claim(instance, claim, username, password)


def _claim(instance: Instance, claim: str, username: str, password: str) -> str | None:
    folder, database = instance.database.parent, instance.database
    keys = vault.read(folder)
    first_key = vault.open_box(keys["boxes"], "setup", claim)
    if first_key is None:
        return None
    recovery = vault.recovery_key()
    if vault.opens(database, first_key):
        # The setup key was in a readable file, and a disk may keep deleted files. From here on it opens nothing.
        data_key = secrets.token_bytes(32)
        with closing(db.connect(database, key=first_key)) as conn:
            if not _unclaimed(conn, claim):
                return None
        boxes = vault.owner_boxes(data_key, password, recovery)
        vault.change_key(database, first_key, {name: value for name, value in keys.items() if name != "next"}, data_key, boxes)
    else:
        # An earlier try stopped after the change of key. The password typed then is the only way on.
        data_key = vault.open_box(keys.get("next", {}), "password", password)
        if data_key is None and "next" in keys:
            raise vault.VaultError("上次设置停在一半。请填写上次用的密码再试。数据库还是空的，也可以换一个空目录重新开始。")
        if data_key is None or not vault.opens(database, data_key):
            raise vault.VaultError(vault.APART)
        boxes = {**keys["next"], "recovery": vault.lock(data_key, "recovery", recovery)}
    with closing(db.connect(database, key=data_key)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if _unclaimed(conn, claim):
            conn.execute("INSERT INTO instance_owner VALUES (1, ?, ?, ?, ?)", (username, *hashed(password)))
            conn.execute("UPDATE instance_info SET claim_digest=NULL WHERE id=1")
        elif not is_owner(conn, username, password):
            return None
    vault.write(folder, {**{name: value for name, value in keys.items() if name != "next"}, "confirmed": False, "boxes": boxes})
    # The setup key is already worthless even when local permissions prevent removal.
    try:
        instance.claim_file.unlink(missing_ok=True)
    except OSError:
        logging.getLogger(__name__).warning("认领码已经作废。请从实例目录手动删除认领码文件。")
    db.set_key(database, data_key)
    return recovery


def _unclaimed(conn, claim: str) -> bool:
    row = conn.execute("SELECT claim_digest FROM instance_info WHERE id = 1").fetchone()
    return bool(row and row[0]) and hmac.compare_digest(row[0], _digest(claim))


def new_recovery(instance: Instance, password: str) -> str | None:
    """Called at a sign-in on the web. A recovery key that nobody confirmed may never have been seen, so make another."""
    folder = instance.database.parent
    with vault.changing:
        keys = vault.read(folder)
        if keys["confirmed"]:
            return None
        data_key = vault.open_box(keys["boxes"], "password", password)
        if data_key is None:
            return None
        recovery = vault.recovery_key()
        vault.update(folder, keys, {**keys, "boxes": {**keys["boxes"], "recovery": vault.lock(data_key, "recovery", recovery)}})
        return recovery


def check_password(instance: Instance, username: str, password: str) -> bool:
    """Check the owner's sign-in. The first one after a start also opens the encrypted database."""
    if not 1 <= len(username) <= 80 or not 1 <= len(password) <= 1024:
        return False
    if db.is_locked(instance.database):
        with vault.changing:
            if db.is_locked(instance.database):  # Another sign-in may have opened it in the meantime.
                return _unlock(instance, username, password)
    with closing(db.connect(instance.database)) as conn:
        return is_owner(conn, username, password)


def _unlock(instance: Instance, username: str, password: str) -> bool:
    before = vault.read(instance.database.parent)
    found = vault.find(instance.database, password, ("password",))
    if found is None:
        return False
    data_key, keys = found
    with closing(db.connect(instance.database, key=data_key)) as conn, conn:
        check_identity(conn, instance)
        if not is_named(conn, username):
            return False
        if not is_owner(conn, None, password):
            # A change of password stopped before its last step. The box that just opened is the newer truth.
            set_password(conn, password)
    if keys != before:
        vault.update(instance.database.parent, before, keys)
    db.set_key(instance.database, data_key)
    return True


def check_identity(conn, instance: Instance) -> None:
    """The key file names the instance and its format. The database behind the lock must be that one."""
    row = conn.execute("SELECT mode, identifier FROM instance_info WHERE id=1").fetchone()
    if (conn.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID or conn.execute("PRAGMA user_version").fetchone()[0] != FORMAT
            or tuple(row or ()) != ("private", instance.identifier)):
        raise InstanceError(vault.APART)


def issue_session(response: Response, request: Request, instance: Instance) -> None:
    token = secrets.token_hex(32)
    now = int(time.time())
    old = request.cookies.get(_session_cookie(instance), "")
    with closing(db.connect(instance.database)) as conn, conn:
        conn.execute("DELETE FROM instance_sessions WHERE expires <= ? OR digest = ?", (now, _digest(old)))
        conn.execute("INSERT INTO instance_sessions VALUES (?, ?)", (_digest(token), now + SESSION_SECONDS))
    response.set_cookie(_session_cookie(instance), token, max_age=SESSION_SECONDS, path="/",
                        secure=request.url.scheme == "https", httponly=True, samesite="strict")
    # A form in this same answer already belongs to the new session.
    request.state.csrf = _csrf(instance, request.cookies.get(_seed_cookie(instance), ""), token)


def _seed_cookie(instance: Instance) -> str:
    return "lifeos_browser_" + instance.identifier


def _csrf(instance: Instance, seed: str, session: str) -> str:
    return hmac.digest(instance.csrf_key, (seed + "|" + session).encode("utf-8"), "sha256").hex()


def logout(response: Response, request: Request, instance: Instance) -> None:
    token = request.cookies.get(_session_cookie(instance), "")
    if not db.is_locked(instance.database):
        with closing(db.connect(instance.database)) as conn, conn:
            conn.execute("DELETE FROM instance_sessions WHERE digest = ?", (_digest(token),))
    response.delete_cookie(_session_cookie(instance), path="/", secure=request.url.scheme == "https",
                           httponly=True, samesite="strict")


def _user(instance: Instance, token: str) -> str | None:
    if len(token) != 64 or db.is_locked(instance.database):
        return None
    with closing(db.connect(instance.database)) as conn:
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
    if db.is_locked(instance.database):
        return None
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
                if scope["state"]["phone"] is None and db.is_locked(instance.database):
                    # The app answers this code with its sign-in screen, and the password opens the database.
                    answer = app_error(401, "LIFE-OS 重新启动后锁上了。请用密码登录来解锁。",
                                       "LIFE-OS restarted and is locked. Sign in with your password to open it.", "signed_out")
                elif scope["state"]["phone"] is None:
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
            if db.is_locked(instance.database):
                return await PlainTextResponse("LIFE-OS 已锁上。主人登录之后才能使用。", 503, {"Retry-After": "60"})(scope, receive, send)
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
        seed_name = _seed_cookie(instance)
        seed = request.cookies.get(seed_name, "")
        fresh = len(seed) != 64 or any(char not in "0123456789abcdef" for char in seed)
        if fresh:
            seed = secrets.token_hex(32)
        csrf = _csrf(instance, seed, session)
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
