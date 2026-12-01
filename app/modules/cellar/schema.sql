CREATE TABLE IF NOT EXISTS bottles (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    producer      TEXT,
    vintage       TEXT,
    age_statement TEXT,
    type          TEXT,
    abv           REAL,
    volume_ml     INTEGER,
    region        TEXT,
    country       TEXT,
    grape         TEXT,
    aroma_type    TEXT,
    description   TEXT,
    pairing       TEXT,
    drink_window  TEXT,
    tags          TEXT,
    info_source   TEXT,
    qty           INTEGER NOT NULL DEFAULT 0 CHECK (qty >= 0),
    notes         TEXT,
    price_hkd     REAL,
    price_note    TEXT,
    price_updated_at TEXT,
    match_key     TEXT    NOT NULL,
    photo         TEXT,
    location_id   INTEGER NOT NULL REFERENCES cellar_locations(id),
    scores        TEXT,
    created_at    TEXT,
    updated_at    TEXT
);

CREATE TABLE IF NOT EXISTS cellar_locations (
    id          INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL UNIQUE,
    sort        INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT
);

CREATE TABLE IF NOT EXISTS stock_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    bottle_id   INTEGER,
    bottle_name TEXT,
    delta       INTEGER,
    reason      TEXT,
    at          TEXT,
    note        TEXT
);

CREATE INDEX IF NOT EXISTS idx_stock_log_bottle ON stock_log (bottle_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_bottles_match_loc ON bottles (match_key, location_id);
