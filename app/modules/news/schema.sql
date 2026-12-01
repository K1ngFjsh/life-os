CREATE TABLE IF NOT EXISTS news_items (
 id TEXT NOT NULL PRIMARY KEY, source_id TEXT NOT NULL, canonical_url TEXT UNIQUE,
 title TEXT NOT NULL, source TEXT NOT NULL, url TEXT, published_at TEXT,
 first_seen_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 summary TEXT NOT NULL, analysis TEXT NOT NULL, themes TEXT NOT NULL,
 securities TEXT NOT NULL, paper INTEGER NOT NULL DEFAULT 0,
 status TEXT NOT NULL DEFAULT 'active', flags TEXT NOT NULL, raw_evidence TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS news_item_keys (
 source_id TEXT NOT NULL PRIMARY KEY, item_id TEXT NOT NULL REFERENCES news_items(id)
);
CREATE INDEX IF NOT EXISTS news_published ON news_items(published_at DESC);
CREATE TABLE IF NOT EXISTS news_source_states (
 source TEXT NOT NULL PRIMARY KEY, last_attempt TEXT, last_success TEXT,
 generated_at TEXT, error TEXT, count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS news_editions (
 edition TEXT NOT NULL, day TEXT NOT NULL, captured_at TEXT NOT NULL,
 payload TEXT NOT NULL, PRIMARY KEY (edition, day)
);

CREATE TABLE IF NOT EXISTS news_reports (
 edition TEXT NOT NULL, day TEXT NOT NULL, created_at TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(edition,day)
);
CREATE TABLE IF NOT EXISTS news_report_delivery (
 edition TEXT NOT NULL, day TEXT NOT NULL, device TEXT NOT NULL, status TEXT NOT NULL,
 attempts INTEGER NOT NULL DEFAULT 0, last_attempt TEXT NOT NULL, response_code INTEGER,
 PRIMARY KEY(edition,day,device)
);

CREATE TABLE IF NOT EXISTS news_translations (
 content_hash TEXT NOT NULL PRIMARY KEY, original TEXT NOT NULL,
 translated TEXT NOT NULL, created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS news_translation_state (
 id INTEGER PRIMARY KEY CHECK(id=1), remaining INTEGER NOT NULL DEFAULT 0, error TEXT
);

CREATE TABLE IF NOT EXISTS news_earnings (id TEXT NOT NULL PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS news_earnings_state (id INTEGER PRIMARY KEY CHECK(id=1),last_attempt TEXT,last_success TEXT,generated_at TEXT,error TEXT,count INTEGER NOT NULL DEFAULT 0);
