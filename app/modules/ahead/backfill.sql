-- Runs once, when an older database is upgraded: gives existing records their shared traits. New ones get them by trigger.
INSERT INTO things (kind, row_id, module, label)
    SELECT trait, lower(value), module, value FROM record_traits WHERE true ON CONFLICT (kind, row_id) DO NOTHING;
INSERT INTO links (from_id, rel, to_id, state, origin)
    SELECT me.id, 'trait', t.id, 'confirmed', 'record' FROM record_traits r
    JOIN things me ON me.kind = r.kind AND me.row_id = CAST(r.row_id AS TEXT) JOIN things t ON t.kind = r.trait AND t.row_id = lower(r.value)
    WHERE true ON CONFLICT (from_id, rel, to_id) DO NOTHING;
