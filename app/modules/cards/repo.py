"""Local monthly card cycles and payment records."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timezone

from app import db
from app.modules.cards.logic import card_status, due_in_month


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_card(name: str, last4: str | None, due_day: int, *, bank: str | None = None,
                statement_day: int | None = None, remind_days: int = 3, notes: str | None = None) -> int:
    now = _utc_now()
    with closing(db.get_connection()) as conn, conn:
        row = conn.execute(
            "INSERT INTO cards (name, last4, due_day, bank, statement_day, remind_days, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (name, last4, due_day, bank, statement_day, remind_days, notes, now, now),
        )
        return row.lastrowid


def edit_card(card_id: int, changes: dict) -> None:
    """Change only the given fields. Paid months stay paid when the due day changes."""
    with closing(db.get_connection()) as conn, conn:
        db.update_row(conn, "cards", card_id, {**changes, "updated_at": _utc_now()})
        if "due_day" in changes:
            for row in conn.execute("SELECT id, due_date FROM card_payments WHERE card_id = ?", (card_id,)).fetchall():
                due = date.fromisoformat(row["due_date"])
                conn.execute("UPDATE OR IGNORE card_payments SET due_date = ? WHERE id = ?",
                             (due_in_month(due.year, due.month, changes["due_day"]).isoformat(), row["id"]))


def delete_card(card_id: int) -> None:
    """Delete a card. The schema removes its payment records with it."""
    with closing(db.get_connection()) as conn, conn:
        conn.execute("DELETE FROM cards WHERE id = ?", (card_id,))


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


def record_payment(card_id: int, due: date, paid: bool, today: date, amount: float | None = None) -> bool:
    """Apply or undo the selected cycle. A repeated request keeps the existing state, and may add the amount."""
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
            if amount is not None:
                conn.execute("UPDATE card_payments SET amount_hkd = ? WHERE card_id = ? AND due_date = ?", (amount, *key))
            return True
        if _status(card, dates, today).due_date != due:
            return False
        conn.execute("INSERT INTO card_payments (card_id, due_date, amount_hkd, paid_at) VALUES (?, ?, ?, ?)", (*key, amount, _utc_now()))
        return True
