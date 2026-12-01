-- Shared geography. Each instance starts with empty reference tables.
CREATE TABLE IF NOT EXISTS countries (
    iso2        TEXT PRIMARY KEY,
    name_zh     TEXT NOT NULL,
    name_en     TEXT NOT NULL,
    continent   TEXT NOT NULL,
    un_member   INTEGER NOT NULL DEFAULT 0,
    region_kind TEXT NOT NULL DEFAULT 'country',
    lat         REAL,
    lng         REAL
);

CREATE TABLE IF NOT EXISTS cities (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name_zh      TEXT,
    name_en      TEXT NOT NULL,
    country_iso2 TEXT NOT NULL REFERENCES countries(iso2),
    admin1       TEXT NOT NULL DEFAULT '',
    lat          REAL,
    lng          REAL,
    geonames_id  INTEGER,
    UNIQUE (name_en, country_iso2, admin1)
);
