"""Signed-in phones, waiting suggestions, and changes that are made exactly once."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from contextlib import closing
from datetime import date

from app import db
from app.modules.cellar.repo import utc_now
from app.modules.pending import repo as pending
from app.modules.phone import actions, snapshot
from app.modules.phone.checks import Refused, check_args, check_proposal, find
from app.text import clean_text

PREFIX = "lifeos_app_"
SESSION_SECONDS = 60 * 24 * 3600
MAX_ITEMS = 100


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def sign_in(device) -> tuple[str, int]:
    """Start a session for a phone whose owner has just given the right password."""
    token, now = PREFIX + secrets.token_urlsafe(32), int(time.time())
    name = clean_text(device)[:60] if isinstance(device, str) else ""
    with closing(db.get_connection()) as conn, conn:
        conn.execute("DELETE FROM phone_sessions WHERE expires <= ?", (now,))
        conn.execute("INSERT INTO phone_sessions (digest, device, created_at, last_used_at, expires) VALUES (?, ?, ?, ?, ?)",
                     (_digest(token), name or "手机", utc_now(), utc_now(), now + SESSION_SECONDS))
    return token, now + SESSION_SECONDS


def authenticate(token: str) -> dict | None:
    """Look the token up on every request, so signing a phone out takes effect at once."""
    if not token.startswith(PREFIX) or len(token) > 200:
        return None
    now = int(time.time())
    with closing(db.get_connection()) as conn, conn:
        row = conn.execute("SELECT s.id, o.username AS user FROM phone_sessions s CROSS JOIN instance_owner o "
                           "WHERE s.digest = ? AND s.expires > ? AND o.id = 1", (_digest(token), now)).fetchone()
        if row is None:
            return None
        conn.execute("UPDATE phone_sessions SET last_used_at = ?, expires = ? WHERE id = ?",
                     (utc_now(), now + SESSION_SECONDS, row["id"]))
        return dict(row)


def sign_out(session_id: int) -> None:
    with closing(db.get_connection()) as conn, conn:
        conn.execute("DELETE FROM phone_sessions WHERE id = ?", (session_id,))


def sessions() -> list[dict]:
    with closing(db.get_connection()) as conn:
        return [dict(row) for row in conn.execute(
            "SELECT id, device, created_at, last_used_at FROM phone_sessions WHERE expires > ? ORDER BY last_used_at DESC, id DESC",
            (int(time.time()),))]


def _earlier(conn, request_id: str, module: str, action: str):
    """Return the change already made under this number. A suggestion keeps its number when it is confirmed."""
    known = conn.execute("SELECT * FROM phone_changes WHERE request_id = ?", (request_id,)).fetchone()
    if known and (known["module"], known["action"]) != (module, action):
        raise _reused()
    return known


def _reused() -> Refused:
    # Answering "stored" to a different change would lose it without a word.
    return Refused("这个请求编号已经用在另一次改动上。这次没有保存，请再试一次。",
                   "This request number was already used for another change. Nothing was saved this time. Try again.")


def act(request: dict):
    """Make one change. The same request sent again gets the first answer and changes nothing."""
    if request.keys() != {"request_id", "module", "action", "args", "source"}:
        raise Refused("请求的格式不对。请更新应用或 LIFE-OS。", "LIFE-OS cannot read this request. Update the app or LIFE-OS.")
    request_id, module, action, args = (request[key] for key in ("request_id", "module", "action", "args"))
    if not isinstance(request_id, str) or not 1 <= len(request_id) <= 200 or request["source"] not in ("owner", "ai"):
        raise Refused("请求的编号或来源无效。", "The number or source of this request is not valid. Update the app or LIFE-OS.")
    with db.transaction() as conn:
        known = _earlier(conn, request_id, module, action)
        if known is None:
            return actions.apply(conn, module, action, args, request["source"], request_id)[0]
        # The owner may have corrected the suggestion while confirming it, so its args can differ from these.
        confirmed = conn.execute("SELECT 1 FROM phone_inbox WHERE client_id = ? AND status = 'added'", (request_id,)).fetchone()
        if not confirmed and json.loads(known["args"]) != check_args(module, action, args, date.today()):
            raise _reused()
        return json.loads(known["result"])


def propose(items) -> None:
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise Refused(f"一次最多发送 {MAX_ITEMS} 条建议。", f"Send at most {MAX_ITEMS} suggestions at a time.")
    now = utc_now()
    rows = [(item["client_id"], item["module"], item["action"], json.dumps(item["args"], ensure_ascii=False),
             json.dumps(item["unsure"]), item["source"], item["note"], item["group"], now) for item in map(check_proposal, items)]
    with db.transaction() as conn:
        conn.executemany(
            "INSERT INTO phone_inbox (client_id, module, action, args, unsure, source, note, batch, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(client_id) DO NOTHING", rows)


def _open(conn, identifier: str) -> tuple[str, dict]:
    match = re.fullmatch(r"(item|scan)-([0-9]{1,15})", identifier)
    table = {"item": "phone_inbox", "scan": "pending_items"}[match[1]] if match else None
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (int(match[2]),)).fetchone() if match else None
    if row is None:
        raise Refused("找不到这条待确认的内容。", "This item is no longer waiting. Refresh the list.", "gone", 404)
    if row["status"] != "open":
        raise Refused("这条已经处理过了。", "This was already decided.", "conflict", 409)
    return match[1], dict(row)


def confirm(identifier: str, args):
    """Store a suggestion as the owner corrected it. If that is refused, it stays open."""
    with db.transaction() as conn:
        kind, item = _open(conn, identifier)
        if kind == "scan":
            pending.claim(item["id"], "added")
            bottle, clean = actions.apply(conn, "cellar", "add_bottle", args, "device", reason="scan")
            pending.finish(item["id"], "added", bottle, clean["qty"])
            return bottle
        done = _earlier(conn, item["client_id"], item["module"], item["action"])
        if done:  # The same suggestion was stored straight from its card. Show what was stored then.
            result, clean = json.loads(done["result"]), json.loads(done["args"])
        else:
            result, clean = actions.apply(conn, item["module"], item["action"], args, item["source"], item["client_id"])
        conn.execute("UPDATE phone_inbox SET status = 'added', args = ?, decided_at = ? WHERE id = ?",
                     (json.dumps(clean, ensure_ascii=False), utc_now(), item["id"]))
        return result


def settle(identifier: str, status) -> None:
    """Close a suggestion without storing anything."""
    if status not in ("skipped", "matched"):
        raise Refused("请选择跳过，或标为已有记录。", "Choose Skip or Already on record.")
    with db.transaction() as conn:
        kind, item = _open(conn, identifier)
        if kind == "scan":
            (pending.skip if status == "skipped" else pending.match)(item["id"])
        else:
            conn.execute("UPDATE phone_inbox SET status = ?, decided_at = ? WHERE id = ?", (status, utc_now(), item["id"]))


def _shown(conn, field: dict, value) -> str:
    """Write a value the way the owner reads it. A record that is gone is shown by its number."""
    if value is None:
        return "清空"
    if isinstance(value, bool):
        return "是" if value else "否"
    if field["type"] == "enum":
        return next((option["label"]["zh"] for option in field["options"] if option["value"] == str(value)), str(value))
    if isinstance(value, list):
        return "、".join("周" + "一二三四五六日"[day] if 0 <= day <= 6 else str(day) for day in value)
    if field["type"] == "ref":
        found = snapshot.RECORDS[field["ref"]](conn, value)
        if found:
            return snapshot.label(found[0])
        return f"#{value}"
    return str(value)


def waiting() -> list[dict]:
    """List open suggestions with every field written out, for the web page."""
    found = []
    with db.transaction(read_only=True) as conn:
        for row in conn.execute("SELECT * FROM phone_inbox WHERE status = 'open' ORDER BY id DESC").fetchall():
            spec, args, unsure = find(row["module"], row["action"]), json.loads(row["args"]), json.loads(row["unsure"])
            found.append({**dict(row), "label": spec["label"]["zh"], "given": args, "doubts": unsure, "facts": [
                (field["label"]["zh"], _shown(conn, field, args[field["key"]]), field["key"] in unsure)
                for field in spec["fields"] if field["key"] in args]})
    return found
