-- Daily signal history, with one row per trading date.
CREATE TABLE IF NOT EXISTS signal_days (
    date        TEXT PRIMARY KEY,         -- YYYY-MM-DD (US close the state refers to)
    exposure    INTEGER NOT NULL,         -- 1 = holding, 0 = flat
    close       REAL,
    sma200      REAL,
    flip_level  REAL,
    seen_at     TEXT NOT NULL             -- ISO-8601 UTC when Life-OS first saw it
);
