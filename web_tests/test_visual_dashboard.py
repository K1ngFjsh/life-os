"""The dashboard and inventory filters use records from the selected instance."""

from datetime import date
from pathlib import Path
from sqlite3 import connect
from tempfile import TemporaryDirectory
from contextlib import closing
import unittest

from fastapi.testclient import TestClient

from app.instance import open_instance
from app.main import create_app


class VisualDashboardTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.instance = open_instance(self.root / "demo", "demo")
        self.client = self.enterContext(TestClient(create_app(self.instance), base_url=self.instance.url))

    def test_paid_cycle_disappears_from_home_without_changing_the_other_demo(self):
        other = open_instance(self.root / "other-demo", "demo")
        second = self.enterContext(TestClient(create_app(other), base_url=other.url))
        name = "云帆练习卡"
        self.assertIn(name, self.client.get("/").text)
        with closing(connect(self.instance.database)) as connection, connection:
            connection.execute(
                """INSERT INTO card_payments(card_id, due_date, paid_at)
                   SELECT id, ?, ? FROM cards WHERE name = ?""",
                (date.today().isoformat(), date.today().isoformat(), name),
            )
        def attention(client):
            html = client.get("/").text
            return html.split('aria-labelledby="attention-title"', 1)[1].split("</section>", 1)[0]
        self.assertNotIn(name, attention(self.client))
        self.assertIn(name, attention(second))
        self.assertIn("给纸月旅行本画一片叶子", attention(self.client))

    def test_cellar_filter_and_group_show_only_inventory_in_the_selected_rack(self):
        with closing(connect(self.instance.database)) as connection:
            rack = connection.execute("SELECT id FROM cellar_locations WHERE name = ?", ("纸月酒架",)).fetchone()[0]
        for group in ("type", "region", "country", "grape"):
            with self.subTest(group=group):
                response = self.client.get("/cellar", params={"location": rack, "group": group})
                self.assertEqual(response.status_code, 200)
                self.assertIn("雾芽红酿", response.text)
                self.assertNotIn("星砂气泡", response.text)
        fallback = self.client.get("/cellar", params={"location": "unknown", "group": "unknown"})
        self.assertEqual(fallback.status_code, 200)
        self.assertIn("星砂气泡", fallback.text)
