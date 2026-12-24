-- 训练 module. Health data: AI access needs its own separate permission.
CREATE TABLE IF NOT EXISTS training_sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    source       TEXT NOT NULL,            -- 'manual' or the name of the key that sent it
    external_id  TEXT,                     -- the sender's own identifier, so a resend is ignored
    exercise     TEXT NOT NULL,
    day          TEXT NOT NULL,            -- 'YYYY-MM-DD' local
    duration_s   INTEGER,
    reps         INTEGER NOT NULL CHECK (reps >= 0),
    unclear_reps INTEGER NOT NULL DEFAULT 0 CHECK (unclear_reps >= 0),  -- seen but not judged, never part of reps
    inputs       TEXT NOT NULL DEFAULT '[]',  -- JSON list: color, depth, band
    note         TEXT,
    created_at   TEXT NOT NULL,
    UNIQUE (source, external_id)
);
CREATE INDEX IF NOT EXISTS idx_training_sessions_day ON training_sessions (day);
