-- 信用卡还款 module. Stores a nickname and at most the LAST 4 digits — never a
-- full card number, CVV or expiry.
CREATE TABLE IF NOT EXISTS cards (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT    NOT NULL,
    bank           TEXT,
    last4          TEXT    CHECK (last4 IS NULL OR last4 GLOB '[0-9][0-9][0-9][0-9]'),
    statement_day  INTEGER CHECK (statement_day IS NULL OR statement_day BETWEEN 1 AND 31),
    due_day        INTEGER NOT NULL CHECK (due_day BETWEEN 1 AND 31),
    remind_days    INTEGER NOT NULL DEFAULT 3 CHECK (remind_days BETWEEN 0 AND 30),
    notes          TEXT,
    created_at     TEXT    NOT NULL,
    updated_at     TEXT    NOT NULL
);

-- One row per settled cycle: marking a cycle paid silences its alert.
CREATE TABLE IF NOT EXISTS card_payments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    card_id     INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    due_date    TEXT    NOT NULL,          -- YYYY-MM-DD of the cycle settled
    amount_hkd  REAL,
    paid_at     TEXT    NOT NULL,          -- ISO-8601 UTC
    UNIQUE (card_id, due_date)
);

CREATE INDEX IF NOT EXISTS idx_card_payments_card ON card_payments (card_id, due_date);
