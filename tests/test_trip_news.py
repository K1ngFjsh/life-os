"""Exercise local trip writes and news reads with invented records in an isolated space."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app import db
from app.engine import sqlite3
from app.modules.news import repo as news
from app.modules.travel import repo as travel

ROOT = Path(__file__).resolve().parents[1]


class TripNewsRepoTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(db.use_space(Path(directory) / "demo.sqlite3"))
        self.db = db.get_connection()
        self.addCleanup(self.db.close)

    def load_schema(self, path):
        self.db.executescript((ROOT / path).read_text(encoding="utf-8"))

    def test_trip_stops_preserve_planned_order_and_require_an_existing_city(self):
        self.load_schema("app/core/schema.sql")
        self.load_schema("app/modules/travel/schema.sql")
        self.assertEqual(self.db.execute("SELECT count(*) FROM trips").fetchone()[0], 0)
        self.db.execute(
            "INSERT INTO countries (iso2, name_zh, name_en, continent) VALUES (?, ?, ?, ?)",
            ("XQ", "Lumenfold", "Lumenfold", "XX"),
        )
        self.db.executemany(
            "INSERT INTO cities (id, name_en, country_iso2) VALUES (?, ?, ?)",
            [(1, "Kitecup Quay", "XQ"), (2, "Lanternwick Pier", "XQ")],
        )
        self.db.commit()
        trip = travel.create_trip({
            "title": "Moonseed walk", "start_date": "2091-04-04", "end_date": "2091-04-06",
        })
        travel.add_stop(trip, 2, "2091-04-04", "2091-04-05")
        travel.add_stop(trip, 1, "2091-04-05", "2091-04-06")
        itinerary = travel.get_trip(trip)
        self.assertEqual(itinerary["title"], "Moonseed walk")
        self.assertEqual(itinerary["days"], 3)
        self.assertEqual(
            [(stop["name_en"], stop["sort"]) for stop in itinerary["stops"]],
            [("Lanternwick Pier", 1), ("Kitecup Quay", 2)],
        )
        self.assertEqual(self.db.execute("SELECT count(*) FROM visited_cities").fetchone()[0], 0)
        with self.assertRaises(sqlite3.IntegrityError):
            travel.add_stop(trip, 999)
        self.assertEqual(len(travel.stops(trip)), 2)
        past = travel.create_trip({
            "title": "Earlier moonseed walk", "start_date": "2001-04-04", "end_date": "2001-04-06",
        })
        travel.add_stop(past, 2)
        visited = self.db.execute("SELECT city_id, first_visit FROM visited_cities").fetchone()
        self.assertEqual(tuple(visited), (2, "2001-04-04"))
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_local_news_search_finds_matching_rows_and_reads_the_stored_summary(self):
        self.load_schema("app/modules/news/schema.sql")
        self.assertEqual(self.db.execute("SELECT count(*) FROM news_items").fetchone()[0], 0)
        self.db.executemany(
            "INSERT INTO news_items "
            "(id, source_id, source, title, summary, published_at, themes, first_seen_at, "
            "updated_at, analysis, securities, flags, raw_evidence) "
            "VALUES (?, ?, 'Imaginary Gazette', ?, ?, ?, ?, '2091-01-03', '2091-01-03', "
            "'', '[]', '[]', '{}')",
            [
                ("a", "demo-a", "Clockflower observatory", "A fictional event.",
                 "2091-01-01", '["gardens"]'),
                ("b", "demo-b", "Glass orchard opens", "A fictional exhibition.",
                 "2091-01-02", '["clockflower"]'),
                ("c", "demo-c", "Lantern census", "A different subject.",
                 "2091-01-03", '["lanterns"]'),
            ],
        )
        self.db.execute(
            "INSERT INTO news_translations (content_hash, original, translated, created_at) "
            "VALUES (?, ?, ?, ?)",
            ("fake-hash", "Lantern census", "Wicklight index", "2091-01-03"),
        )
        self.db.commit()
        self.assertEqual([item["id"] for item in news.list_items()], ["c", "b", "a"])
        self.assertEqual([item["id"] for item in news.list_items("clockflower")], ["b", "a"])
        self.assertEqual([item["id"] for item in news.list_items("Wicklight")], ["c"])
        self.assertEqual(news.get_item("b")["summary"], "A fictional exhibition.")
        self.assertIsNone(news.get_item("no-such-item"))
