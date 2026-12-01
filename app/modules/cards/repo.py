"""Local monthly card cycles and payment records."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timezone

from app import db
from app.modules.cards.logic import card_status


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_card(name: str, last4: str | None, due_day: int) -> int:
    now = _utc_now()
    with closing(db.get_connection()) as conn, conn:
        row = conn.execute(
            "INSERT INTO cards (name, last4, due_day, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (name, last4, due_day, now, now),
        )
        return row.lastrowid


def _status(card, paid, today):
    created = datetime.fromisoformat(card["created_at"].replace("Z", "+00:00"))
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return card_status(today, card["due_day"], card["remind_days"], paid, created.astimezone().date())


def overview(today: date) -> tuple[list, list]:
    with closing(db.get_connection()) as conn:
        payments = conn.execute(
            "SELECT p.*, c.name AS card_name FROM card_payments p JOIN cards c ON c.id = p.card_id "
            "ORDER BY p.paid_at DESC, p.id DESC"
        ).fetchall()
        paid = {}
        for row in payments:
            paid.setdefault(row["card_id"], set()).add(date.fromisoformat(row["due_date"]))
        cards = [(card, _status(card, paid.get(card["id"], ()), today))
                 for card in conn.execute("SELECT * FROM cards ORDER BY name COLLATE NOCASE, id")]
    cards.sort(key=lambda pair: pair[1].due_date)
    return cards, payments


def record_payment(card_id: int, due: date, paid: bool, today: date) -> bool:
    """Apply or undo the selected cycle. A repeated request keeps the existing state."""
    if not 1 <= card_id < 2**63:
        return False
    with closing(db.get_connection()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        card = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
        if card is None:
            return False
        key = (card_id, due.isoformat())
        if not paid:
            conn.execute("DELETE FROM card_payments WHERE card_id = ? AND due_date = ?", key)
            return True
        dates = {date.fromisoformat(row["due_date"]) for row in conn.execute(
            "SELECT due_date FROM card_payments WHERE card_id = ?", (card_id,)
        )}
        if due in dates:
            return True
        if _status(card, dates, today).due_date != due:
            return False
        conn.execute("INSERT INTO card_payments (card_id, due_date, paid_at) VALUES (?, ?, ?)", (*key, _utc_now()))
        return True
