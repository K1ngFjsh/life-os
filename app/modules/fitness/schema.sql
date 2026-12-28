-- 训练计划, 训练记录 and body weight. Health data: never linked in 知识图谱, and an AI needs its own separate permission.
-- A number is never used again: a suggestion or a workout that names an old one must not reach a newer record.
CREATE TABLE IF NOT EXISTS fitness_plans (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    days       TEXT NOT NULL,                       -- one line per exercise under each day, see fitness/logic.py
    active     INTEGER NOT NULL DEFAULT 0 CHECK (active IN (0, 1)),
    note       TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_fitness_active ON fitness_plans (active) WHERE active = 1;

CREATE TABLE IF NOT EXISTS fitness_workouts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    day        TEXT NOT NULL,                       -- YYYY-MM-DD
    name       TEXT,                                -- the day of the plan it was
    plan_id    INTEGER REFERENCES fitness_plans(id) ON DELETE SET NULL,
    sets       TEXT NOT NULL,                       -- one line per exercise, see fitness/logic.py
    minutes    INTEGER CHECK (minutes BETWEEN 1 AND 1440),
    feeling    TEXT CHECK (feeling IN ('easy', 'right', 'hard')),
    note       TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fitness_day ON fitness_workouts (day);

-- Exercises the owner added. In a plan or a workout they are written as own-<id>.
CREATE TABLE IF NOT EXISTS fitness_exercises (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    muscle     TEXT NOT NULL,
    equipment  TEXT,
    measure    TEXT NOT NULL CHECK (measure IN ('weight', 'reps', 'time', 'distance')),
    note       TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fitness_weights (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    day        TEXT NOT NULL UNIQUE,
    weight_kg  REAL NOT NULL CHECK (weight_kg BETWEEN 20 AND 400),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
