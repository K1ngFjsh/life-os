"""Submit the same local forms used by the four module pages."""

import unittest
from contextlib import closing
from datetime import date, timedelta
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

    def test_restock_fills_missing_classification_and_rolls_back_conflicts(self):
        self.submit("/cellar", "/cellar/locations", {"name": "木板桥试验仓"})
        locations, _ = cellar.inventory()
        location = next(item["id"] for item in locations if item["name"] == "木板桥试验仓")
        receipt = {"name": "试种藤酒", "qty": 1, "location_id": location}
        action = "/cellar/bottles"

        self.submit("/cellar", action, receipt)
        self.submit("/cellar", action, {**receipt, "type": "试验类型", "region": "蒲灯丘",
                                        "country": "折纸群岛", "grape": "霜点葡萄"})
        self.submit("/cellar", action, {**receipt, "type": "", "region": "   ", "country": "", "grape": ""})
        self.submit("/cellar", action, receipt)

        def snapshot():
            with closing(db.get_connection()) as connection:
                inventory = [tuple(row) for row in connection.execute(
                    "SELECT type, region, country, grape, qty FROM bottles WHERE location_id = ?", (location,)
                )]
                changes = [row["delta"] for row in connection.execute(
                    "SELECT delta FROM stock_log WHERE bottle_name = ? ORDER BY id", (receipt["name"],)
                )]
            return inventory, changes

        recorded = ([("试验类型", "蒲灯丘", "折纸群岛", "霜点葡萄", 4)], [1, 1, 1, 1])
        self.assertEqual(snapshot(), recorded)
        rejected = self.submit("/cellar", action, {**receipt, "grape": "另一种葡萄"}, 409)
        self.assertIn("已有不同的分类", rejected.text)
        self.assertEqual(snapshot(), recorded)
        self.submit("/cellar", action, {**receipt, "country": "山" * 121}, 400)
        self.assertEqual(snapshot(), recorded)
        for group, label in (("type", "试验类型"), ("region", "蒲灯丘"), ("country", "折纸群岛"), ("grape", "霜点葡萄")):
            result = self.client.get("/cellar", params={"location": location, "group": group})
            self.assertEqual(result.status_code, 200)
            self.assertIn(f"<h2>{label}</h2>", result.text)

    def test_due_once_can_be_completed_and_undone_from_its_week(self):
        today = date.today()
        future = today + timedelta(days=1)
        title = "按期归还虚构的月台样册"
        with closing(db.get_connection()) as conn, conn:
            def create_once(label, day, archived=False):
                return conn.execute(
                    "INSERT INTO remind_items(title, kind, due_date, created_at, archived) VALUES (?, 'once', ?, ?, ?)",
                    (label, day.isoformat(), today.isoformat(), archived),
                ).lastrowid

            due_id = create_once(title, today)
            future_id = create_once("明日月台样册", future)
            hidden_id = create_once("封存的样册", today, True)

        def saved(item_id):
            with closing(db.get_connection()) as conn:
                return conn.execute("SELECT done_at FROM remind_items WHERE id = ?", (item_id,)).fetchone()[0]

        def feedback(item_id, day, *, action="done", week="0"):
            result = self.submit("/remind", f"/remind/{item_id}/feedback",
                                 {"occ": day.isoformat(), "action": action, "week": week})
            return result.headers["location"]

        self.assertIn(title, self.client.get("/").text)
        self.assertIn(f'action="/remind/{due_id}/feedback"', self.client.get("/remind").text)
        future_week = "1" if today.weekday() == 6 else "0"
        self.assertNotIn(f'action="/remind/{future_id}/feedback"', self.client.get("/remind", params={"week": future_week}).text)
        for item, day, week in ((future_id, future, future_week), (hidden_id, today, "0"),
                                (due_id, today, "-1"), (due_id, today - timedelta(days=1), "0")):
            self.assertIn("notice=invalid", feedback(item, day, week=week))
            self.assertIsNone(saved(item))

        self.assertIn("notice=done", feedback(due_id, today))
        completed_at = saved(due_id)
        self.assertIsNotNone(completed_at)
        self.assertNotIn(title, self.client.get("/").text)
        self.assertIn("notice=done", feedback(due_id, today))
        self.assertEqual(saved(due_id), completed_at)
        self.assertIn("notice=undo", feedback(due_id, today, action="undo"))
        self.assertIsNone(saved(due_id))
        self.assertIn(title, self.client.get("/").text)

    def test_dining_wishlist_and_visit(self):
        self.submit("/dining", "/dining/restaurants", {"name": "纸林月舟小馆"})
        with db.transaction(read_only=True) as conn:
            rid = dining.restaurants(conn, "wish", "纸林月舟", 5, 0)[0]["id"]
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
