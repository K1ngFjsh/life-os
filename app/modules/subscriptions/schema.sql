CREATE TABLE IF NOT EXISTS subscriptions (
    id INTEGER PRIMARY KEY,
    token TEXT NOT NULL UNIQUE,
    version INTEGER NOT NULL DEFAULT 1,
    name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    currency TEXT NOT NULL,
    frequency TEXT NOT NULL,
    payment TEXT NOT NULL,
    card_id INTEGER REFERENCES cards(id) ON DELETE RESTRICT,
    anchor TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('active', 'trial', 'stopped')),
    cancel_by TEXT,
    category TEXT NOT NULL DEFAULT 'uncategorized',
    CHECK ((payment = 'card') = (card_id IS NOT NULL)),
    CHECK (status <> 'trial' OR (cancel_by IS NOT NULL AND cancel_by <= anchor))
);
