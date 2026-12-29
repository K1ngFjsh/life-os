-- L7 想在前面: what makes records inside one module meet, what was used, and the owner's answers to predictions.

INSERT OR IGNORE INTO link_types VALUES
    ('trait', 'bottle', 'wine_type', '类型是', '有酒'), ('trait', 'bottle', 'producer', '酒庄是', '有酒'),
    ('trait', 'bottle', 'region', '产区是', '有酒'), ('trait', 'bottle', 'grape', '品种是', '有酒'),
    ('trait', 'restaurant', 'cuisine', '菜系是', '有餐厅'), ('trait', 'trip', 'purpose', '目的是', '有行程'),
    ('trait', 'news', 'topic', '主题是', '有新闻'),
    ('used', 'trip', 'garment', '带了，用上了', '出门用上过'), ('used', 'trip', 'belonging', '带了，用上了', '出门用上过'),
    ('unused', 'trip', 'garment', '带了，没用上', '带过但没用上'), ('unused', 'trip', 'belonging', '带了，没用上', '带过但没用上');

-- What was worn on a day. Two garments with the same day were worn together, so no link is stored for that.
CREATE TABLE IF NOT EXISTS worn (
    day        TEXT NOT NULL,                 -- YYYY-MM-DD
    garment_id INTEGER NOT NULL REFERENCES garments(id) ON DELETE CASCADE,
    PRIMARY KEY (day, garment_id)
);
CREATE INDEX IF NOT EXISTS idx_worn_garment ON worn (garment_id);

-- Predictions are worked out each time and never stored. Only the owner's answer is.
CREATE TABLE IF NOT EXISTS ahead_answers (
    rule     TEXT NOT NULL,
    thing_id INTEGER NOT NULL REFERENCES things(id) ON DELETE CASCADE,
    answer   TEXT NOT NULL CHECK (answer IN ('useful', 'later', 'wrong')),
    title    TEXT NOT NULL,                   -- what the owner was answering
    day      TEXT NOT NULL,
    PRIMARY KEY (rule, thing_id)
);
CREATE TABLE IF NOT EXISTS ahead_off (rule TEXT PRIMARY KEY);  -- kinds of prediction the owner has turned off

-- A packing list from an AI. It changes nothing until the owner has looked at it, and goes once they decide.
CREATE TABLE IF NOT EXISTS pack_advice (
    trip_id INTEGER PRIMARY KEY REFERENCES trips(id) ON DELETE CASCADE,
    source  TEXT NOT NULL,                    -- name of the AI's key
    note    TEXT NOT NULL,
    items   TEXT NOT NULL,                    -- JSON: what to bring and why, by thing
    at      TEXT NOT NULL
);

-- The traits a record has. Each different value becomes one thing, which every record with that value links to.
CREATE VIEW IF NOT EXISTS record_traits (kind, row_id, trait, module, value) AS
SELECT 'bottle', id, 'wine_type', 'cellar', trim(type) FROM bottles WHERE trim(type) <> ''
    UNION ALL SELECT 'bottle', id, 'producer', 'cellar', trim(producer) FROM bottles WHERE trim(producer) <> ''
    UNION ALL SELECT 'bottle', id, 'region', 'cellar', trim(region) FROM bottles WHERE trim(region) <> ''
    UNION ALL SELECT 'bottle', id, 'grape', 'cellar', trim(grape) FROM bottles WHERE trim(grape) <> ''
    UNION ALL SELECT 'restaurant', id, 'cuisine', 'dining', trim(cuisine) FROM restaurants WHERE trim(cuisine) <> ''
    UNION ALL SELECT 'trip', id, 'purpose', 'travel', CASE purpose WHEN 'work' THEN '工作' WHEN 'family' THEN '家庭' ELSE '休闲' END FROM trips WHERE purpose <> 'other'
    UNION ALL SELECT 'news', n.id, 'topic', 'news', trim(j.value) FROM news_items n, json_each(CASE WHEN json_valid(n.themes) THEN n.themes ELSE '[]' END) j
              WHERE j.type = 'text' AND trim(j.value) <> '';

-- bottles
-- This waits for the thing, not for the module's row, because the thing must exist before it can be linked.
CREATE TRIGGER IF NOT EXISTS ahead_bottles_add AFTER INSERT ON things WHEN NEW.kind = 'bottle'
BEGIN
    INSERT INTO things (kind, row_id, module, label)
    SELECT trait, lower(value), module, value FROM record_traits WHERE kind = 'bottle' AND row_id = CAST(NEW.row_id AS INTEGER) ON CONFLICT (kind, row_id) DO NOTHING;
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT NEW.id, 'trait', t.id, 'confirmed', 'record' FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
    WHERE r.kind = 'bottle' AND r.row_id = CAST(NEW.row_id AS INTEGER) ON CONFLICT (from_id, rel, to_id) DO NOTHING;
END;
CREATE TRIGGER IF NOT EXISTS ahead_bottles_change AFTER UPDATE OF type, producer, region, grape ON bottles
BEGIN
    DELETE FROM links WHERE rel = 'trait' AND origin = 'record' AND from_id = (SELECT id FROM things WHERE kind = 'bottle' AND row_id = CAST(NEW.id AS TEXT))
    AND to_id NOT IN (SELECT t.id FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
                      WHERE r.kind = 'bottle' AND r.row_id = NEW.id);
    INSERT INTO things (kind, row_id, module, label)
    SELECT trait, lower(value), module, value FROM record_traits WHERE kind = 'bottle' AND row_id = NEW.id ON CONFLICT (kind, row_id) DO NOTHING;
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'bottle' AND row_id = CAST(NEW.id AS TEXT)), 'trait', t.id, 'confirmed', 'record' FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
    WHERE r.kind = 'bottle' AND r.row_id = NEW.id ON CONFLICT (from_id, rel, to_id) DO NOTHING;
END;

-- restaurants
-- This waits for the thing, not for the module's row, because the thing must exist before it can be linked.
CREATE TRIGGER IF NOT EXISTS ahead_restaurants_add AFTER INSERT ON things WHEN NEW.kind = 'restaurant'
BEGIN
    INSERT INTO things (kind, row_id, module, label)
    SELECT trait, lower(value), module, value FROM record_traits WHERE kind = 'restaurant' AND row_id = CAST(NEW.row_id AS INTEGER) ON CONFLICT (kind, row_id) DO NOTHING;
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT NEW.id, 'trait', t.id, 'confirmed', 'record' FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
    WHERE r.kind = 'restaurant' AND r.row_id = CAST(NEW.row_id AS INTEGER) ON CONFLICT (from_id, rel, to_id) DO NOTHING;
END;
CREATE TRIGGER IF NOT EXISTS ahead_restaurants_change AFTER UPDATE OF cuisine ON restaurants
BEGIN
    DELETE FROM links WHERE rel = 'trait' AND origin = 'record' AND from_id = (SELECT id FROM things WHERE kind = 'restaurant' AND row_id = CAST(NEW.id AS TEXT))
    AND to_id NOT IN (SELECT t.id FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
                      WHERE r.kind = 'restaurant' AND r.row_id = NEW.id);
    INSERT INTO things (kind, row_id, module, label)
    SELECT trait, lower(value), module, value FROM record_traits WHERE kind = 'restaurant' AND row_id = NEW.id ON CONFLICT (kind, row_id) DO NOTHING;
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'restaurant' AND row_id = CAST(NEW.id AS TEXT)), 'trait', t.id, 'confirmed', 'record' FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
    WHERE r.kind = 'restaurant' AND r.row_id = NEW.id ON CONFLICT (from_id, rel, to_id) DO NOTHING;
END;

-- trips
-- This waits for the thing, not for the module's row, because the thing must exist before it can be linked.
CREATE TRIGGER IF NOT EXISTS ahead_trips_add AFTER INSERT ON things WHEN NEW.kind = 'trip'
BEGIN
    INSERT INTO things (kind, row_id, module, label)
    SELECT trait, lower(value), module, value FROM record_traits WHERE kind = 'trip' AND row_id = CAST(NEW.row_id AS INTEGER) ON CONFLICT (kind, row_id) DO NOTHING;
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT NEW.id, 'trait', t.id, 'confirmed', 'record' FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
    WHERE r.kind = 'trip' AND r.row_id = CAST(NEW.row_id AS INTEGER) ON CONFLICT (from_id, rel, to_id) DO NOTHING;
END;
CREATE TRIGGER IF NOT EXISTS ahead_trips_change AFTER UPDATE OF purpose ON trips
BEGIN
    DELETE FROM links WHERE rel = 'trait' AND origin = 'record' AND from_id = (SELECT id FROM things WHERE kind = 'trip' AND row_id = CAST(NEW.id AS TEXT))
    AND to_id NOT IN (SELECT t.id FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
                      WHERE r.kind = 'trip' AND r.row_id = NEW.id);
    INSERT INTO things (kind, row_id, module, label)
    SELECT trait, lower(value), module, value FROM record_traits WHERE kind = 'trip' AND row_id = NEW.id ON CONFLICT (kind, row_id) DO NOTHING;
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'trip' AND row_id = CAST(NEW.id AS TEXT)), 'trait', t.id, 'confirmed', 'record' FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
    WHERE r.kind = 'trip' AND r.row_id = NEW.id ON CONFLICT (from_id, rel, to_id) DO NOTHING;
END;

-- news_items
-- This waits for the thing, not for the module's row, because the thing must exist before it can be linked.
CREATE TRIGGER IF NOT EXISTS ahead_news_items_add AFTER INSERT ON things WHEN NEW.kind = 'news'
BEGIN
    INSERT INTO things (kind, row_id, module, label)
    SELECT trait, lower(value), module, value FROM record_traits WHERE kind = 'news' AND row_id = NEW.row_id ON CONFLICT (kind, row_id) DO NOTHING;
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT NEW.id, 'trait', t.id, 'confirmed', 'record' FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
    WHERE r.kind = 'news' AND r.row_id = NEW.row_id ON CONFLICT (from_id, rel, to_id) DO NOTHING;
END;
CREATE TRIGGER IF NOT EXISTS ahead_news_items_change AFTER UPDATE OF themes ON news_items
BEGIN
    DELETE FROM links WHERE rel = 'trait' AND origin = 'record' AND from_id = (SELECT id FROM things WHERE kind = 'news' AND row_id = CAST(NEW.id AS TEXT))
    AND to_id NOT IN (SELECT t.id FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
                      WHERE r.kind = 'news' AND r.row_id = NEW.id);
    INSERT INTO things (kind, row_id, module, label)
    SELECT trait, lower(value), module, value FROM record_traits WHERE kind = 'news' AND row_id = NEW.id ON CONFLICT (kind, row_id) DO NOTHING;
    INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'news' AND row_id = CAST(NEW.id AS TEXT)), 'trait', t.id, 'confirmed', 'record' FROM record_traits r JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
    WHERE r.kind = 'news' AND r.row_id = NEW.id ON CONFLICT (from_id, rel, to_id) DO NOTHING;
END;

-- A trait that nothing has any more is gone.
CREATE TRIGGER IF NOT EXISTS ahead_trait_empty AFTER DELETE ON links
BEGIN
    DELETE FROM things WHERE id IN (OLD.from_id, OLD.to_id)
    AND kind IN ('wine_type', 'producer', 'region', 'grape', 'cuisine', 'purpose', 'topic')
    AND NOT EXISTS (SELECT 1 FROM links WHERE from_id = things.id) AND NOT EXISTS (SELECT 1 FROM links WHERE to_id = things.id);
END;
