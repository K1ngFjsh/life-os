-- AI 授权. A key is useless until the owner turns on a module for it.
-- Revoking deletes the key. Only a digest of each key is stored.
CREATE TABLE IF NOT EXISTS access_keys (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE,
    kind         TEXT NOT NULL CHECK (kind IN ('reader', 'writer')),
    digest       TEXT NOT NULL UNIQUE,
    created_at   TEXT NOT NULL,
    last_used_at TEXT
);

CREATE TABLE IF NOT EXISTS access_grants (
    key_id     INTEGER NOT NULL REFERENCES access_keys(id) ON DELETE CASCADE,
    module     TEXT NOT NULL,
    granted_at TEXT NOT NULL,
    PRIMARY KEY (key_id, module)
);
