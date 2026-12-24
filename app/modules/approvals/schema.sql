-- 批准记录 module. One row per decision, written once and never edited.
-- `body` is the decision exactly as the approval engine recorded it, in canonical JSON.
-- Each hash covers the body and the previous hash, so an edited row breaks the chain.
CREATE TABLE IF NOT EXISTS approval_records (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id   TEXT NOT NULL UNIQUE,
    body        TEXT NOT NULL,
    prev        TEXT NOT NULL,
    hash        TEXT NOT NULL,
    recorded_at TEXT NOT NULL,             -- ISO-8601 UTC when LIFE-OS stored it
    agent    TEXT    GENERATED ALWAYS AS (json_extract(body, '$.agent')) VIRTUAL,
    verb     TEXT    GENERATED ALWAYS AS (json_extract(body, '$.effect.verb')) VIRTUAL,
    decision TEXT    GENERATED ALWAYS AS (json_extract(body, '$.decision')) VIRTUAL,
    at_ms    INTEGER GENERATED ALWAYS AS (json_extract(body, '$.at')) VIRTUAL
);
CREATE INDEX IF NOT EXISTS idx_approval_records_at ON approval_records (at_ms);

CREATE TRIGGER IF NOT EXISTS approval_records_no_update BEFORE UPDATE ON approval_records
BEGIN SELECT RAISE(ABORT, 'approval records are append-only'); END;
CREATE TRIGGER IF NOT EXISTS approval_records_no_delete BEFORE DELETE ON approval_records
BEGIN SELECT RAISE(ABORT, 'approval records are append-only'); END;
