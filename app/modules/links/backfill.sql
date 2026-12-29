-- Runs once, when an older database is upgraded: gives every existing record its thing and its links.
INSERT INTO things (kind, row_id, module, label) SELECT 'trip', id, 'travel', trips.title FROM trips;
INSERT INTO things (kind, row_id, module, label) SELECT 'city', id, 'places', coalesce(cities.name_zh, cities.name_en) FROM cities;
INSERT INTO things (kind, row_id, module, label) SELECT 'country', iso2, 'places', countries.name_zh FROM countries;
INSERT INTO things (kind, row_id, module, label) SELECT 'restaurant', id, 'dining', restaurants.name FROM restaurants;
INSERT INTO things (kind, row_id, module, label) SELECT 'visit', id, 'dining', visits.date || ' ' || coalesce(visits.meal, '到访') FROM visits;
INSERT INTO things (kind, row_id, module, label) SELECT 'bottle', id, 'cellar', bottles.name FROM bottles;
INSERT INTO things (kind, row_id, module, label) SELECT 'reminder', id, 'remind', remind_items.title FROM remind_items WHERE archived = 0;
INSERT INTO things (kind, row_id, module, label) SELECT 'card', id, 'cards', cards.name FROM cards;
INSERT INTO things (kind, row_id, module, label) SELECT 'garment', id, 'wardrobe', garments.name FROM garments;
INSERT INTO things (kind, row_id, module, label) SELECT 'belonging', id, 'wardrobe', belongings.name FROM belongings;
INSERT INTO things (kind, row_id, module, label) SELECT 'news', id, 'news', news_items.title FROM news_items;

INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(cities.id AS TEXT)), 'located_in',
           (SELECT id FROM things WHERE kind = 'country' AND row_id = CAST(cities.country_iso2 AS TEXT)), 'confirmed', 'record'
    FROM cities WHERE cities.country_iso2 IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'restaurant' AND row_id = CAST(restaurants.id AS TEXT)), 'located_in',
           (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(restaurants.city_id AS TEXT)), 'confirmed', 'record'
    FROM restaurants WHERE restaurants.city_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'visit' AND row_id = CAST(visits.id AS TEXT)), 'visit_of',
           (SELECT id FROM things WHERE kind = 'restaurant' AND row_id = CAST(visits.restaurant_id AS TEXT)), 'confirmed', 'record'
    FROM visits WHERE visits.restaurant_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'trip' AND row_id = CAST(trip_stops.trip_id AS TEXT)), 'goes_to',
           (SELECT id FROM things WHERE kind = 'city' AND row_id = CAST(trip_stops.city_id AS TEXT)), 'confirmed', 'record'
    FROM trip_stops WHERE trip_stops.city_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT (SELECT id FROM things WHERE kind = 'visit' AND row_id = CAST(visit_wines.visit_id AS TEXT)), 'drank',
           (SELECT id FROM things WHERE kind = 'bottle' AND row_id = CAST(visit_wines.bottle_id AS TEXT)), 'confirmed', 'record'
    FROM visit_wines WHERE visit_wines.bottle_id IS NOT NULL
    ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;

INSERT INTO things (kind, row_id, module, label)
    SELECT 'person', lower(name), 'people', name FROM record_people WHERE true ON CONFLICT (kind, row_id) DO NOTHING;
INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT me.id, 'with', t.id, 'confirmed', 'record' FROM record_people p JOIN things me ON me.kind = p.kind AND me.row_id = CAST(p.row_id AS TEXT)
    JOIN things t ON t.kind = 'person' AND t.row_id = lower(p.name)
    WHERE true ON CONFLICT (from_id, rel, to_id) DO UPDATE SET state = 'confirmed', origin = 'record', reason = NULL;
