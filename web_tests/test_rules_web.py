"""HTML workflows against an isolated instance filled only with fictional data."""
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import unittest

from fastapi.testclient import TestClient

from app.instance import open_instance
from app.main import create_app


class Forms(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.forms = {}
        self.current = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.current = {}
            self.forms.setdefault(attrs.get("action", ""), []).append(self.current)
        elif self.current is not None and tag == "input" and attrs.get("name"):
            self.current[attrs["name"]] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None


class RulesWebTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        instance = open_instance(Path(directory) / "instance", "demo", port=8000)
        self.client = self.enterContext(TestClient(create_app(instance), base_url="http://127.0.0.1:8000"))

    def page(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, response.text[:300])
        return response.text

    def post_form(self, path, page, **fields):
        form = Forms(page).forms[path][0]
        self.assertTrue(form["csrf"])
        data = {**form, **fields}
        response = self.client.post(path, data=data, follow_redirects=False,
                                    headers={"Origin": "http://127.0.0.1:8000"})
        self.assertEqual(response.status_code, 303, response.text[:300])
        return self.page(response.headers["location"])

    def test_create_daily_reminder_then_complete_and_undo_today(self):
        before = self.page("/remind")
        created = self.post_form("/remind/new", before, title="彩纸观测站换灯")
        paths = set(Forms(created).forms) - set(Forms(before).forms)
        path, = [p for p in paths if re.fullmatch(r"/remind/\d+/feedback", p)]
        self.assertIn("彩纸观测站换灯", created)
        date_key = date.today().isoformat()
        done = self.post_form(path, created, occ=date_key, action="done", week="0")
        self.assertIn("已标记完成", done)
        self.assertIn("撤销完成", done)
        undone = self.post_form(path, done, occ=date_key, action="undo", week="0")
        self.assertIn("已撤销完成标记", undone)
        self.assertIn("下一周", self.page("/remind?week=1"))
        self.assertIn("提醒名称须为", self.post_form("/remind/new", undone, title=" "))

    def test_card_cycle_records_only_once_and_can_be_undone(self):
        before = self.page("/cards")
        created = self.post_form("/cards/new", before, name="云帆模型卡", last4="0268", due_day="23")
        paths = set(Forms(created).forms) - set(Forms(before).forms)
        mark, = [p for p in paths if re.fullmatch(r"/cards/\d+/paid", p)]
        due = Forms(created).forms[mark][0]["due_date"]
        settled = self.post_form(mark, created, due_date=due)
        undo = mark.replace("/paid", "/unpaid")
        self.assertEqual(Forms(settled).forms[undo][0]["due_date"], due)
        duplicate = self.post_form(mark, settled, due_date=due)
        self.assertEqual(len(Forms(duplicate).forms[undo]), 1)
        undone = self.post_form(undo, duplicate, due_date=due)
        self.assertNotIn(undo, Forms(undone).forms)
        self.assertEqual(Forms(undone).forms[mark][0]["due_date"], due)
        bad = self.post_form("/cards/new", undone, name="云帆模型卡", last4="abcd", due_day="23")
        self.assertIn("尾号仅可填写", bad)

    def test_manual_signal_history_accepts_two_days_and_replaces_a_date(self):
        path = "/signals/record"
        first = date.today() + timedelta(days=10)
        second = first + timedelta(days=1)
        page = self.post_form(path, self.page("/signals"), date=first.isoformat(), exposure="0", close="62.125")
        page = self.post_form(path, page, date=second.isoformat(), exposure="1", close="67.125")
        page = self.post_form(path, page, date=first.isoformat(), exposure="1", close="64.875")
        self.assertNotIn("62.125", page)
        self.assertLess(page.index("67.125"), page.index("64.875"))
        replay = self.post_form(path, page, date=first.isoformat(), exposure="1", close="64.875")
        self.assertIn("记录与已有数据相同", replay)
        bad = self.post_form(path, replay, date=second.isoformat(), exposure="1", close="NaN")
        self.assertIn("测量值须为有限数字", bad)
        self.assertIn("67.125", bad)


if __name__ == "__main__":
    unittest.main()
