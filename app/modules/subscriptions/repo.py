"""Demo-only subscription schedules. No payment credentials or billing actions."""
import re
import secrets
import sqlite3
from contextlib import closing, contextmanager
from datetime import date, timedelta
from pathlib import Path

from app import db
from app.modules.cards.logic import has_long_digit_run
from app.modules.subscriptions.logic import CURRENCIES, FREQUENCIES, format_amount, next_due, parse_amount

PAYMENTS = {
    "wallet": "电子钱包", "bank": "银行转账 / 代扣", "apple": "Apple 账户",
    "google": "Google Play", "paypal": "PayPal", "alipay": "支付宝", "wechat": "微信支付", "other": "其他",
}
STATES = {"active": "续费中", "trial": "试用中", "stopped": "已停续"}
CATEGORIES = {
    "tools": "效率工具", "learning": "阅读学习", "media": "影音娱乐", "cloud": "云服务",
    "health": "运动健康", "life": "生活服务", "other": "其他", "uncategorized": "未分类",
}
FIELDS = ("name", "amount_minor", "currency", "frequency", "payment", "card_id", "anchor",
          "status", "cancel_by", "category")


class Conflict(Exception):
    """A stale form must not silently overwrite another edit."""


def _check_demo(conn):
    mode = conn.execute("SELECT mode FROM instance_info WHERE id = 1").fetchone()
    if not mode or mode[0] != "demo":
        raise ValueError("订阅预览仅适用于临时演示。")


@contextmanager
def _connection():
    with closing(sqlite3.connect(db.db_path().as_uri() + "?mode=ro&immutable=1", uri=True)) as read:
        _check_demo(read)
    with closing(db.get_connection()) as conn, conn:
        _check_demo(conn)
        yield conn


def initialize():
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    today = date.today()
    with _connection() as conn:
        conn.executescript("BEGIN IMMEDIATE;\n" + schema)
        if not any(row["name"] == "category" for row in conn.execute("PRAGMA table_info(subscriptions)")):
            conn.execute("ALTER TABLE subscriptions ADD COLUMN category TEXT NOT NULL DEFAULT 'uncategorized'")
        if conn.execute("SELECT 1 FROM subscriptions LIMIT 1").fetchone():
            return
        cards = list(_cards(conn))
        main_card = cards[0] if cards else "wallet"
        second_card = cards[1] if len(cards) > 1 else "paypal"
        examples = [
            ("青屿云盘", "6.90", "SGD", "monthly", main_card, 2, "active", None, "cloud"),
            ("海风听书", "12.00", "SGD", "monthly", "apple", 5, "trial", 3, "learning"),
            ("松墨设计室", "48.00", "USD", "yearly", second_card, 13, "active", None, "tools"),
            ("晴窗周刊", "2.50", "SGD", "weekly", "wallet", 6, "active", None, "learning"),
            ("折页笔记", "18.00", "USD", "quarterly", "paypal", 37, "active", None, "tools"),
            ("栖岸健身", "29.90", "SGD", "monthly", main_card, 9, "active", None, "health"),
            ("花屿鲜送", "16.80", "SGD", "biweekly", "wechat", 17, "active", None, "life"),
            ("暮光影厅", "9.90", "SGD", "monthly", "apple", 23, "active", None, "media"),
        ]
        for name, amount, currency, freq, method, offset, state, deadline, category in examples:
            values = dict(name=name, amount=amount, currency=currency, frequency=freq, payment=method,
                          anchor=(today + timedelta(days=offset)).isoformat(), status=state, category=category,
                          cancel_by=(today + timedelta(days=deadline)).isoformat() if deadline else "")
            _insert(conn, secrets.token_hex(16), _validate(conn, values, today))


def _cards(conn):
    return {f"card:{row['id']}": f"信用卡 · {row['name']}"
            for row in conn.execute("SELECT id, name FROM cards ORDER BY id")}


def _date(value):
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("请选择有效日期。") from exc
    if not 1900 <= parsed.year <= 2100:
        raise ValueError("请选择 1900 至 2100 年之间的日期。")
    return parsed


def _validate(conn, form, today):
    name = form["name"].strip()
    if not 1 <= len(name) <= 80 or any(not char.isprintable() for char in name):
        raise ValueError("订阅名称须为 1 至 80 个可见字符。")
    if has_long_digit_run(name):
        raise ValueError("请填写服务名称，避免输入卡号或账号。")
    frequency, currency, status = form["frequency"], form["currency"], form["status"]
    if frequency not in FREQUENCIES or currency not in CURRENCIES or status not in STATES:
        raise ValueError("请选择有效的频率、币种和续费状态。")
    category = form.get("category") or "uncategorized"
    if category not in CATEGORIES:
        raise ValueError("请选择有效的消费方向。")
    amount = parse_amount(form["amount"], currency)
    payment = form["payment"]
    card_id = None
    if payment in _cards(conn):
        card_id = int(payment.split(":")[1])
        payment = "card"
    elif payment not in PAYMENTS:
        raise ValueError("请选择当前演示中的支付方式。")
    anchor = _date(form["anchor"])
    deadline = _date(form["cancel_by"]) if form["cancel_by"] else None
    if status == "trial":
        if anchor <= today:
            raise ValueError("试用后的首次扣款日须晚于今天。请核对续费状态。")
        if not deadline or deadline > anchor:
            raise ValueError("试用须填写最晚取消日，且不能晚于首次扣款日。")
    if status == "active" and deadline and deadline > next_due(anchor, frequency, today):
        raise ValueError("最晚取消日不能晚于下次扣款日。")
    return (name, amount, currency, frequency, payment, card_id, anchor.isoformat(), status,
            deadline.isoformat() if deadline else None, category)


def _insert(conn, token, values):
    return conn.execute("""
        INSERT INTO subscriptions (token, name, amount_minor, currency, frequency, payment,
                                   card_id, anchor, status, cancel_by, category)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (token, *values)).lastrowid


def save(form, today, *, key=None):
    with _connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if key is None:
            token = form["token"]
            if not re.fullmatch(r"[0-9a-f]{32}", token):
                raise ValueError("请重新打开新增订阅表单。")
            current = conn.execute("SELECT * FROM subscriptions WHERE token = ?", (token,)).fetchone()
        else:
            current = conn.execute("SELECT * FROM subscriptions WHERE id = ?", (key,)).fetchone()
            if current is None:
                raise LookupError("找不到这项订阅。")
        if current is not None and "category" not in form:
            form = {**form, "category": current["category"]}
        values = _validate(conn, form, today)
        if current is None:
            return _insert(conn, token, values)
        if values == tuple(current[field] for field in FIELDS):
            return current["id"]
        if key is None or form["version"] != str(current["version"]):
            raise Conflict("该表单已保存过其他内容，请核对最新记录后重试。")
        conn.execute("""
            UPDATE subscriptions SET name=?, amount_minor=?, currency=?, frequency=?, payment=?,
                card_id=?, anchor=?, status=?, cancel_by=?, category=?, version=version+1 WHERE id=?
        """, (*values, key))
        return key


def snapshot(today):
    with _connection() as conn:
        conn.execute("BEGIN")
        methods = {**_cards(conn), **PAYMENTS}
        rows = conn.execute("SELECT * FROM subscriptions").fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item.pop("token")
        if item["card_id"] is not None:
            item["payment"] = f"card:{item['card_id']}"
        item["method"] = methods[item["payment"]]
        item["price"] = format_amount(item["amount_minor"], item["currency"])
        item["amount"] = item["price"].replace(",", "")
        item["anchor_date"] = date.fromisoformat(item["anchor"])
        item["due"] = None
        item["deadline"] = None
        item["state"] = STATES[item["status"]]
        if item["status"] != "stopped":
            item["due"] = next_due(item["anchor_date"], item["frequency"], today)
            if item["cancel_by"]:
                item["deadline"] = date.fromisoformat(item["cancel_by"])
            if item["status"] == "trial" and item["anchor_date"] <= today:
                item["state"] = "试用到期，待核对"
        items.append(item)
    items.sort(key=lambda item: (item["due"] or date.max, item["id"]))
    return items, methods


def alerts(items, today):
    due = sorted((item for item in items if item["deadline"] and item["deadline"] <= today + timedelta(days=7)),
                 key=lambda item: item["deadline"])
    return [(item["name"], f"最晚取消日 {item['deadline']}",
             "请核对续费" if item["deadline"] < today else "今天截止" if item["deadline"] == today else "即将截止",
             f"/subscriptions#sub-{item['id']}") for item in due]
