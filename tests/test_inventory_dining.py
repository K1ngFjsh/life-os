"""Exercise inventory and dining with newly created, isolated SQLite spaces."""

import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app import db
from app.engine import sqlite3
from app.modules.cellar import repo as cellar
from app.modules.dining import repo as dining


APP = Path(__file__).resolve().parents[1] / "app"
SCHEMAS = [
    (APP / location / "schema.sql").read_text(encoding="utf-8")
    for location in ("core", "modules/cellar", "modules/dining")
]


class InventoryDiningTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.first = Path(directory.name) / "first.sqlite"
        self.second = Path(directory.name) / "second.sqlite"
        for path in (self.first, self.second):
            with db.use_space(path):
                db.init_db(SCHEMAS)
        self.enterContext(db.use_space(self.first))

    def test_inventory_merges_within_each_location_and_logs_actual_changes(self):
        shelf = cellar.create_location("Silver Lantern Shelf")
        spare = cellar.create_location("Glass Meadow Shelf")
        item = {"name": "Mistberry Flask", "producer": "Cloud Reed", "qty": 2, "location_id": shelf}

        bottle, merged = cellar.add_or_merge(item)
        self.assertFalse(merged)
        restocked, merged = cellar.add_or_merge({**item, "name": "MISTBERRY FLASK", "qty": 1})
        self.assertTrue(merged)
        self.assertEqual(restocked["id"], bottle["id"])
        self.assertEqual(restocked["qty"], 3)
        elsewhere, merged = cellar.add_or_merge({**item, "location_id": spare})
        self.assertFalse(merged)
        self.assertNotEqual(elsewhere["id"], bottle["id"])

        self.assertEqual(cellar.change_qty(bottle["id"], -8, "consume"), 0)
        self.assertEqual(cellar.change_qty(bottle["id"], -1, "consume"), 0)
        self.assertEqual(cellar.get_bottle(elsewhere["id"])["qty"], 2)
        with closing(db.get_connection()) as connection:
            log = connection.execute(
                "SELECT delta FROM stock_log WHERE bottle_id = ? ORDER BY id", (bottle["id"],)
            ).fetchall()
        self.assertEqual([row[0] for row in log], [2, 1, -3])

    def test_restaurant_moves_from_wishlist_to_visited_only_after_a_valid_visit(self):
        restaurant = dining.create_restaurant({"name": "Lantern Thimble Kitchen"})
        rid = restaurant["id"]
        self.assertEqual((restaurant["status"], restaurant["visit_count"]), ("wish", 0))
        with self.assertRaises(sqlite3.IntegrityError):
            dining.add_visit(rid, {"date": "2044-04-06", "rating": 8})
        self.assertEqual(dining.get_restaurant(rid)["status"], "wish")

        dining.add_visit(rid, {"date": "2044-04-06", "meal": "dinner", "rating": 4.5})
        updated = dining.get_restaurant(rid)
        self.assertEqual((updated["status"], updated["visit_count"]), ("visited", 1))
        self.assertEqual((updated["last_visit"], updated["last_rating"]), ("2044-04-06", 4.5))

    def test_empty_spaces_and_foreign_keys(self):
        shelf = cellar.create_location("Tin Petal Shelf")
        bottle, _ = cellar.add_or_merge({"name": "Winter Tile", "location_id": shelf, "qty": 1})
        restaurant = dining.create_restaurant({"name": "Winter Tile Table"})

        with db.use_space(self.second):
            self.assertIsNone(cellar.get_bottle(bottle["id"]))
            self.assertIsNone(dining.get_restaurant(restaurant["id"]))
            with self.assertRaises(sqlite3.IntegrityError):
                cellar.add_or_merge({"name": "Winter Tile", "location_id": shelf, "qty": 1})
            with self.assertRaises(sqlite3.IntegrityError):
                dining.add_visit(restaurant["id"], {"date": "2044-09-02"})
            with closing(db.get_connection()) as connection:
                for table in ("bottles", "stock_log", "restaurants", "visits", "cellar_locations"):
                    self.assertEqual(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)

        self.assertEqual(cellar.get_bottle(bottle["id"])["qty"], 1)
        self.assertEqual(dining.get_restaurant(restaurant["id"])["visit_count"], 0)
