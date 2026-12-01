"""Submit the same local forms used by the four module pages."""

import unittest
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app import db
from app.instance import open_instance
from app.main import create_app
from app.modules.cellar import repo as cellar
from app.modules.dining import repo as dining
from app.modules.travel import repo as travel


class HiddenFields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        item = dict(attrs)
        if tag == "input" and item.get("type") == "hidden" and "name" in item:
            self.fields[item["name"]] = item.get("value", "")


class LifeWebTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.instance = open_instance(Path(directory) / "demo", "demo")
        self.client = self.enterContext(TestClient(create_app(self.instance), base_url=self.instance.url))
        self.enterContext(db.use_space(self.instance.database))

    def submit(self, page, action, values, expected=303):
        response = self.client.get(page)
        self.assertEqual(response.status_code, 200)
        parser = HiddenFields()
        parser.feed(response.text)
        self.assertIn("csrf", parser.fields)
        response = self.client.post(
            action, data={**values, "csrf": parser.fields["csrf"]},
            headers={"Origin": self.instance.url}, follow_redirects=False,
        )
        self.assertEqual(response.status_code, expected, response.text[:200])
        return response

    def test_inventory_receipt_and_consumption(self):
        self.submit("/cellar", "/cellar/locations", {"name": "折纸亭仓"})
        locations, _ = cellar.inventory()
        warehouse = next(item["id"] for item in locations if item["name"] == "折纸亭仓")
        self.submit("/cellar", "/cellar/bottles", {"name": "青穗纸灯", "qty": 2, "location_id": warehouse})
        _, inventory = cellar.inventory()
        bottle = next(item for item in inventory if item["name"] == "青穗纸灯")
        self.assertEqual(bottle["qty"], 2)
        self.submit("/cellar", f"/cellar/bottles/{bottle['id']}/consume", {})
        self.assertEqual(cellar.get_bottle(bottle["id"])["qty"], 1)
        self.assertIn("青穗纸灯", self.client.get("/cellar").text)
        error = self.submit("/cellar", "/cellar/locations", {"name": "折纸亭仓"}, 409)
        self.assertIn("已经存在", error.text)

    def test_dining_wishlist_and_visit(self):
        self.submit("/dining", "/dining/restaurants", {"name": "纸林月舟小馆"})
        rid = next(item["id"] for item in dining.list_restaurants() if item["name"] == "纸林月舟小馆")
        self.submit("/dining", f"/dining/restaurants/{rid}/visits", {"visit_date": "2001-01-12"})
        row = dining.get_restaurant(rid)
        self.assertEqual((row["status"], row["visit_count"]), ("visited", 1))
        html = self.client.get("/dining").text
        self.assertIn("2001-01-12", html)
        error = self.submit("/dining", f"/dining/restaurants/{rid}/visits", {"visit_date": "invalid"}, 400)
        self.assertIn("有效的到访日期", error.text)

    def test_trip_with_new_local_city(self):
        dates = {"title": "雾纸湾小巡游", "start_date": "2083-10-04", "end_date": "2083-10-05"}
        self.submit("/travel", "/travel/trips", dates)
        trip_id = next(item["id"] for item in travel.list_itineraries() if item["title"] == dates["title"])
        self.submit("/travel", f"/travel/trips/{trip_id}/stops", {"city": "折帆云港", "country_code": "xw"})
        html = self.client.get("/travel").text
        self.assertIn("折帆云港 · XW", html)
        self.assertEqual(travel.get_trip(trip_id)["stops"][0]["name_en"], "折帆云港")
        error = self.submit("/travel", "/travel/trips", {**dates, "end_date": "2080-01-01"}, 400)
        self.assertIn("结束日期不能早于", error.text)

    def test_news_local_authoring_search_and_detail(self):
        result = self.submit("/news", "/news/items", {"title": "风铃纸桥通行", "summary": "地方通讯记录了月湾灯塔的进展。"})
        self.assertTrue(result.headers["location"].startswith("/news/items/"))
        detail = self.client.get(result.headers["location"])
        self.assertEqual(detail.status_code, 200)
        self.assertIn("地方通讯记录了月湾灯塔的进展。", detail.text)
        found = self.client.get("/news", params={"q": "月湾灯塔"})
        self.assertIn("风铃纸桥通行", found.text)
        empty = self.client.get("/news", params={"q": "纸桥之外的漂浮声窗"})
        self.assertIn("没有匹配的新闻", empty.text)
        self.assertNotIn("风铃纸桥通行", empty.text)
        missing = self.client.get("/news/items/absent-local-test-item")
        self.assertEqual(missing.status_code, 404)
        self.assertIn("找不到这条新闻", missing.text)
