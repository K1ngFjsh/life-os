-- 待确认 module. A scan waits here until the owner decides. Nothing here changes stock by itself.
-- Only recognized text is stored, never the picture.
CREATE TABLE IF NOT EXISTS pending_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL CHECK (kind IN ('wine')),
    source      TEXT NOT NULL,             -- name of the key that sent it
    external_id TEXT NOT NULL,             -- the sender's own identifier, so a resend is ignored
    name        TEXT,                      -- NULL = could not be read
    producer    TEXT,
    vintage     TEXT,
    type        TEXT,
    volume_ml   INTEGER,
    position    TEXT,
    unsure      TEXT NOT NULL DEFAULT '[]',  -- JSON list of fields the scan was not sure about
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'added', 'matched', 'skipped')),
    bottle_id   INTEGER REFERENCES bottles(id) ON DELETE SET NULL,
    qty_added   INTEGER,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    UNIQUE (source, external_id)
);
CREATE INDEX IF NOT EXISTS idx_pending_items_status ON pending_items (status, id);
