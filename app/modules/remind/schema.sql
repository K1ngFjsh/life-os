-- 提醒 module. Dates 'YYYY-MM-DD', times 'HH:MM' (local time); timestamps UTC ISO.

-- 考试 / 目标: a countdown with an hour target; its key dates and study items point here.
CREATE TABLE IF NOT EXISTS remind_goals (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT NOT NULL,
    exam_date    TEXT,                       -- empty until the user fills the official date
    target_hours REAL,
    note         TEXT,
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS remind_topics (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id INTEGER NOT NULL REFERENCES remind_goals(id) ON DELETE CASCADE,
    name    TEXT NOT NULL,
    pct     INTEGER NOT NULL DEFAULT 0 CHECK (pct BETWEEN 0 AND 100),
    sort    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS remind_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('once', 'repeat')),
    category    TEXT NOT NULL DEFAULT '',    -- 'flight' for a flight (its children are offsets)
    -- once
    due_date    TEXT,
    due_time    TEXT,
    done_at     TEXT,
    -- repeat
    weekdays    TEXT,                        -- weekday numbers (Mon=0); empty = every_days
    every_days  INTEGER,
    start_date  TEXT,
    end_date    TEXT,
    time        TEXT,
    day_times   TEXT,                 -- per-weekday overrides of time (Mon=0)
    from_done   INTEGER NOT NULL DEFAULT 0,  -- interval counted from the day it was actually done
    count_total INTEGER,                     -- total occurrences in a counted series
    count_start INTEGER NOT NULL DEFAULT 0,  -- already done before tracking began
    measure     TEXT NOT NULL DEFAULT '',    -- 'hours': feedback records how long
    -- both
    lead_min    INTEGER NOT NULL DEFAULT 60, -- push this many minutes before
    parent_id   INTEGER REFERENCES remind_items(id) ON DELETE CASCADE,
    offset_min  INTEGER,                     -- child: minutes from the parent's due (negative = before)
    goal_id     INTEGER REFERENCES remind_goals(id) ON DELETE SET NULL,
    note        TEXT,
    url         TEXT,
    archived    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_remind_items_parent ON remind_items (parent_id);

-- One feedback per occurrence of a recurring item (keyed by its scheduled date).
CREATE TABLE IF NOT EXISTS remind_events (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id  INTEGER NOT NULL REFERENCES remind_items(id) ON DELETE CASCADE,
    occ_date TEXT NOT NULL,
    status   TEXT NOT NULL CHECK (status IN ('done', 'cancelled')),
    done_on  TEXT,                           -- the day it was actually done
    amount   REAL,                           -- hours, for measure='hours'
    note     TEXT,
    at       TEXT NOT NULL,
    UNIQUE (item_id, occ_date)
);

-- An occurrence moved to another day (推迟一天 / 挪). Keeps its key (from_date).
CREATE TABLE IF NOT EXISTS remind_moves (
    item_id   INTEGER NOT NULL REFERENCES remind_items(id) ON DELETE CASCADE,
    from_date TEXT NOT NULL,
    to_date   TEXT NOT NULL,
    at        TEXT NOT NULL,
    PRIMARY KEY (item_id, from_date)
);

-- Pause periods of a recurring item: paused on `paused_on`, resumed on `resumed_on` (NULL = still paused).
CREATE TABLE IF NOT EXISTS remind_pauses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id    INTEGER NOT NULL REFERENCES remind_items(id) ON DELETE CASCADE,
    paused_on  TEXT NOT NULL,     -- 'YYYY-MM-DD' (local) the day it was paused
    resumed_on TEXT,              -- 'YYYY-MM-DD' (local) the day it was resumed, NULL while paused
    at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_remind_pauses_item ON remind_pauses (item_id);

-- Days the user marked 没空.
CREATE TABLE IF NOT EXISTS remind_busy (
    day  TEXT PRIMARY KEY,
    note TEXT
);

-- Sent pushes and dismissed suggestions (dedup by tag).
CREATE TABLE IF NOT EXISTS remind_sent (
    tag TEXT PRIMARY KEY,
    at  TEXT NOT NULL
);

-- 月度摘要 paragraph per month (stored summary text).
CREATE TABLE IF NOT EXISTS remind_summaries (
    month TEXT PRIMARY KEY,                  -- 'YYYY-MM'
    text  TEXT NOT NULL,
    at    TEXT NOT NULL
);
