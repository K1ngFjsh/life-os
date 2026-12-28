"""Advice and the closet of a trip (L7, L14) on the web, on the fictional demo and temporary instances only."""
from __future__ import annotations

import re
import sqlite3
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.instance import open_instance
from app.main import create_app


class AheadTests(unittest.TestCase):
    def setUp(self):
        self.instance = open_instance(Path(self.enterContext(TemporaryDirectory())) / "demo", "demo")
        self.web = self.enterContext(TestClient(create_app(self.instance), base_url=self.instance.url))

    def sql(self, query, *args):
        with closing(sqlite3.connect(self.instance.database)) as conn, conn:
            return conn.execute(query, args).fetchall()

    def post(self, endpoint, page="/wardrobe", **fields):
        token = re.search(r'name="csrf" value="([^"]+)"', self.web.get(page).text).group(1)
        return self.web.post(endpoint, data={"csrf": token, **fields}, follow_redirects=False)

    def trip(self, title):
        return self.sql("SELECT id FROM trips WHERE title = ?", title)[0][0]

    def thing(self, label):
        return self.sql("SELECT id FROM things WHERE label = ?", label)[0][0]

    def test_advice_appears_in_the_module_it_is_about_and_has_no_page(self):
        for page, words in (("/wardrobe", "「折云港周末散步」4 天后出发，先整理衣柜？"), ("/cellar", "「芦湾的酒」按你的节奏"), ("/remind", "「给窗台的薄荷换水」通常晚 2 天")):
            self.assertIn(words, self.web.get(page).text)
        self.assertIn("用以前的记录试过", self.web.get("/cellar").text)
        self.assertEqual(self.web.get("/ahead").status_code, 404)
        home = self.web.get("/").text
        self.assertNotIn("想在前面", home)
        self.assertIn(f'href="/wardrobe/trip/{self.trip("折云港周末散步")}">整理衣柜', home)

    def closet(self, **names):
        for name, category in names.items():
            self.assertEqual(self.post("/wardrobe/garment", name=name, category=category, qty="1", status="ready").status_code, 303)

    def test_adding_a_ski_trip_asks_about_the_closet(self):
        self.closet(深蓝滑雪外套="outer", 防水手套="accessory")
        start = date.today() + timedelta(days=60)
        added = self.post("/travel/trips", "/travel", title="Japan ski", start_date=start.isoformat(), end_date=(start + timedelta(days=4)).isoformat(), purpose="leisure")
        trip = self.trip("Japan ski")
        self.assertEqual(added.headers["location"], f"/travel?planned={trip}")
        page = self.web.get(added.headers["location"]).text
        self.assertIn("要为「Japan ski」整理衣柜吗？", page)
        self.assertIn("5 天，滑雪", page)
        self.assertNotIn("整理衣柜吗", self.web.get("/travel").text)
        for bad in ("999", "x", "9" * 40):
            self.assertNotIn("整理衣柜吗", self.web.get(f"/travel?planned={bad}").text)
        self.assertIn("「Japan ski」60 天后出发，先整理衣柜？", self.web.get("/wardrobe").text)
        page = self.web.get(f"/wardrobe/trip/{trip}").text
        for words in ("深蓝滑雪外套", "滑雪常用：滑雪手套", "衣柜里没找到：滑雪裤、保暖内层、雪镜、头盔、厚袜"):
            self.assertIn(words, page)
        self.assertEqual(self.post(f"/wardrobe/trip/{trip}/packed", thing=[self.thing("深蓝滑雪外套")]).status_code, 303)
        self.assertNotIn("「Japan ski」60 天后出发", self.web.get("/wardrobe").text)

    def test_reading_stores_nothing(self):
        def dump():
            with closing(sqlite3.connect(self.instance.database)) as conn:
                return list(conn.iterdump())
        before = dump()
        for path in ("/", "/cellar", "/remind", "/pending", f"/wardrobe/trip/{self.trip('折云港周末散步')}?low=12&rain=yes", "/wardrobe"):
            self.assertEqual(self.web.get(path).status_code, 200)
        self.assertEqual(dump(), before)

    def test_answering_and_changing_ones_mind(self):
        fields = {"rule": "runout", "thing": self.thing("芦湾")}
        answered = self.post("/advice/answer", **fields, answer="wrong")
        self.assertEqual((answered.status_code, answered.headers["location"]), (303, "/cellar"))
        page = self.web.get("/cellar").text
        self.assertNotIn('class="advice-card"', page)
        self.assertIn("你说过不用", page)
        self.assertEqual(self.post("/advice/answer", **fields, answer="useful").status_code, 400)
        self.assertEqual(self.post("/advice/undo", **fields).status_code, 303)
        self.assertNotIn("你说过不用", self.web.get("/cellar").text)
        self.assertEqual(self.post("/advice/off", rule="late").headers["location"], "/remind")
        self.assertNotIn("通常晚", self.web.get("/remind").text)
        self.assertEqual(self.post("/advice/on", rule="late").status_code, 303)
        self.assertIn("通常晚", self.web.get("/remind").text)
        for endpoint, bad in (("/advice/off", {"rule": "x"}), ("/advice/answer", {**fields, "answer": "x"}), ("/advice/answer", {"rule": "item", "thing": 1, "answer": "wrong"}),
                              ("/advice/answer", {"rule": "late", "thing": "x", "answer": "wrong"}), ("/advice/secret", {})):
            with self.subTest(bad):
                self.assertEqual(self.post(endpoint, **bad).status_code, 400)
        self.assertEqual(self.web.post("/advice/off", data={"rule": "late"}, follow_redirects=False).status_code, 403)

    def test_a_trip_from_the_list_to_what_was_used(self):
        path = f"/wardrobe/trip/{self.trip('折云港周末散步')}"
        page = self.web.get(path + "?low=12").text
        for words in ("折云薄外套", "群岛转换插头", "从以前的行程学到", "以前常常带了没用上", "手机充电器"):
            self.assertIn(words, page)
        self.assertEqual(self.web.get(path + "?low=abc").status_code, 400)
        self.assertEqual(self.web.get(path + "?low=nan").status_code, 400)
        for missing in ("/wardrobe/trip/999", f"/wardrobe/trip/{2**63}"):
            self.assertEqual(self.web.get(missing).status_code, 404)
        plug, coat = self.thing("群岛转换插头"), self.thing("折云薄外套")
        self.assertEqual(self.post(path + "/packed", path, thing=[plug, coat]).status_code, 303)
        self.assertEqual(self.sql("SELECT count(*) FROM links WHERE rel = 'packed'"), [(2,)])
        self.assertEqual(self.post(path + "/learned", path, thing=plug).status_code, 303)
        self.assertNotIn("5 次里有 5 次用得上", self.web.get(path).text)
        past = f"/wardrobe/trip/{self.trip('苇岸采风手记')}"
        self.assertIn("用上了吗", self.web.get(past).text)
        self.assertEqual(self.post(past + "/used", past, **{f"thing-{plug}": "used", f"thing-{coat}": ""}).status_code, 303)
        self.assertEqual(self.post(past + "/used", past, **{f"thing-{plug}": "bad"}).status_code, 400)
        self.assertEqual(self.sql("SELECT rel FROM links JOIN things t ON t.id = from_id WHERE t.label = '苇岸采风手记' AND to_id = ?", plug), [("used",)])

    def test_what_was_worn(self):
        today = date.today()
        self.assertEqual(self.post("/wardrobe/worn", "/wardrobe", day=today.isoformat(), garment=["1", "3"]).status_code, 303)
        self.assertEqual(self.sql("SELECT garment_id FROM worn WHERE day = ?", today.isoformat()), [(1,), (3,)])
        self.assertIn(f"最近 {today.isoformat()}", self.web.get("/wardrobe").text)
        self.assertIn("一起穿过 3 天", self.web.get(f"/links/{self.thing('云纹白衬衫')}").text)
        for fields in ({"day": "x"}, {"day": (today + timedelta(days=1)).isoformat()}, {"day": today.isoformat(), "garment": "999"}):
            with self.subTest(fields):
                self.assertEqual(self.post("/wardrobe/worn", "/wardrobe", **fields).status_code, 400)
        self.assertEqual(self.sql("SELECT count(*) FROM worn WHERE day = ?", today.isoformat()), [(2,)])

    def test_a_trip_keeps_its_purpose(self):
        fields = {"title": "虚构出差", "start_date": "2027-03-01", "end_date": "2027-03-02"}
        self.assertEqual(self.post("/travel/trips", "/travel", **fields, purpose="work").status_code, 303)
        self.assertEqual(self.sql("SELECT purpose FROM trips WHERE title = '虚构出差'"), [("work",)])
        self.assertEqual(self.post("/travel/trips", "/travel", **fields, purpose="x").status_code, 400)

    def test_an_empty_private_instance_stays_quiet(self):
        with TemporaryDirectory() as folder:
            instance = open_instance(Path(folder) / "new", "demo")
            with closing(sqlite3.connect(instance.database)) as conn, conn:
                conn.executescript("PRAGMA foreign_keys = ON; DELETE FROM trips; DELETE FROM stock_log; DELETE FROM remind_items; DELETE FROM garments;")
            with TestClient(create_app(instance), base_url=instance.url) as web:
                for page in ("/", "/wardrobe", "/cellar", "/remind"):
                    self.assertNotIn('class="advice-card"', web.get(page).text)


if __name__ == "__main__":
    unittest.main()
