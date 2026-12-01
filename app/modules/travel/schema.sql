-- 旅行 module. All dates are plain 'YYYY-MM-DD' TEXT (no timezone); timestamps
-- (created_at) are ISO-8601 UTC.
CREATE TABLE IF NOT EXISTS trips (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    start_date  TEXT NOT NULL,
    end_date    TEXT NOT NULL,
    purpose     TEXT NOT NULL DEFAULT 'leisure' CHECK (purpose IN ('leisure', 'work', 'family', 'other')),
    companions  TEXT,
    notes       TEXT,
    cover_photo TEXT,
    approx      INTEGER NOT NULL DEFAULT 0,   -- 1 = entered by year only (按年份补录)
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trip_stops (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id  INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    city_id  INTEGER NOT NULL REFERENCES cities(id),
    arrive   TEXT,
    depart   TEXT,
    sort     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_trip_stops_trip ON trip_stops (trip_id, sort);

-- Derived from past trip stops (repo.sync_visited) plus manual 补录 ticks.
-- first_visit = earliest past stop date; NULL for undated backfill.
CREATE TABLE IF NOT EXISTS visited_countries (
    iso2        TEXT PRIMARY KEY REFERENCES countries(iso2),
    first_visit TEXT,
    source      TEXT NOT NULL CHECK (source IN ('trip', 'backfill')),
    note        TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS visited_cities (
    city_id     INTEGER PRIMARY KEY REFERENCES cities(id),
    first_visit TEXT,
    source      TEXT NOT NULL CHECK (source IN ('trip', 'backfill')),
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bucket_list (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    kind         TEXT NOT NULL DEFAULT 'country' CHECK (kind IN ('country', 'city', 'experience')),
    iso2         TEXT REFERENCES countries(iso2),
    city_id      INTEGER REFERENCES cities(id),
    title        TEXT NOT NULL,
    note         TEXT,
    best_months  TEXT,                       -- e.g. '11,12,1'
    priority     INTEGER NOT NULL DEFAULT 2 CHECK (priority BETWEEN 1 AND 3),   -- 1 = most wanted
    done_trip_id INTEGER REFERENCES trips(id) ON DELETE SET NULL,
    created_at   TEXT NOT NULL
);

-- Key/value settings for this installation.
CREATE TABLE IF NOT EXISTS travel_settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

-- 「AI 建议」 pitches for /travel/next, cached per (country, month).
CREATE TABLE IF NOT EXISTS travel_ai_pitch (
    iso2   TEXT NOT NULL,
    month  INTEGER NOT NULL,
    pitch  TEXT NOT NULL,                    -- JSON {"pitch": str, "todo": [str]}
    at     TEXT NOT NULL,
    PRIMARY KEY (iso2, month)
);
