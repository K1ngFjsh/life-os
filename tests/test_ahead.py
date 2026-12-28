"""Links inside each module, and predictions that must prove themselves on past records. All records are fictional."""
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta

from app import db
from app.instance import APP, FORMAT, FORMAT_4_MODULES, MODULES, module_schemas, upgrade
from app.modules.ahead import logic, repo
from app.modules.cellar import repo as cellar
from app.modules.dining import repo as dining
from app.modules.links import repo as links
from app.modules.travel import repo as travel
from app.modules.wardrobe import repo as wardrobe
from tests.test_links import Base as LinkBase

TODAY = date(2027, 1, 20)
CORE = (APP / "core" / "schema.sql").read_text(encoding="utf-8")


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


def noon(days: int) -> str:
    return datetime.combine(TODAY - timedelta(days=days), datetime.min.time().replace(hour=12)).astimezone().isoformat()


class LogicTests(unittest.TestCase):
    def opened(self, *days):
        return {TODAY - timedelta(days=day): 1 for day in days}

    def test_a_steady_pace_gives_a_date(self):
        pace = logic.pace(self.opened(29, 22, 15, 8, 1), 2, TODAY)
        self.assertEqual((pace.gap, pace.out, pace.check.right, pace.check.total), (7, TODAY + timedelta(days=13), 2, 2))

    def test_wine_stays_quiet_without_a_reliable_pace(self):
        for name, days, left in (("too few", (15, 8, 1), 2), ("irregular", (90, 88, 40, 38, 1), 2), ("stopped", (99, 92, 85, 78, 71), 2),
                                 ("plenty left", (29, 22, 15, 8, 1), 40), ("none left", (29, 22, 15, 8, 1), 0), ("no history", (), 2)):
            with self.subTest(name):
                self.assertIsNone(logic.pace(self.opened(*days), left, TODAY))

    def test_a_pattern_that_loses_to_the_simple_guess_is_dropped(self):
        self.assertTrue(logic.Check(2, 3, 2).holds)
        self.assertFalse(logic.Check(2, 3, 3).holds)
        self.assertFalse(logic.Check(1, 1, 0).holds)

    def test_chores(self):
        self.assertEqual((logic.late([2, 3, 2, 2]).days, logic.late([2, 3, 2, 2]).times), (2, 4))
        for delays in ([0, 0, 0, 0], [1, 1, 1, 1], [2, 2, 2], [0, 6, 0, 6, 0], []):
            with self.subTest(delays):
                self.assertIsNone(logic.late(delays))

    def test_habits(self):
        self.assertEqual(logic.habit([True, True, True, True])[:2], (4, 4))
        for cases in ([True] * 3, [False] * 6, [True, False, True, False], []):
            with self.subTest(cases):
                self.assertIsNone(logic.habit(cases))


class ActivityTests(unittest.TestCase):
    def test_words_in_a_trip(self):
        for text, name in (("日本滑雪", "滑雪"), ("Japan ski", "滑雪"), ("Skiing in Niseko", "滑雪"), ("三亚海边", "下水"), ("Beach week", "下水"), ("Hiking 周末", "徒步"),
                           ("Whisky tasting", None), ("skincare 展会", None), ("上海出差", None)):
            with self.subTest(text):
                found = logic.activity(text)
                self.assertEqual(found and found.name, name)


class Base(LinkBase):
    def bottle(self, name, qty=3, **more):
        if not self.rows("SELECT 1 FROM cellar_locations"):
            cellar.create_location("虚构酒架")
        return cellar.add_or_merge({"name": name, "qty": qty, "location_id": 1, **more})[0]["id"]

    def drink(self, bottle, *days):
        for day in days:
            self.rows("INSERT INTO stock_log (bottle_id, delta, reason, at) VALUES (?, -1, 'consume', ?)", bottle, noon(day))

    def trip(self, days_ago, city="香港", country="HK", purpose="work", length=2, title=None):
        start = TODAY - timedelta(days=days_ago)
        number = travel.create_trip({"title": title or f"行程 {days_ago}", "start_date": start.isoformat(),
                                     "end_date": (start + timedelta(days=length - 1)).isoformat(), "purpose": purpose})
        travel.add_manual_stop(number, city, country)
        return number

    def predict(self, today=TODAY):
        return self.do(repo.predictions, today)

    def linked(self, label):
        return {item["label"] for item in self.do(links.related, self.rows("SELECT id FROM things WHERE label = ?", label)[0][0], 2)}


class TraitTests(Base):
    def test_records_of_one_module_meet_at_what_they_share(self):
        for name, grape in (("甲", "Pinot Noir"), ("乙", " pinot noir "), ("丙", "Merlot"), ("丁", None)):
            self.bottle(name, grape=grape)
        self.assertIn("乙", self.linked("甲"))
        self.assertNotIn("丙", self.linked("甲"))
        self.assertEqual(self.rows("SELECT count(*) FROM things WHERE kind = 'grape'"), [(2,)])
        for name in ("一", "二"):
            dining.create_restaurant({"name": name, "cuisine": "意大利菜"})
        self.assertIn("二", self.linked("一"))
        self.trip(90)
        self.trip(60, "上海", "CN")
        self.trip(30, "东京", "JP", "leisure")
        self.assertIn("行程 60", self.linked("行程 90"))
        self.assertNotIn("行程 30", self.linked("行程 90"))

    def test_changing_a_record_moves_it_and_an_unused_trait_disappears(self):
        first = self.bottle("甲", grape="虚构品种")
        cellar.edit_bottle(first, {"grape": "另一种"})
        self.assertEqual(self.rows("SELECT label FROM things WHERE kind = 'grape'"), [("另一种",)])
        self.bottle("乙", grape="另一种")
        cellar.edit_bottle(first, {"grape": None})
        self.assertEqual(self.linked("甲"), set())
        self.rows("DELETE FROM bottles")
        self.assertEqual(self.rows("SELECT count(*) FROM things"), [(0,)])
        self.assertEqual(self.rows("PRAGMA foreign_key_check"), [])

    def test_a_trait_cannot_be_mistaken_for_a_record_by_an_ai(self):
        self.bottle("甲", grape="1")
        self.assertEqual(self.do(links.by_record, "cellar", "1")["kind"], "bottle")
        with self.assertRaises(links.LinkError):
            self.do(links.add, self.thing("bottle", "甲"), self.thing("grape", "1"), "trait:to")

    def test_news_with_broken_topics_is_still_stored(self):
        for number, themes in enumerate(('["港口", "天气"]', "[]", "not json", '["港口", 3, ""]')):
            self.rows("INSERT INTO news_items (id, source_id, title, source, first_seen_at, updated_at, summary, analysis, themes, securities, "
                      "flags, raw_evidence) VALUES (?, ?, ?, '', '', '', '', '', ?, '[]', '[]', '{}')", f"n{number}", str(number), f"新闻{number}", themes)
        self.assertEqual(self.linked("新闻0"), {"港口", "天气", "新闻3"})


class PredictionTests(Base):
    def test_two_wines_together_show_a_pace_that_neither_has_alone(self):
        one, two = self.bottle("甲", 2, region="虚构产区"), self.bottle("乙", 1, region="虚构产区")
        self.bottle("丙", 2, region="别处")
        self.drink(one, 29, 15, 1)
        self.drink(two, 22, 8)
        found = self.predict()
        self.assertEqual([item["thing_id"] for item in found], [self.thing("region", "虚构产区")])
        self.assertIn("还剩 3 瓶", found[0]["why"])
        self.assertEqual(len(found[0]["records"]), 5)

    def test_one_wine_is_not_repeated_by_its_groups(self):
        self.drink(self.bottle("甲", 2, region="虚构产区", grape="虚构品种"), 29, 22, 15, 8, 1)
        self.bottle("乙", 1, region="虚构产区", grape="虚构品种")
        self.assertEqual([item["thing_id"] for item in self.predict()], [self.thing("bottle", "甲")])

    def test_only_drinking_counts_as_drinking(self):
        bottle = self.bottle("甲", 2)
        for reason in ("correct", "delete", "add"):
            for day in (29, 22, 15, 8, 1):
                self.rows("INSERT INTO stock_log (bottle_id, delta, reason, at) VALUES (?, -1, ?, ?)", bottle, reason, noon(day))
        self.assertEqual(self.predict(), [])

    def chore(self, *delays, **more):
        start = TODAY - timedelta(days=7 * len(delays) + 3)
        values = {"title": "虚构家务", "kind": "repeat", "weekdays": str(start.weekday()), "start_date": start.isoformat(), "created_at": "", **more}
        self.rows(f"INSERT INTO remind_items ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", *values.values())
        number = self.rows("SELECT max(id) FROM remind_items")[0][0]
        for week, delay in enumerate(delays):
            planned = start + timedelta(days=7 * week)
            self.rows("INSERT INTO remind_events (item_id, occ_date, status, done_on, at) VALUES (?, ?, 'done', ?, ?)",
                      number, planned.isoformat(), planned.isoformat(), noon((TODAY - planned).days - delay))

    def test_a_chore_done_late_again_and_again(self):
        self.chore(2, 2, 3, 2)
        self.assertIn("通常晚 2 天", self.predict()[0]["title"])

    def test_chores_that_say_nothing(self):
        self.chore(0, 0, 0, 0)
        self.chore(2, 2, 2, 2, weekdays=None, every_days=1)
        self.chore(2, 2, 2, 2, archived=1)
        self.chore(2, 2, 2, 2, end_date=ago(1))
        self.chore(9, 9, 9, 9)  # Ticked off a week later: catching up on the records.
        self.assertEqual(self.predict(), [])


class TripTests(Base):
    def setUp(self):
        super().setUp()
        for name, category, more in (("衬衫", "top", {"qty": 2, "formality": "smart", "warmth": 2}), ("毛衣", "top", {"warmth": 4, "formality": "smart"}),
                                     ("长裤", "bottom", {"formality": "smart"}), ("牛仔裤", "bottom", {"formality": "casual"}),
                                     ("薄外套", "outer", {"warmth": 3}), ("皮鞋", "shoes", {"formality": "formal"}), ("雨伞", "accessory", {"for_rain": 1})):
            wardrobe.create("garments", {"name": name, "category": category, **more})
        for name, more in (("转换插头", {}), ("充电器", {"every_trip": 1}), ("护照", {"every_trip": 1, "expires_on": (TODAY + timedelta(days=6)).isoformat()}), ("泳镜", {})):
            wardrobe.create("belongings", {"name": name, "kind": "other", **more})

    def said(self, trip, **words):
        self.do(repo.set_outcomes, trip, {self.rows("SELECT id FROM things WHERE label = ?", name)[0][0]: word for name, word in words.items()})

    def plan(self, trip, *weather):
        plan = self.do(repo.trip_list, trip, TODAY, *weather)
        return {item["name"]: item for item in plan["items"]}, plan

    def test_days_purpose_and_weather_choose_the_clothes(self):
        trip = self.trip(-5, length=3)
        items, plan = self.plan(trip, 13, True)
        self.assertEqual({name: item["take"] for name, item in items.items()},
                         {"衬衫": 2, "长裤": 1, "薄外套": 1, "皮鞋": 1, "雨伞": 1, "充电器": 1, "护照": 1})
        self.assertTrue(any("还差 1 件" in line for line in plan["missing"]))
        self.assertTrue(any("护照" in line and "到期" in line for line in plan["missing"]))
        self.assertIn("毛衣", self.plan(trip, 5, False)[0])
        self.assertNotIn("薄外套", self.plan(trip)[0])  # Without a temperature no coat is guessed.

    def test_an_activity_brings_its_own_things_and_says_what_is_missing(self):
        for name, category, more in (("雪服", "outer", {"warmth": 5}), ("旧雪裤", "bottom", {"status": "lent"}), ("羊毛袜", "underwear", {})):
            wardrobe.create("garments", {"name": name, "category": category, **more})
        items, plan = self.plan(self.trip(-5, title="日本滑雪", purpose="leisure"))
        self.assertEqual(plan["activity"], "滑雪")
        self.assertIn("滑雪常用：滑雪外套", items["雪服"]["why"])
        self.assertIn("羊毛袜", items)
        self.assertNotIn("薄外套", items)  # The ski jacket is the coat.
        self.assertIn("滑雪要用的「旧雪裤」在洗或借出", plan["missing"])
        self.assertTrue(any("没找到：保暖内层、滑雪手套、雪镜、头盔。" in line for line in plan["missing"]))

    def test_what_was_forgotten_once_is_remembered_as_a_fact(self):
        self.said(self.trip(100), 转换插头="forgot")
        item = self.plan(self.trip(-5))[0]["转换插头"]
        self.assertIsNone(item["learned"])
        self.assertIn("「行程 100」那次忘了带", item["why"])

    def test_the_list_learns_from_trips_like_this_one(self):
        for days in (400, 300, 200, 100):
            self.said(self.trip(days), 转换插头="used", 雨伞="unused", 泳镜="")
        self.said(self.trip(50, "三亚", "CN", "leisure"), 泳镜="used")
        items, plan = self.plan(self.trip(-5), 13, True)
        self.assertEqual((items["转换插头"]["learned"]["times"], items["转换插头"]["learned"]["of"], items["转换插头"]["learned"]["words"]), (4, 4, "去同一个地方"))
        self.assertNotIn("泳镜", items)
        self.assertIn("雨伞", items)  # It is going to rain this time.
        items, plan = self.plan(self.trip(-6), 13)
        self.assertNotIn("雨伞", items)
        self.assertEqual(plan["left_out"], ["雨伞"])

    def test_the_same_purpose_is_used_when_the_place_is_new(self):
        for days, city in ((400, "上海"), (300, "北京"), (200, "深圳"), (100, "成都")):
            self.said(self.trip(days, city, "CN"), 转换插头="used")
        self.assertEqual(self.plan(self.trip(-5))[0]["转换插头"]["learned"]["words"], "同样目的的行程")

    def test_packed_without_a_word_on_use_teaches_nothing(self):
        for days in (400, 300, 200, 100):
            self.said(self.trip(days), 转换插头="packed", 充电器="used")
        items = self.plan(self.trip(-5))[0]
        self.assertNotIn("转换插头", items)
        self.assertTrue(items["充电器"]["learned"])

    def test_one_answer_replaces_the_last_and_bad_ones_change_nothing(self):
        trip = self.trip(100)
        self.said(trip, 转换插头="packed")
        self.said(trip, 转换插头="used")
        self.assertEqual(self.rows("SELECT rel FROM links WHERE rel IN ('packed', 'used')"), [("used",)])
        for number, said in ((trip, {999: "used"}), (trip, {self.thing("belonging", "充电器"): "lost"}), (999, {}), (2**63, {})):
            with self.subTest(said), self.assertRaises(repo.AheadError):
                self.do(repo.set_outcomes, number, said)

    def test_clothes_worn_together_are_packed_together(self):
        wardrobe.create("garments", {"name": "新长裤", "category": "bottom", "formality": "smart"})
        ids = dict(self.rows("SELECT name, id FROM garments"))
        for day in (3, 2):
            self.do(repo.set_worn, TODAY - timedelta(days=day), [ids["衬衫"], ids["新长裤"]], TODAY)
        self.do(repo.set_worn, TODAY - timedelta(days=1), [ids["长裤"]], TODAY)
        items = self.plan(self.trip(-5))[0]
        self.assertIn("新长裤", items)
        self.assertNotIn("长裤", items)
        shirt = self.do(links.get, self.thing("garment", "衬衫"))
        self.assertEqual([(row["label"], row["times"]) for row in self.do(repo.together, shirt)], [("新长裤", 2)])
        self.do(repo.set_worn, TODAY - timedelta(days=2), [], TODAY)
        self.assertEqual(self.do(repo.together, shirt), [])
        for day, numbers in ((TODAY + timedelta(days=1), []), (TODAY, [999])):
            with self.assertRaises(repo.AheadError):
                self.do(repo.set_worn, day, numbers, TODAY)

    def test_cards_and_reminders_inside_the_trip(self):
        trip = self.trip(-10, length=5)
        for name, day in (("内", 31), ("外", 5)):
            self.rows("INSERT INTO cards (name, due_day, created_at, updated_at) VALUES (?, ?, '', '')", name, day)
        for title, days in (("途中", -11), ("回来后", -20), ("出发前", -2)):
            self.rows("INSERT INTO remind_items (title, kind, due_date, created_at) VALUES (?, 'once', ?, '')", title, ago(days))
        self.do(links.add, self.thing("reminder", "出发前"), self.thing("trip", "行程 -10"), "for:to")
        plan = self.plan(trip)[1]
        self.assertEqual([card["name"] for card in plan["cards"]], ["内"])
        self.assertEqual([(item["title"], item["linked"]) for item in plan["todo"]], [("出发前", 1), ("途中", 0)])


class AnswerTests(Base):
    def setUp(self):
        super().setUp()
        self.drink(self.bottle("甲", 2), 29, 22, 15, 8, 1)
        self.item = self.predict()[0]

    def answer(self, given):
        self.do(repo.answer, self.item["rule"], self.item["thing_id"], given, TODAY)

    def test_answers(self):
        self.answer("useful")
        self.assertTrue(self.predict()[0]["useful"])
        self.answer("later")
        self.assertEqual(self.predict(), [])
        self.assertEqual(len(self.predict(TODAY + timedelta(days=7))), 1)
        with self.assertRaises(repo.AheadError):  # It is not on the page any more.
            self.answer("useful")
        self.do(repo.undo, "runout", self.item["thing_id"])
        self.answer("wrong")
        self.assertEqual(self.predict(TODAY + timedelta(days=7)), [])
        self.assertEqual([item["title"] for item in self.do(repo.answered)], [self.item["title"]])
        self.do(repo.undo, "runout", self.item["thing_id"])
        self.assertEqual(len(self.predict()), 1)

    def test_a_kind_can_be_turned_off(self):
        self.do(repo.switch, "runout", False)
        self.do(repo.switch, "runout", False)
        self.assertEqual(self.predict(), [])
        self.do(repo.switch, "runout", True)
        self.assertEqual(len(self.predict()), 1)
        with self.assertRaises(repo.AheadError):
            self.do(repo.switch, "secret", False)


class UpgradeTests(Base):
    modules = FORMAT_4_MODULES

    def test_format_4_gets_the_same_links_as_new_records(self):
        self.bottle("甲", grape="虚构品种", region="虚构产区")
        self.bottle("乙", grape="虚构品种")
        self.trip(30)
        with closing(db.get_connection()) as conn:
            conn.execute("PRAGMA user_version = 4")
            upgrade(conn)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], FORMAT)
        self.assertIn("乙", self.linked("甲"))
        query = ("SELECT a.label, b.kind, b.label FROM links l JOIN things a ON a.id = l.from_id JOIN things b ON b.id = l.to_id WHERE l.rel = 'trait' ORDER BY 1, 2, 3")
        upgraded, shape = self.rows(query), self.rows("SELECT name, sql FROM sqlite_schema ORDER BY name")
        self.assertEqual(len(upgraded), 4)
        with db.use_space(self.path.with_name("fresh.sqlite3")):
            db.init_db([CORE, module_schemas(MODULES)])
            self.bottle("甲", grape="虚构品种", region="虚构产区")
            self.bottle("乙", grape="虚构品种")
            self.trip(30)
            self.assertEqual(self.rows(query), upgraded)
            self.assertEqual(self.rows("SELECT name, sql FROM sqlite_schema ORDER BY name"), shape)


del LinkBase

if __name__ == "__main__":
    unittest.main()
