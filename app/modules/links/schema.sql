-- 知识图谱: what exists and how it is connected. Every module keeps its own tables, and this layer points at them.

-- One row per thing. A trip or a shirt points back to its module's row; a person comes from the names written in trips and visits.
CREATE TABLE IF NOT EXISTS things (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,
    row_id     TEXT,                          -- NULL for a note, the name in lower case for a person
    module     TEXT NOT NULL,                 -- the AI permission that covers this thing
    label      TEXT NOT NULL,
    note       TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (kind, row_id)
);

-- The kinds of link that make sense. Any other is refused.
CREATE TABLE IF NOT EXISTS link_types (
    rel       TEXT NOT NULL,
    from_kind TEXT NOT NULL,                  -- '*' = any
    to_kind   TEXT NOT NULL,
    label     TEXT NOT NULL,                  -- how it reads from the first thing
    back      TEXT NOT NULL,                  -- how it reads from the second
    PRIMARY KEY (rel, from_kind, to_kind)
);
INSERT OR IGNORE INTO link_types VALUES
    ('goes_to', 'trip', 'city', '去', '有行程'), ('located_in', 'restaurant', 'city', '在', '有餐厅'),
    ('located_in', 'city', 'country', '属于', '包含'), ('visit_of', 'visit', 'restaurant', '去的是', '到访'),
    ('drank', 'visit', 'bottle', '喝了', '喝于'), ('with', 'trip', 'person', '同行', '一起去过'),
    ('with', 'visit', 'person', '同席', '一起吃过'), ('for', 'reminder', 'trip', '为了', '要办的事'),
    ('packed', 'trip', 'garment', '带了', '带去过'), ('packed', 'trip', 'belonging', '带了', '带去过'),
    ('forgot', 'trip', 'garment', '忘了带', '被忘过'), ('forgot', 'trip', 'belonging', '忘了带', '被忘过'),
    ('about', 'news', '*', '关于', '有新闻'), ('about', 'note', '*', '关于', '有笔记'),
    ('same_as', '*', '*', '是同一个', '是同一个'), ('related', '*', '*', '相关', '相关');

CREATE TABLE IF NOT EXISTS links (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    from_id    INTEGER NOT NULL REFERENCES things(id) ON DELETE CASCADE,
    rel        TEXT NOT NULL,
    to_id      INTEGER NOT NULL REFERENCES things(id) ON DELETE CASCADE,
    state      TEXT NOT NULL CHECK (state IN ('confirmed', 'suggested', 'rejected')),
    origin     TEXT NOT NULL CHECK (origin IN ('record', 'owner', 'ai')),  -- 'record' = follows from the module's own row
    reason     TEXT,                          -- an AI must say why
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    decided_at TEXT,                          -- when the owner answered an AI's suggestion
    CHECK (from_id <> to_id),
    CHECK (origin <> 'ai' OR reason IS NOT NULL AND (state = 'suggested' OR decided_at IS NOT NULL)),
    UNIQUE (from_id, rel, to_id)
);
CREATE INDEX IF NOT EXISTS idx_links_to ON links (to_id, rel);

CREATE TRIGGER IF NOT EXISTS links_known_type BEFORE INSERT ON links
WHEN NOT EXISTS (
    SELECT 1 FROM link_types t JOIN things a ON a.id = NEW.from_id JOIN things b ON b.id = NEW.to_id
    WHERE t.rel = NEW.rel AND t.from_kind IN ('*', a.kind) AND t.to_kind IN ('*', b.kind)
      AND (t.rel <> 'same_as' OR a.kind = b.kind))
BEGIN SELECT RAISE(ABORT, 'this kind of link is not allowed'); END;

-- The database itself keeps this layer in step, so no module has to remember it.
-- One trigger adds both the thing and its link, because SQLite does not promise an order between two triggers.
-- 训练 is health data and gets no things and no links.

-- trips
CREATE TRIGGER IF NOT EXISTS links_trips_add AFTER INSERT ON trips
BEGIN
    INSERT INTO things (kind, row_id, module, label) VALUES ('trip', NEW.id, 'travel', NEW.title);
END;
CREATE TRIGGER IF NOT EXISTS links_trips_name AFTER UPDATE ON trips WHEN NEW.title IS NOT OLD.title
BEGIN
    UPDATE things SET label = NEW.title, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE kind = 'trip' AND row_id = CAST(NEW.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_trips_gone AFTER DELETE ON trips
BEGIN
    DELETE FROM things WHERE kind = 'trip' AND row_id = CAST(OLD.id AS TEXT);
END;

-- cities
CREATE TRIGGER IF NOT EXISTS links_cities_add AFTER INSERT ON cities
BEGIN
    INSERT INTO things (kind, row_id, module, label) VALUES ('city', NEW.id, 'places', coalesce(NEW.name_zh, NEW.name_en));
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(NEW.id AS TEXT)), 'located_in',
           (SELECT id FROM things WHERE kind = 'country' AND row_id = CAST(NEW.country_iso2 AS TEXT)), 'confirmed', 'record'
    WHERE NEW.country_iso2 IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;
CREATE TRIGGER IF NOT EXISTS links_cities_name AFTER UPDATE ON cities WHEN coalesce(NEW.name_zh, NEW.name_en) IS NOT coalesce(OLD.name_zh, OLD.name_en)
BEGIN
    UPDATE things SET label = coalesce(NEW.name_zh, NEW.name_en), updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE kind = 'city' AND row_id = CAST(NEW.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_cities_gone AFTER DELETE ON cities
BEGIN
    DELETE FROM things WHERE kind = 'city' AND row_id = CAST(OLD.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_cities_moved AFTER UPDATE OF country_iso2 ON cities WHEN NEW.country_iso2 IS NOT OLD.country_iso2
BEGIN
    DELETE FROM links WHERE origin = 'record' AND rel = 'located_in'
    AND from_id = (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(OLD.id AS TEXT))
    AND to_id = (SELECT id FROM things WHERE kind = 'country' AND row_id = CAST(OLD.country_iso2 AS TEXT))
    AND NOT EXISTS (SELECT 1 FROM cities x WHERE x.id = OLD.id AND x.country_iso2 = OLD.country_iso2);
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(NEW.id AS TEXT)), 'located_in',
           (SELECT id FROM things WHERE kind = 'country' AND row_id = CAST(NEW.country_iso2 AS TEXT)), 'confirmed', 'record'
    WHERE NEW.country_iso2 IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;

-- countries
CREATE TRIGGER IF NOT EXISTS links_countries_add AFTER INSERT ON countries
BEGIN
    INSERT INTO things (kind, row_id, module, label) VALUES ('country', NEW.iso2, 'places', NEW.name_zh);
END;
CREATE TRIGGER IF NOT EXISTS links_countries_name AFTER UPDATE ON countries WHEN NEW.name_zh IS NOT OLD.name_zh
BEGIN
    UPDATE things SET label = NEW.name_zh, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE kind = 'country' AND row_id = CAST(NEW.iso2 AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_countries_gone AFTER DELETE ON countries
BEGIN
    DELETE FROM things WHERE kind = 'country' AND row_id = CAST(OLD.iso2 AS TEXT);
END;

-- restaurants
CREATE TRIGGER IF NOT EXISTS links_restaurants_add AFTER INSERT ON restaurants
BEGIN
    INSERT INTO things (kind, row_id, module, label) VALUES ('restaurant', NEW.id, 'dining', NEW.name);
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'restaurant' AND row_id = CAST(NEW.id AS TEXT)), 'located_in',
           (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(NEW.city_id AS TEXT)), 'confirmed', 'record'
    WHERE NEW.city_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;
CREATE TRIGGER IF NOT EXISTS links_restaurants_name AFTER UPDATE ON restaurants WHEN NEW.name IS NOT OLD.name
BEGIN
    UPDATE things SET label = NEW.name, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE kind = 'restaurant' AND row_id = CAST(NEW.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_restaurants_gone AFTER DELETE ON restaurants
BEGIN
    DELETE FROM things WHERE kind = 'restaurant' AND row_id = CAST(OLD.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_restaurants_moved AFTER UPDATE OF city_id ON restaurants WHEN NEW.city_id IS NOT OLD.city_id
BEGIN
    DELETE FROM links WHERE origin = 'record' AND rel = 'located_in'
    AND from_id = (SELECT id FROM things WHERE kind = 'restaurant' AND row_id = CAST(OLD.id AS TEXT))
    AND to_id = (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(OLD.city_id AS TEXT))
    AND NOT EXISTS (SELECT 1 FROM restaurants x WHERE x.id = OLD.id AND x.city_id = OLD.city_id);
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'restaurant' AND row_id = CAST(NEW.id AS TEXT)), 'located_in',
           (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(NEW.city_id AS TEXT)), 'confirmed', 'record'
    WHERE NEW.city_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;

-- visits
CREATE TRIGGER IF NOT EXISTS links_visits_add AFTER INSERT ON visits
BEGIN
    INSERT INTO things (kind, row_id, module, label) VALUES ('visit', NEW.id, 'dining', NEW.date || ' ' || coalesce(NEW.meal, '到访'));
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'visit' AND row_id = CAST(NEW.id AS TEXT)), 'visit_of',
           (SELECT id FROM things WHERE kind = 'restaurant' AND row_id = CAST(NEW.restaurant_id AS TEXT)), 'confirmed', 'record'
    WHERE NEW.restaurant_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;
CREATE TRIGGER IF NOT EXISTS links_visits_name AFTER UPDATE ON visits WHEN NEW.date || ' ' || coalesce(NEW.meal, '到访') IS NOT OLD.date || ' ' || coalesce(OLD.meal, '到访')
BEGIN
    UPDATE things SET label = NEW.date || ' ' || coalesce(NEW.meal, '到访'), updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE kind = 'visit' AND row_id = CAST(NEW.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_visits_gone AFTER DELETE ON visits
BEGIN
    DELETE FROM things WHERE kind = 'visit' AND row_id = CAST(OLD.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_visits_moved AFTER UPDATE OF restaurant_id ON visits WHEN NEW.restaurant_id IS NOT OLD.restaurant_id
BEGIN
    DELETE FROM links WHERE origin = 'record' AND rel = 'visit_of'
    AND from_id = (SELECT id FROM things WHERE kind = 'visit' AND row_id = CAST(OLD.id AS TEXT))
    AND to_id = (SELECT id FROM things WHERE kind = 'restaurant' AND row_id = CAST(OLD.restaurant_id AS TEXT))
    AND NOT EXISTS (SELECT 1 FROM visits x WHERE x.id = OLD.id AND x.restaurant_id = OLD.restaurant_id);
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'visit' AND row_id = CAST(NEW.id AS TEXT)), 'visit_of',
           (SELECT id FROM things WHERE kind = 'restaurant' AND row_id = CAST(NEW.restaurant_id AS TEXT)), 'confirmed', 'record'
    WHERE NEW.restaurant_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;

-- bottles
CREATE TRIGGER IF NOT EXISTS links_bottles_add AFTER INSERT ON bottles
BEGIN
    INSERT INTO things (kind, row_id, module, label) VALUES ('bottle', NEW.id, 'cellar', NEW.name);
END;
CREATE TRIGGER IF NOT EXISTS links_bottles_name AFTER UPDATE ON bottles WHEN NEW.name IS NOT OLD.name
BEGIN
    UPDATE things SET label = NEW.name, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE kind = 'bottle' AND row_id = CAST(NEW.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_bottles_gone AFTER DELETE ON bottles
BEGIN
    DELETE FROM things WHERE kind = 'bottle' AND row_id = CAST(OLD.id AS TEXT);
END;

-- remind_items
CREATE TRIGGER IF NOT EXISTS links_remind_items_add AFTER INSERT ON remind_items WHEN NEW.archived = 0
BEGIN
    INSERT INTO things (kind, row_id, module, label) VALUES ('reminder', NEW.id, 'remind', NEW.title);
END;
CREATE TRIGGER IF NOT EXISTS links_remind_items_name AFTER UPDATE ON remind_items WHEN NEW.title IS NOT OLD.title
BEGIN
    UPDATE things SET label = NEW.title, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE kind = 'reminder' AND row_id = CAST(NEW.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_remind_items_gone AFTER DELETE ON remind_items
BEGIN
    DELETE FROM things WHERE kind = 'reminder' AND row_id = CAST(OLD.id AS TEXT);
END;

-- cards
CREATE TRIGGER IF NOT EXISTS links_cards_add AFTER INSERT ON cards
BEGIN
    INSERT INTO things (kind, row_id, module, label) VALUES ('card', NEW.id, 'cards', NEW.name);
END;
CREATE TRIGGER IF NOT EXISTS links_cards_name AFTER UPDATE ON cards WHEN NEW.name IS NOT OLD.name
BEGIN
    UPDATE things SET label = NEW.name, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE kind = 'card' AND row_id = CAST(NEW.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_cards_gone AFTER DELETE ON cards
BEGIN
    DELETE FROM things WHERE kind = 'card' AND row_id = CAST(OLD.id AS TEXT);
END;

-- garments
CREATE TRIGGER IF NOT EXISTS links_garments_add AFTER INSERT ON garments
BEGIN
    INSERT INTO things (kind, row_id, module, label) VALUES ('garment', NEW.id, 'wardrobe', NEW.name);
END;
CREATE TRIGGER IF NOT EXISTS links_garments_name AFTER UPDATE ON garments WHEN NEW.name IS NOT OLD.name
BEGIN
    UPDATE things SET label = NEW.name, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE kind = 'garment' AND row_id = CAST(NEW.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_garments_gone AFTER DELETE ON garments
BEGIN
    DELETE FROM things WHERE kind = 'garment' AND row_id = CAST(OLD.id AS TEXT);
END;

-- belongings
CREATE TRIGGER IF NOT EXISTS links_belongings_add AFTER INSERT ON belongings
BEGIN
    INSERT INTO things (kind, row_id, module, label) VALUES ('belonging', NEW.id, 'wardrobe', NEW.name);
END;
CREATE TRIGGER IF NOT EXISTS links_belongings_name AFTER UPDATE ON belongings WHEN NEW.name IS NOT OLD.name
BEGIN
    UPDATE things SET label = NEW.name, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE kind = 'belonging' AND row_id = CAST(NEW.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_belongings_gone AFTER DELETE ON belongings
BEGIN
    DELETE FROM things WHERE kind = 'belonging' AND row_id = CAST(OLD.id AS TEXT);
END;

-- news_items
CREATE TRIGGER IF NOT EXISTS links_news_items_add AFTER INSERT ON news_items
BEGIN
    INSERT INTO things (kind, row_id, module, label) VALUES ('news', NEW.id, 'news', NEW.title);
END;
CREATE TRIGGER IF NOT EXISTS links_news_items_name AFTER UPDATE ON news_items WHEN NEW.title IS NOT OLD.title
BEGIN
    UPDATE things SET label = NEW.title, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE kind = 'news' AND row_id = CAST(NEW.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS links_news_items_gone AFTER DELETE ON news_items
BEGIN
    DELETE FROM things WHERE kind = 'news' AND row_id = CAST(OLD.id AS TEXT);
END;

-- trip_stops
CREATE TRIGGER IF NOT EXISTS links_trip_stops_add AFTER INSERT ON trip_stops
BEGIN
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'trip' AND row_id = CAST(NEW.trip_id AS TEXT)), 'goes_to',
           (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(NEW.city_id AS TEXT)), 'confirmed', 'record'
    WHERE NEW.city_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;
CREATE TRIGGER IF NOT EXISTS links_trip_stops_gone AFTER DELETE ON trip_stops
BEGIN
    DELETE FROM links WHERE origin = 'record' AND rel = 'goes_to'
    AND from_id = (SELECT id FROM things WHERE kind = 'trip' AND row_id = CAST(OLD.trip_id AS TEXT))
    AND to_id = (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(OLD.city_id AS TEXT))
    AND NOT EXISTS (SELECT 1 FROM trip_stops x WHERE x.trip_id = OLD.trip_id AND x.city_id = OLD.city_id);
END;
CREATE TRIGGER IF NOT EXISTS links_trip_stops_moved AFTER UPDATE OF city_id ON trip_stops WHEN NEW.city_id IS NOT OLD.city_id
BEGIN
    DELETE FROM links WHERE origin = 'record' AND rel = 'goes_to'
    AND from_id = (SELECT id FROM things WHERE kind = 'trip' AND row_id = CAST(OLD.trip_id AS TEXT))
    AND to_id = (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(OLD.city_id AS TEXT))
    AND NOT EXISTS (SELECT 1 FROM trip_stops x WHERE x.trip_id = OLD.trip_id AND x.city_id = OLD.city_id);
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'trip' AND row_id = CAST(NEW.trip_id AS TEXT)), 'goes_to',
           (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(NEW.city_id AS TEXT)), 'confirmed', 'record'
    WHERE NEW.city_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;

-- visit_wines
CREATE TRIGGER IF NOT EXISTS links_visit_wines_add AFTER INSERT ON visit_wines
BEGIN
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'visit' AND row_id = CAST(NEW.visit_id AS TEXT)), 'drank',
           (SELECT id FROM things WHERE kind = 'bottle' AND row_id = CAST(NEW.bottle_id AS TEXT)), 'confirmed', 'record'
    WHERE NEW.bottle_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;
CREATE TRIGGER IF NOT EXISTS links_visit_wines_gone AFTER DELETE ON visit_wines
BEGIN
    DELETE FROM links WHERE origin = 'record' AND rel = 'drank'
    AND from_id = (SELECT id FROM things WHERE kind = 'visit' AND row_id = CAST(OLD.visit_id AS TEXT))
    AND to_id = (SELECT id FROM things WHERE kind = 'bottle' AND row_id = CAST(OLD.bottle_id AS TEXT))
    AND NOT EXISTS (SELECT 1 FROM visit_wines x WHERE x.visit_id = OLD.visit_id AND x.bottle_id = OLD.bottle_id);
END;
CREATE TRIGGER IF NOT EXISTS links_visit_wines_moved AFTER UPDATE OF bottle_id ON visit_wines WHEN NEW.bottle_id IS NOT OLD.bottle_id
BEGIN
    DELETE FROM links WHERE origin = 'record' AND rel = 'drank'
    AND from_id = (SELECT id FROM things WHERE kind = 'visit' AND row_id = CAST(OLD.visit_id AS TEXT))
    AND to_id = (SELECT id FROM things WHERE kind = 'bottle' AND row_id = CAST(OLD.bottle_id AS TEXT))
    AND NOT EXISTS (SELECT 1 FROM visit_wines x WHERE x.visit_id = OLD.visit_id AND x.bottle_id = OLD.bottle_id);
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'visit' AND row_id = CAST(NEW.visit_id AS TEXT)), 'drank',
           (SELECT id FROM things WHERE kind = 'bottle' AND row_id = CAST(NEW.bottle_id AS TEXT)), 'confirmed', 'record'
    WHERE NEW.bottle_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;

-- People have no table of their own. They come from the names written in trips and visits, one thing for each name.
CREATE VIEW IF NOT EXISTS record_people (kind, row_id, name) AS
SELECT 'trip', r.id, trim(j.value) FROM trips r, json_each('[' || replace(json_quote(replace(replace(replace(replace(replace(replace(replace(replace(r.companions, ',', '、'), '，', '、'), ';', '、'), '；', '、'), '/', '、'), '&', '、'), '＆', '、'), char(10), '、')), '、', '","') || ']') j
    WHERE r.companions <> '' AND length(trim(j.value)) BETWEEN 1 AND 120
    UNION SELECT 'visit', r.id, trim(j.value) FROM visits r, json_each('[' || replace(json_quote(replace(replace(replace(replace(replace(replace(replace(replace(r.companions, ',', '、'), '，', '、'), ';', '、'), '；', '、'), '/', '、'), '&', '、'), '＆', '、'), char(10), '、')), '、', '","') || ']') j
    WHERE r.companions <> '' AND length(trim(j.value)) BETWEEN 1 AND 120;
CREATE TRIGGER IF NOT EXISTS links_trips_people AFTER INSERT ON things WHEN NEW.kind = 'trip'
BEGIN
    INSERT INTO things (kind, row_id, module, label)
    SELECT 'person', lower(name), 'people', name FROM record_people WHERE kind = 'trip' AND row_id = CAST(NEW.row_id AS INTEGER) ON CONFLICT (kind, row_id) DO NOTHING;
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT NEW.id, 'with', t.id, 'confirmed', 'record' FROM record_people p JOIN things t ON t.kind = 'person' AND t.row_id = lower(p.name)
    WHERE p.kind = 'trip' AND p.row_id = CAST(NEW.row_id AS INTEGER) ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;
CREATE TRIGGER IF NOT EXISTS links_trips_people_change AFTER UPDATE OF companions ON trips WHEN NEW.companions IS NOT OLD.companions
BEGIN
    INSERT INTO things (kind, row_id, module, label)
    SELECT 'person', lower(name), 'people', name FROM record_people WHERE kind = 'trip' AND row_id = NEW.id ON CONFLICT (kind, row_id) DO NOTHING;
    DELETE FROM links WHERE rel = 'with' AND origin = 'record' AND from_id = (SELECT id FROM things WHERE kind = 'trip' AND row_id = CAST(NEW.id AS TEXT))
    AND to_id NOT IN (SELECT t.id FROM record_people p JOIN things t ON t.kind = 'person' AND t.row_id = lower(p.name) WHERE p.kind = 'trip' AND p.row_id = NEW.id);
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'trip' AND row_id = CAST(NEW.id AS TEXT)), 'with', t.id, 'confirmed', 'record'
    FROM record_people p JOIN things t ON t.kind = 'person' AND t.row_id = lower(p.name)
    WHERE p.kind = 'trip' AND p.row_id = NEW.id ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;
CREATE TRIGGER IF NOT EXISTS links_visits_people AFTER INSERT ON things WHEN NEW.kind = 'visit'
BEGIN
    INSERT INTO things (kind, row_id, module, label)
    SELECT 'person', lower(name), 'people', name FROM record_people WHERE kind = 'visit' AND row_id = CAST(NEW.row_id AS INTEGER) ON CONFLICT (kind, row_id) DO NOTHING;
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT NEW.id, 'with', t.id, 'confirmed', 'record' FROM record_people p JOIN things t ON t.kind = 'person' AND t.row_id = lower(p.name)
    WHERE p.kind = 'visit' AND p.row_id = CAST(NEW.row_id AS INTEGER) ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;
CREATE TRIGGER IF NOT EXISTS links_visits_people_change AFTER UPDATE OF companions ON visits WHEN NEW.companions IS NOT OLD.companions
BEGIN
    INSERT INTO things (kind, row_id, module, label)
    SELECT 'person', lower(name), 'people', name FROM record_people WHERE kind = 'visit' AND row_id = NEW.id ON CONFLICT (kind, row_id) DO NOTHING;
    DELETE FROM links WHERE rel = 'with' AND origin = 'record' AND from_id = (SELECT id FROM things WHERE kind = 'visit' AND row_id = CAST(NEW.id AS TEXT))
    AND to_id NOT IN (SELECT t.id FROM record_people p JOIN things t ON t.kind = 'person' AND t.row_id = lower(p.name) WHERE p.kind = 'visit' AND p.row_id = NEW.id);
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'visit' AND row_id = CAST(NEW.id AS TEXT)), 'with', t.id, 'confirmed', 'record'
    FROM record_people p JOIN things t ON t.kind = 'person' AND t.row_id = lower(p.name)
    WHERE p.kind = 'visit' AND p.row_id = NEW.id ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
END;
-- A person nobody mentions any more, such as a corrected typing mistake, is gone.
CREATE TRIGGER IF NOT EXISTS links_person_empty AFTER DELETE ON links WHEN OLD.rel = 'with'
BEGIN
    DELETE FROM things WHERE id = OLD.to_id AND kind = 'person'
    AND NOT EXISTS (SELECT 1 FROM links WHERE from_id = OLD.to_id) AND NOT EXISTS (SELECT 1 FROM links WHERE to_id = OLD.to_id);
END;
