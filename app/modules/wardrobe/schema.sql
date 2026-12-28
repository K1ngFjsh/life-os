-- 衣柜 module. One row per garment, or per set of identical ones, that the owner really has.
CREATE TABLE IF NOT EXISTS garments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    category   TEXT NOT NULL CHECK (category IN ('top', 'bottom', 'outer', 'dress', 'shoes', 'underwear', 'accessory')),
    color      TEXT,
    warmth     INTEGER CHECK (warmth BETWEEN 1 AND 5),       -- 1 = high summer, 5 = deep winter; the owner's own judgement
    formality  TEXT CHECK (formality IN ('casual', 'smart', 'formal')),
    for_rain   INTEGER NOT NULL DEFAULT 0 CHECK (for_rain IN (0, 1)),  -- the owner uses it in rain; nothing was tested
    qty        INTEGER NOT NULL DEFAULT 1 CHECK (qty >= 1),
    status     TEXT NOT NULL DEFAULT 'ready' CHECK (status IN ('ready', 'laundry', 'lent')),
    place      TEXT,                                         -- where it is kept
    notes      TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 随身物品: things to bring that are not worn. The number of a travel document is never asked for.
CREATE TABLE IF NOT EXISTS belongings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('document', 'device', 'other')),
    expires_on TEXT,                                         -- YYYY-MM-DD
    every_trip INTEGER NOT NULL DEFAULT 0 CHECK (every_trip IN (0, 1)),
    notes      TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
