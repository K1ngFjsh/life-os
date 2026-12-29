"""知识图谱 keeps itself in step with every module. All records are fictional."""
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from app import db, places
from app.engine import sqlite3
from app.instance import APP, FORMAT, FORMAT_3_MODULES, MODULES, module_schemas, upgrade
from app.modules.dining import repo as dining
from app.modules.links import repo
from app.modules.travel import repo as travel
from app.modules.wardrobe import repo as wardrobe

RECORD_LINKS = """SELECT a.kind, a.row_id, l.rel, b.kind, b.row_id FROM links l JOIN things a ON a.id = l.from_id
                  JOIN things b ON b.id = l.to_id WHERE l.origin = 'record' ORDER BY 1, 2, 3, 4, 5"""
CORE = (APP / "core" / "schema.sql").read_text(encoding="utf-8")


def trip(title="下周去香港", **more) -> int:
    return travel.create_trip({"title": title, "start_date": "2027-01-05", "end_date": "2027-01-07", "purpose": "other", **more})


class Base(unittest.TestCase):
    modules = MODULES

    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "space.sqlite3"
        self.enterContext(db.use_space(self.path))
        db.init_db([CORE, module_schemas(self.modules)])

    def rows(self, sql, *args):
        with closing(db.get_connection()) as conn, conn:
            return [tuple(row) for row in conn.execute(sql, args)]

    def thing(self, kind, label):
        with closing(db.get_connection()) as conn:
            return conn.execute("SELECT id FROM things WHERE kind = ? AND label = ?", (kind, label)).fetchone()["id"]

    def labels(self, start, steps=1, grants=None):
        with closing(db.get_connection()) as conn:
            return {item["label"] for item in repo.related(conn, start, steps, grants)}

    def do(self, function, *args):
        with closing(db.get_connection()) as conn, conn:
            return function(conn, *args)


class LinkTests(Base):
    def test_ordinary_module_writes_keep_the_map_in_step(self):
        first = trip()
        travel.add_manual_stop(first, "Hong Kong", "HK")
        city = self.rows("SELECT id FROM cities")[0][0]
        place = dining.create_restaurant({"name": "虚构云吞面", "city_id": city})["id"]
        dining.add_visit(place, {"date": "2026-12-01", "meal": "晚餐"})
        start = self.thing("trip", "下周去香港")
        self.assertEqual(self.labels(start), {"香港"})
        self.assertEqual(self.labels(start, 2), {"香港", "虚构云吞面", "HK"})
        self.assertEqual(self.labels(start, 3), {"香港", "虚构云吞面", "HK", "2026-12-01 晚餐"})
        travel.edit_trip(first, {"title": "改名的行程"})
        self.assertEqual(self.thing("trip", "改名的行程"), start)
        travel.delete_stop(self.rows("SELECT id FROM trip_stops")[0][0])
        self.assertEqual(self.labels(start), set())
        travel.delete_trip(first)
        self.assertEqual(self.rows("SELECT count(*) FROM things WHERE kind = 'trip'"), [(0,)])
        self.assertEqual(self.rows("PRAGMA foreign_key_check"), [])

    def test_a_city_visited_twice_stays_linked_until_the_last_stop_is_gone(self):
        first = trip()
        for arrive in ("2027-01-05", "2027-01-07"):
            travel.add_manual_stop(first, "香港", "HK", arrive)
        start, stops = self.thing("trip", "下周去香港"), [row[0] for row in self.rows("SELECT id FROM trip_stops")]
        for stop, left in zip(stops, ({"香港"}, set())):
            travel.delete_stop(stop)
            self.assertEqual(self.labels(start), left)

    def test_moving_a_record_moves_its_link(self):
        first = trip()
        travel.add_manual_stop(first, "香港", "HK")
        travel.add_manual_stop(first, "上海", "CN")
        old, new = (row[0] for row in self.rows("SELECT id FROM cities ORDER BY id"))
        dining.create_restaurant({"name": "虚构云吞面", "city_id": old})
        self.rows("UPDATE restaurants SET city_id = ?", new)
        self.assertEqual(self.labels(self.thing("restaurant", "虚构云吞面")), {"上海"})
        self.rows("UPDATE restaurants SET city_id = NULL")
        self.assertEqual(self.labels(self.thing("restaurant", "虚构云吞面")), set())

    def test_health_never_gets_a_thing(self):
        self.rows("INSERT INTO training_sessions (source, exercise, day, reps, created_at) VALUES ('manual', '划船', '2026-12-01', 5, '')")
        self.assertEqual(self.rows("SELECT count(*) FROM things"), [(0,)])

    def test_a_closed_module_is_neither_shown_nor_walked_through(self):
        travel.add_manual_stop(trip(), "香港", "HK")
        dining.create_restaurant({"name": "虚构云吞面", "city_id": self.rows("SELECT id FROM cities")[0][0]})
        start = self.thing("trip", "下周去香港")
        self.assertEqual(self.labels(start, 3, {"travel", "dining"}), set())
        self.assertEqual(self.labels(start, 1, {"travel", "places"}), {"香港"})
        self.assertEqual(self.labels(start, 3, {"places"}), set())  # Not even from a start that is closed.
        with closing(db.get_connection()) as conn:
            self.assertEqual(repo.connections(conn, start, {"travel"}), [])

    def test_only_sensible_links_are_accepted(self):
        trip()
        wardrobe.create("garments", {"name": "虚构衬衫", "category": "top"})
        start, shirt = self.thing("trip", "下周去香港"), self.thing("garment", "虚构衬衫")
        for near, far, choice in ((shirt, start, "packed:to"), (start, shirt, "goes_to:to"), (start, shirt, "same_as:to"),
                                  (start, start, "related:to"), (start, 999, "related:to"), (start, shirt, "")):
            with self.subTest(choice=choice), self.assertRaises(repo.LinkError):
                self.do(repo.add, near, far, choice)
        with self.assertRaises(sqlite3.IntegrityError):  # The database refuses it too.
            self.rows("INSERT INTO links (from_id, rel, to_id, state, origin) VALUES (?, 'packed', ?, 'confirmed', 'owner')", shirt, start)
        self.do(repo.add, shirt, start, "packed:from")
        self.assertEqual(self.labels(start), {"虚构衬衫"})
        for near, far in ((start, shirt), (shirt, start)):
            self.do(repo.add, near, far, "related:to")
        self.assertEqual(self.rows("SELECT count(*) FROM links WHERE rel = 'related'"), [(1,)])

    def test_an_ai_only_suggests_and_a_no_stays_no(self):
        trip()
        self.rows("INSERT INTO remind_items (title, kind, due_date, created_at) VALUES ('确认酒店', 'once', '2027-01-02', '')")
        reminder, start = self.thing("reminder", "确认酒店"), self.thing("trip", "下周去香港")
        with self.assertRaises(sqlite3.IntegrityError):
            self.rows("INSERT INTO links (from_id, rel, to_id, state, origin, reason) VALUES (?, 'for', ?, 'confirmed', 'ai', 'x')", reminder, start)
        self.do(repo.suggest, reminder, "for", start, "标题相近")
        self.assertEqual(self.labels(start), set())
        self.rows("UPDATE links SET state = 'rejected', decided_at = 'now'")
        self.do(repo.suggest, reminder, "for", start, "再来一次")
        self.assertEqual(self.rows("SELECT state, reason FROM links"), [("rejected", "标题相近")])
        self.do(repo.add, start, reminder, "for:from")  # The owner can still decide otherwise.
        self.assertEqual(self.labels(start), {"确认酒店"})

    def test_a_record_confirms_what_an_ai_had_only_suggested(self):
        travel.add_manual_stop(trip("第一次"), "香港", "HK")
        second = trip("第二次")
        start, city = self.thing("trip", "第二次"), self.thing("city", "香港")
        self.do(repo.suggest, start, "goes_to", city, "标题相近")
        travel.add_manual_stop(second, "香港", "HK")
        self.assertEqual(self.labels(start), {"香港"})
        link = self.rows("SELECT id FROM links WHERE from_id = ?", start)[0][0]
        with self.assertRaisesRegex(repo.LinkError, "来自记录本身"):
            self.do(repo.remove, link)

    def test_people_follow_the_names_written_in_trips_and_visits(self):
        people = lambda: {row[0] for row in self.rows("SELECT label FROM things WHERE kind = 'person'")}
        one = trip("一", companions="林小舟、 周远/林小舟")
        trip("二", companions="林小舟")
        place = dining.create_restaurant({"name": "虚构云吞面"})["id"]
        visit = dining.add_visit(place, {"companions": "周远"})
        self.assertEqual(people(), {"林小舟", "周远"})
        self.assertEqual(self.labels(self.thing("person", "林小舟")) & {"一", "二"}, {"一", "二"})
        travel.edit_trip(one, {"companions": "林小州"})  # A typing mistake
        self.assertEqual(people(), {"林小舟", "周远", "林小州"})
        travel.edit_trip(one, {"companions": "林小舟"})
        self.assertEqual(people(), {"林小舟", "周远"})
        dining.edit_visit(visit, {"companions": None})
        self.assertEqual(people(), {"林小舟"})
        dining.edit_visit(visit, {"companions": "周远"})
        dining.delete_visit(visit)
        self.assertEqual(people(), {"林小舟"})
        travel.edit_trip(one, {"companions": 'a"b\\n c、\n林小舟；LIN\\'})  # Quotes and slashes are only text.
        self.assertEqual(people(), {'a"b\\n c', "林小舟", "LIN\\"})
        for number in (one, one + 1):
            travel.delete_trip(number)
        self.assertEqual(people(), set())

    def test_wardrobe_records(self):
        coat = wardrobe.create("garments", {"name": "虚构外套", "category": "outer"})
        self.assertEqual(self.rows("SELECT qty, status, for_rain FROM garments"), [(1, "ready", 0)])
        wardrobe.edit("garments", coat, {"name": "改名外套", "status": "laundry"})
        self.assertTrue(self.thing("garment", "改名外套"))
        wardrobe.delete("garments", coat)
        self.assertEqual(self.rows("SELECT count(*) FROM things"), [(0,)])


class PlaceTests(Base):
    def test_one_city_however_it_is_written(self):
        first = trip()
        for name in ("Hong Kong", "香港", "hong  kong", "HK", "ＨＫ", "HongKong"):
            travel.add_manual_stop(first, name, "HK")
        self.assertEqual(self.rows("SELECT name_zh, name_en FROM cities"), [("香港", "Hong Kong")])
        for name in ("虚构城", "虚构城 "):
            travel.add_manual_stop(first, name, "HK")
        self.assertEqual(self.rows("SELECT count(*) FROM cities"), [(2,)])

    def test_the_same_name_in_another_country_is_another_city(self):
        first = trip()
        for country in ("GB", "CA"):
            travel.add_manual_stop(first, "London", country)
        self.assertEqual(self.rows("SELECT name_zh, name_en, country_iso2 FROM cities ORDER BY id"), [("伦敦", "London", "GB"), (None, "London", "CA")])

    def test_no_spelling_is_listed_for_two_cities(self):
        for country, cities in places.CITIES.items():
            names = [name for city in cities for name in {places.plain(name) for name in city}]
            self.assertEqual(len(names), len(set(names)), country)


class UpgradeTests(Base):
    modules = FORMAT_3_MODULES

    def test_older_records_get_the_links_that_new_ones_get(self):
        self.rows("INSERT INTO countries (iso2, name_zh, name_en, continent) VALUES ('HK', 'HK', 'HK', '')")
        for name_zh, name_en in ((None, "Hong Kong"), ("香港", None), (None, "Elsewhere")):  # What older versions stored.
            self.rows("INSERT INTO cities (name_zh, name_en, country_iso2) VALUES (?, ?, 'HK')", name_zh, name_en or "")
        for title, city in (("旧行程", 1), ("另一次", 2)):
            travel.add_stop(trip(title, companions="林小舟、周远"), city)
        dining.add_visit(dining.create_restaurant({"name": "虚构云吞面", "city_id": 2})["id"], {"date": "2026-12-01"})
        with closing(db.get_connection()) as conn:
            conn.execute("PRAGMA user_version = 3")
            before = [tuple(map(tuple, conn.execute(f"SELECT * FROM {table}"))) for table in ("trips", "cities", "restaurants", "visits")]
            upgrade(conn)
            self.assertEqual(before, [tuple(map(tuple, conn.execute(f"SELECT * FROM {table}"))) for table in ("trips", "cities", "restaurants", "visits")])
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], FORMAT)
            shape = conn.execute("SELECT name, sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        upgraded = self.rows(RECORD_LINKS)
        self.assertEqual(len(upgraded), 11)  # three cities in a country, two trips with two people each, one restaurant, one visit
        # Both spellings count as one place: the trip reaches the restaurant filed under the other one.
        self.assertIn("虚构云吞面", self.labels(self.thing("trip", "旧行程"), 2))
        self.assertEqual(self.rows("SELECT count(*) FROM links WHERE rel = 'same_as'"), [(1,)])

        fresh = self.path.with_name("fresh.sqlite3")
        with db.use_space(fresh):
            db.init_db([CORE, module_schemas(MODULES)])
            with closing(db.get_connection()) as conn, conn:
                conn.execute("ATTACH ? AS old", (str(self.path),))
                for table in ("countries", "cities", "trips", "trip_stops", "restaurants", "visits"):
                    conn.execute(f"INSERT INTO {table} SELECT * FROM old.{table}")
            self.assertEqual(self.rows(RECORD_LINKS), upgraded)
            with closing(db.get_connection()) as conn:
                self.assertEqual([tuple(row) for row in conn.execute(
                    "SELECT name, sql FROM main.sqlite_schema WHERE name NOT LIKE 'sqlite_%' ORDER BY name")], [tuple(row) for row in shape])

    def test_a_failed_upgrade_leaves_the_old_database_as_it_was(self):
        with closing(db.get_connection()) as conn:
            conn.execute("PRAGMA user_version = 3")
            conn.execute("CREATE TABLE things (something_else TEXT)")
            conn.commit()
            before = conn.execute("SELECT name FROM sqlite_schema ORDER BY name").fetchall()
            with self.assertRaises(sqlite3.Error):
                upgrade(conn)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 3)
            self.assertEqual(conn.execute("SELECT name FROM sqlite_schema ORDER BY name").fetchall(), before)


if __name__ == "__main__":
    unittest.main()
