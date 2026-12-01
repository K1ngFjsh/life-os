CREATE TABLE IF NOT EXISTS restaurants (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    name               TEXT NOT NULL,
    name_local         TEXT,
    city_id            INTEGER REFERENCES cities(id),
    address            TEXT,
    lat                REAL,
    lng                REAL,
    website            TEXT,
    google_place_id    TEXT,
    cuisine            TEXT,
    price_band         TEXT,
    status             TEXT NOT NULL DEFAULT 'wish'
                       CHECK (status IN ('wish', 'visited', 'closed', 'guide')),
    description        TEXT,
    tags               TEXT,
    info_source        TEXT,
    booking_platform   TEXT,
    booking_url        TEXT,
    booking_url_source TEXT CHECK (booking_url_source IS NULL OR booking_url_source IN ('官网', 'Google', '手动')),
    booking_lead_note  TEXT,
    booking_rules      TEXT,
    prior_visits       INTEGER NOT NULL DEFAULT 0,
    geo_source         TEXT,
    geo_at             TEXT,
    kind               TEXT,
    cats               TEXT,
    created_at         TEXT,
    updated_at         TEXT
);
CREATE INDEX IF NOT EXISTS idx_restaurants_city ON restaurants (city_id);

CREATE TABLE IF NOT EXISTS guide_awards (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    guide         TEXT NOT NULL,
    value         TEXT,
    year          INTEGER,
    source_url    TEXT,
    verified      INTEGER NOT NULL DEFAULT 0 CHECK (verified IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_guide_awards_r ON guide_awards (restaurant_id);

CREATE TABLE IF NOT EXISTS visits (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    restaurant_id INTEGER NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    date          TEXT NOT NULL,
    meal          TEXT,
    rating        REAL CHECK (rating IS NULL OR (rating BETWEEN 0.5 AND 5 AND rating * 2 = ROUND(rating * 2))),
    companions    TEXT,
    occasion      TEXT,
    dishes        TEXT,
    notes         TEXT,
    spend_amount  REAL,
    spend_ccy     TEXT,
    pax           INTEGER,
    revisit       TEXT CHECK (revisit IS NULL OR revisit IN ('yes', 'maybe', 'no')),
    created_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_visits_r ON visits (restaurant_id);
CREATE INDEX IF NOT EXISTS idx_visits_date ON visits (date);

CREATE TABLE IF NOT EXISTS visit_photos (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    visit_id  INTEGER NOT NULL REFERENCES visits(id) ON DELETE CASCADE,
    path      TEXT NOT NULL,
    kind      TEXT
);

CREATE TABLE IF NOT EXISTS visit_wines (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    visit_id        INTEGER NOT NULL REFERENCES visits(id) ON DELETE CASCADE,
    bottle_id       INTEGER REFERENCES bottles(id) ON DELETE SET NULL,
    label           TEXT,
    source          TEXT CHECK (source IS NULL OR source IN ('byo', 'list')),
    corkage_amount  REAL,
    deducted        INTEGER NOT NULL DEFAULT 0 CHECK (deducted IN (0, 1))
);
