-- The LIFE-OS phone app: sign-ins, suggestions that wait for the owner, and the changes made from the phone.

-- Only a digest of each token is stored. Signing a phone out deletes its row.
CREATE TABLE IF NOT EXISTS phone_sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    digest       TEXT NOT NULL UNIQUE,
    device       TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    last_used_at TEXT NOT NULL,
    expires      INTEGER NOT NULL          -- Unix seconds; moves forward each time the phone connects
);

-- Suggested changes. Nothing here has been stored in a module, and only the owner's confirmation does that.
CREATE TABLE IF NOT EXISTS phone_inbox (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id  TEXT NOT NULL UNIQUE,       -- made on the phone, so a resend is ignored
    module     TEXT NOT NULL,
    action     TEXT NOT NULL,
    args       TEXT NOT NULL,              -- JSON; replaced by what the owner confirmed
    unsure     TEXT NOT NULL,              -- JSON list of keys the AI was not sure about
    source     TEXT NOT NULL,
    note       TEXT,
    batch      TEXT,                       -- suggestions from one capture share it
    status     TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'added', 'matched', 'skipped')),
    created_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_phone_inbox_status ON phone_inbox (status, decided_at);

-- One row per change made from the phone, written in the same transaction as the change itself.
-- A repeated request_id therefore finds the first answer, and an interrupted request leaves nothing behind.
CREATE TABLE IF NOT EXISTS phone_changes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT UNIQUE,                -- a confirmed suggestion's client_id; NULL for a scan
    at         TEXT NOT NULL,
    source     TEXT NOT NULL,
    module     TEXT NOT NULL,
    action     TEXT NOT NULL,
    args       TEXT NOT NULL,              -- JSON
    before     TEXT,                       -- JSON of the record before the change
    result     TEXT NOT NULL               -- JSON of the record's id
);
