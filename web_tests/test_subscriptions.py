"""Subscription workflows on disposable instances with fictional services and cards."""
import re
import sqlite3
import unittest
from contextlib import closing, redirect_stderr
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import server
from app.instance import open_instance
from app.main import create_app
from app.modules.subscriptions.routes import forecast
from web_tests.test_rules_web import Forms


class ForecastTests(unittest.TestCase):
    def test_year_groups_month_end_and_weekly_charges_in_each_currency(self):
        start = date(2040, 1, 31)
        base = dict(anchor_date=start, due=start, currency="SGD", frequency="monthly",
                    payment="bank", method="银行代扣", category="media", amount_minor=150)
        items = [
            dict(base, id=1),
            dict(base, id=2, frequency="weekly", payment="apple", method="Apple 账户",
                 category="learning", amount_minor=250),
            dict(base, id=3, currency="JPY", frequency="yearly", amount_minor=900),
            dict(base, id=4, due=None),
        ]
        result = forecast(items, start, "year")
        self.assertEqual((result["start"], result["end"]), (start, date(2040, 12, 31)))
        self.assertEqual(dict(result["amounts"]), {"SGD": "138.00", "JPY": "900"})
        charts = {chart["code"]: chart for chart in result["charts"]}
        for code, count, total in [("SGD", 60, 13800), ("JPY", 1, 900)]:
            chart = charts[code]
            self.assertEqual(len(chart["bars"]), 12)
            self.assertEqual(chart["count"], count)
            for dimension in ("bars", "payment", "category"):
                self.assertEqual(sum(group["minor"] for group in chart[dimension]), total)
                self.assertEqual(sum(group["count"] for group in chart[dimension]), count)
        self.assertEqual(charts["SGD"]["services"], 2)
        self.assertEqual(charts["SGD"]["bars"][1]["minor"], 1150)
        self.assertIn((date(2040, 2, 29), items[0]), result["events"])
        self.assertEqual([(g["key"], g["count"]) for g in charts["SGD"]["category"]],
                         [("learning", 48), ("media", 12)])


class SubscriptionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.today = date.today()
        self.instance = open_instance(self.root / "first", "demo")
        self.client = self.preview(self.instance)
        self.fields = dict(name="雨林速写月刊", currency="SGD", amount="14.25", frequency="monthly",
                           payment="card:1", anchor=self.day(0), status="active", cancel_by="")

    def preview(self, instance):
        app = create_app(instance, subscriptions_demo=True)
        return self.enterContext(TestClient(app, base_url=instance.url))

    def day(self, offset):
        return (self.today + timedelta(days=offset)).isoformat()

    def page(self, **params):
        response = self.client.get("/subscriptions", params=params)
        self.assertEqual(response.status_code, 200)
        return response.text

    def form(self, path="/subscriptions/new"):
        fields, = Forms(self.page()).forms[path]
        key = "token" if path == "/subscriptions/new" else "version"
        self.assertTrue(fields["csrf"] and fields[key])
        return {"csrf": fields["csrf"], key: fields[key]}

    def submit(self, fields, path="/subscriptions/new", expected=303):
        response = self.client.post(path, data=fields, follow_redirects=False,
                                    headers={"Origin": self.instance.url})
        self.assertEqual(response.status_code, expected, response.text[:150])
        return response.headers.get("location")

    def add(self, **changes):
        location = self.submit(self.form() | self.fields | changes)
        self.assertRegex(location, r"^/subscriptions#sub-\d+$")
        return location.split("#sub-")[1]

    def test_preview_requires_explicit_opt_in_and_a_temporary_demo(self):
        ordinary = open_instance(self.root / "ordinary", "demo")
        with TestClient(create_app(ordinary), base_url=ordinary.url) as client:
            self.assertEqual(client.get("/subscriptions").status_code, 404)
            home = client.get("/").text
            self.assertEqual(home.count('class="dash-tile"'), 7)
            self.assertNotIn('href="/subscriptions"', home)
        private = open_instance(self.root / "synthetic-private", "private")
        with self.assertRaises(ValueError):
            create_app(private, subscriptions_demo=True)
        for mode in ("demo", "serve"):
            with self.subTest(mode=mode), patch.object(server, "open_instance") as opened:
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as failure:
                    server.main([mode, "--subscriptions", "--data-dir", str(self.root / "unused")])
                self.assertEqual(failure.exception.code, 2)
                opened.assert_not_called()

    def test_registration_retry_and_foreign_form_are_isolated(self):
        other = self.preview(open_instance(self.root / "second", "demo"))
        foreign, = Forms(other.get("/subscriptions").text).forms["/subscriptions/new"]
        payload = self.form() | self.fields
        for token in ("", foreign["csrf"]):
            self.submit(payload | {"csrf": token}, expected=403)
        self.assertNotIn(self.fields["name"], self.page())
        location = self.submit(payload)
        self.assertEqual(self.submit(payload), location)
        self.submit(payload | {"name": "重复提交的另一份月刊"}, expected=409)
        self.assertNotIn("重复提交的另一份月刊", self.page())
        edits = [path for path in Forms(self.page(q=self.fields["name"])).forms if path.endswith("/edit")]
        self.assertEqual(len(edits), 1)
        self.assertNotIn(self.fields["name"], other.get("/subscriptions").text)
        self.assertNotIn(self.fields["name"], other.get("/").text)

    def test_invalid_amounts_cards_and_trial_dates_do_not_save(self):
        invalid = [
            {"name": "样本 1234 5678 9"}, {"token": ""}, {"currency": "INVALID"},
            {"amount": "0"}, {"amount": "-10"}, {"amount": "1.005"}, {"amount": "NaN"},
            {"currency": "JPY", "amount": "1.1"}, {"payment": "card:999999"},
            {"payment": "card:0"}, {"payment": "unlisted"}, {"frequency": "sometimes"},
            {"anchor": "2030-02-30"}, {"status": "trial", "anchor": self.day(2)},
            {"status": "trial", "anchor": self.day(-1), "cancel_by": self.day(-2)},
            {"status": "trial", "anchor": self.day(2), "cancel_by": self.day(3)},
        ]
        for fields in invalid:
            with self.subTest(fields=fields):
                self.submit(self.form() | self.fields | fields, expected=400)
        self.assertNotIn(self.fields["name"], self.page())

    def test_trial_cancellation_deadline_appears_on_home_until_stopped(self):
        fields = self.fields | dict(name="极夜速绘课", status="trial", payment="apple",
                                    anchor=self.day(20), cancel_by=self.day(7))
        key = self.add(**fields)
        home = self.client.get("/").text
        self.assertIn(fields["name"], home)
        self.assertIn(f'href="/subscriptions#sub-{key}"', home)
        path = f"/subscriptions/{key}/edit"
        self.submit(self.form(path) | fields | {"status": "stopped"}, path)
        self.assertNotIn(fields["name"], self.client.get("/").text)

    def test_currency_stays_selected_in_a_period_without_charges(self):
        key = self.add(name="月白图鉴", currency="JPY", frequency="yearly", amount="7800",
                       anchor=self.day(65))
        annual = self.page(period="year", currency="JPY")
        self.assertIn("<span>JPY</span> <strong>7,800</strong>", annual)
        for period in ("30", "next"):
            with self.subTest(period=period):
                html = self.page(period=period, currency="JPY")
                self.assertIn('data-code="JPY" type="button" aria-pressed="true"', html)
                self.assertIn("<span>JPY</span> <strong>0</strong>", html)
                self.assertIn('data-code="SGD" type="button" aria-pressed="false"', html)
                self.assertNotIn('data-currency-code="JPY"', html)
                self.assertIn(f'href="#sub-{key}"', html)
                self.assertIn(f"下次预计扣款 {self.day(65)}", html)
        single = self.page(q="月白图鉴")
        self.assertNotIn('class="sub-event"', single)
        self.assertNotIn('class="bar"', single)
        self.assertNotIn('class="legend-row"', single)
        self.assertNotIn('data-code="JPY"', self.page(q="晴窗周刊", currency="JPY"))

    def test_category_edit_and_old_form_retain_the_selected_category(self):
        key = self.add()
        path = f"/subscriptions/{key}/edit"
        self.assertIn(path, Forms(self.page(category="uncategorized")).forms)
        self.submit(self.form(path) | self.fields | {"category": "learning"}, path)
        self.assertNotIn(path, Forms(self.page(category="uncategorized")).forms)
        self.submit(self.form(path) | self.fields | {"payment": "apple"}, path)
        self.assertIn(path, Forms(self.page(category="learning", payment="apple")).forms)
        self.assertNotIn(path, Forms(self.page(category="learning", payment="card:1")).forms)
        self.submit(self.form(path) | self.fields | {"category": "unsupported"}, path, expected=400)
        self.assertIn(path, Forms(self.page(category="learning", payment="apple")).forms)
        self.assertEqual(self.client.get("/subscriptions", params={"category": "unsupported"}).status_code, 400)

    def test_keyword_payment_and_status_filters_intersect(self):
        target = self.add(name="雨林速写季刊", payment="wallet", status="trial", frequency="quarterly",
                          anchor=self.day(4), cancel_by=self.day(2))
        self.add(name="雨林速写周报", payment="wallet", frequency="weekly")
        self.add(name="雨林速写年册", payment="bank", status="trial", frequency="yearly",
                 anchor=self.day(8), cancel_by=self.day(5))
        self.add(name="珊瑚美术馆", payment="wallet", status="trial",
                 anchor=self.day(4), cancel_by=self.day(2))
        result = self.page(q="雨林速写", payment="wallet", status="trial")
        self.assertIn("雨林速写季刊", result)
        self.assertIn(self.day(2), result)
        self.assertIn(self.day(4), result)
        self.assertEqual([key for key in Forms(result).forms if key.endswith("/edit")],
                         [f"/subscriptions/{target}/edit"])

    def test_only_matching_bills_count_once_per_occurrence_and_currency(self):
        self.add(name="青松日报", amount="1.15", frequency="weekly")
        self.add(name="青松旅行刊", amount="2.60", currency="USD", frequency="weekly")
        self.add(name="青松相册", amount="25.00", frequency="monthly")
        self.add(name="青松旧刊", amount="20.00", frequency="weekly", status="stopped")
        self.add(name="青松邮报", amount="30.00", frequency="weekly", payment="wechat")
        result = self.page(q="青松", frequency="weekly", payment="card:1")
        self.assertEqual(result.count('class="sub-event"'), 10)
        self.assertIn("<span>SGD</span> <strong>5.75</strong>", result)
        self.assertIn("<span>USD</span> <strong>13.00</strong>", result)
        self.assertNotIn("青松相册", result)
        self.assertNotIn("青松邮报", result)

    def test_switch_payment_and_stop_without_touching_the_card_ledger(self):
        def payments():
            with closing(sqlite3.connect(self.instance.database)) as conn:
                return conn.execute("SELECT * FROM card_payments ORDER BY id").fetchall()

        before = payments()
        key = self.add()
        path = f"/subscriptions/{key}/edit"
        home = self.client.get("/").text
        self.assertIn('href="/subscriptions"', home)
        self.assertIn(self.fields["name"], home)
        self.assertIn(self.fields["name"], self.page(payment="card:1", status="active"))
        self.assertEqual(payments(), before)
        old = self.form(path) | self.fields
        switched = old | {"payment": "bank"}
        self.submit(switched, path)
        self.submit(switched, path)
        self.submit(old | {"amount": "28.50"}, path, expected=409)
        self.assertIn(self.fields["name"], self.page(payment="bank"))
        self.assertNotIn(self.fields["name"], self.page(payment="card:1"))
        stop = self.form(path) | self.fields | {"payment": "bank", "status": "stopped"}
        self.submit(stop, path)
        self.assertIn(self.fields["name"], self.page(status="stopped"))
        self.assertNotIn(self.fields["name"], self.page(status="active"))
        self.assertNotIn(self.fields["name"], self.client.get("/").text)
        self.assertEqual(payments(), before)
