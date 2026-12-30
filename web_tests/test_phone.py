"""The phone app's entrance, using fictional records and temporary instances only."""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import textwrap
import time
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

import old_format
from app.modules.dining.repo import michelin_of
from app import accounts, backup, db, instance as instances, vault
from app.engine import sqlite3
from app.instance import InstanceError, open_instance
from app.main import create_app
from app.modules.access import repo as access
from app.modules.approvals import repo as approvals
from app.modules.pending import repo as pending
from app.modules.phone import actions, checks, repo as phone, snapshot
from app.modules.travel import repo as travel

PASSWORD = "paper-boat-harbour"
API = "/api/app/v1"
TODAY = date.today()
CHINESE = re.compile("[\u3400-\u9fff]")


# Every guess at a password costs 128 MB and a moment on purpose. Here that would only make each test slower.
setUpModule, tearDownModule = old_format.quick_locks()


def day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def private(path: Path, **options):
    instance = open_instance(path, "private", **options)
    recovery = accounts.claim_owner(instance, instance.claim_file.read_text(encoding="ascii").strip(), "owner", PASSWORD)
    vault.confirm(instance.database.parent, recovery)
    return instance


class PhoneCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.instance = private(self.root / "private")
        self.app = create_app(self.instance)
        self.web = self.enterContext(TestClient(self.app, base_url=self.instance.url, raise_server_exceptions=False))
        self.web.event_hooks = {"response": [self.has_both_languages]}
        self.token = self.sign_in().json()["token"]
        self.number = 0

    def sign_in(self, password=PASSWORD, **fields):
        return self.web.post(API + "/session", json={"username": "owner", "password": password, "device": "虚构手机", **fields})

    def has_both_languages(self, response):
        """Checked for every answer in this file: a refusal says why in Chinese and in English."""
        response.read()
        if response.status_code >= 400 and response.request.url.path.startswith(accounts.APP_PATH):
            answer = response.json()
            self.assertRegex(answer["error"], CHINESE)
            self.assertRegex(answer["error_en"], r"^[A-Z][ -~]+\.$")

    def sql(self, statement, *args):
        with closing(db.connect(self.instance.database)) as conn, conn:
            conn.execute("PRAGMA foreign_keys = ON")
            return conn.execute(statement, args).fetchall()

    def send(self, method, path, body=None, **headers):
        return self.web.request(method, API + path, json=body, headers={"Authorization": f"Bearer {self.token}", **headers})

    def request(self, name, args, **changes):
        self.number += 1
        module, action = name.split(".")
        return {"request_id": f"r{self.number}", "module": module, "action": action, "args": args, "source": "owner", **changes}

    def do(self, name, /, **args):
        response = self.send("POST", "/actions", self.request(name, args))
        self.assertEqual(response.status_code, 200, response.text)
        answer = response.json()
        self.assertEqual(answer["lifeos"], 1)
        self.modules, self.changes = answer["snapshot"]["modules"], answer["snapshot"]["changes"]
        self.inbox = answer["snapshot"]["inbox"]
        return answer["id"]

    def refuse(self, name, words="", status=400, /, **args):
        tables = "\n".join(self.dump())
        response = self.send("POST", "/actions", self.request(name, args))
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.json()["lifeos"], 1)
        self.assertIn(words, response.json()["error"])
        self.assertEqual("\n".join(self.dump()), tables)

    def dump(self):
        with closing(db.connect(self.instance.database)) as conn:
            return {name: rows for name, rows in old_format.contents(conn).items() if name != "phone_sessions"}

    def propose(self, *items):
        base = {"args": {}, "unsure": [], "source": "ai", "note": None, "group": None}
        return self.send("POST", "/inbox", {"items": [{**base, "client_id": f"c{index}", **item} for index, item in enumerate(items)]})

    def one(self, kind, collection, identifier):
        return next(item for item in self.modules[kind][collection] if item["id"] == identifier)

    def form(self, path, endpoint, **fields):
        token = re.search(r'name="csrf" value="([^"]+)"', self.web.get(path).text).group(1)
        return self.web.post(endpoint, data={"csrf": token, **fields}, follow_redirects=False)

    def web_login(self):
        self.assertEqual(self.form("/login", "/login", username="owner", password=PASSWORD).status_code, 303)


class SignInTests(PhoneCase):
    def test_only_a_digest_is_stored_and_signing_out_ends_the_session(self):
        self.assertRegex(self.token, r"^lifeos_app_[\w-]{43}$")
        with closing(db.connect(self.instance.database)) as conn:
            self.assertNotIn(self.token, str(old_format.contents(conn)))
        answer = self.send("GET", "/snapshot")
        self.assertEqual(answer.status_code, 200)
        self.assertEqual((answer.headers["cache-control"], answer.headers["x-content-type-options"]), ("no-store", "nosniff"))
        self.assertNotIn("set-cookie", answer.headers)
        self.assertEqual(answer.json()["snapshot"]["user"], "owner")
        self.assertEqual(self.send("DELETE", "/session").status_code, 204)
        gone = self.send("GET", "/snapshot")
        self.assertEqual((gone.status_code, gone.json()["lifeos"], gone.headers["www-authenticate"]), (401, 1, "Bearer"))

    def test_session_slides_and_then_expires(self):
        self.sql("UPDATE phone_sessions SET expires = expires - 1000000, last_used_at = '2020-01-01T00:00:00Z'")
        before = self.sql("SELECT expires FROM phone_sessions")[0][0]
        self.send("GET", "/snapshot")
        expires, used = self.sql("SELECT expires, last_used_at FROM phone_sessions")[0]
        self.assertGreater(expires, before + 999_000)
        self.assertGreater(used, "2026")
        self.sql("UPDATE phone_sessions SET expires = 1")
        self.assertEqual(self.send("GET", "/snapshot").status_code, 401)
        self.sign_in()
        self.assertEqual(self.sql("SELECT count(*) FROM phone_sessions"), [(1,)])

    def test_wrong_details_share_the_attempt_limit_with_the_web_page(self):
        for body in ({"username": "owner"}, {"username": 3, "password": PASSWORD}, []):
            self.assertEqual(self.web.post(API + "/session", json=body).status_code, 400)
        self.assertEqual(self.sign_in(username="someone").status_code, 401)
        while (answer := self.sign_in("wrong password")).status_code == 401:
            self.assertEqual(answer.json()["lifeos"], 1)
        self.assertEqual((answer.status_code, answer.json()["lifeos"]), (429, 1))
        self.assertEqual(self.sign_in().status_code, 429)
        self.assertEqual(self.form("/login", "/login", username="owner", password=PASSWORD).status_code, 429)
        self.app.state.login_attempts.clear()
        self.assertEqual(self.sign_in().status_code, 201)

    def test_demo_and_unclaimed_instances_have_no_app_sign_in(self):
        for mode in ("demo", "private"):
            instance = open_instance(self.root / f"other-{mode}", mode)
            with TestClient(create_app(instance), base_url=instance.url) as client:
                answer = client.post(API + "/session", json={"username": "owner", "password": PASSWORD, "device": "x"})
                self.assertEqual((answer.status_code, answer.json()["lifeos"]), (403, 1))
                self.assertEqual(client.get(API + "/snapshot").status_code, 401)

    def test_each_key_opens_only_its_own_entrance(self):
        keys = {}
        with db.use_space(self.instance.database):
            for number, (kind, modules) in enumerate({"reader": access.READABLE, "writer": access.WRITABLE}.items(), 1):
                keys[kind] = access.issue(kind, kind)
                access.set_modules(number, set(modules), health_confirmed=True)
        for token in (*keys.values(), self.token + "x", "", self.token.removeprefix("lifeos_app_")):
            for method, path in (("GET", "/snapshot"), ("POST", "/actions"), ("POST", "/inbox"), ("DELETE", "/session"), ("GET", "/x")):
                self.assertEqual(self.send(method, path, Authorization=f"Bearer {token}").status_code, 401)
        self.assertEqual(self.send("GET", "/snapshot", Authorization=f"Basic {self.token}").status_code, 401)
        headers = {"Authorization": f"Bearer {self.token}"}
        self.assertEqual(self.web.post("/mcp", json={}, headers=headers).status_code, 401)
        for module in access.WRITABLE:
            self.assertEqual(self.web.post(f"/api/inbox/{module}", json={}, headers=headers).status_code, 401)
        for path in ("/", "/access", "/cellar", "/pending", "/api/app"):
            self.assertEqual(self.web.get(path, headers=headers, follow_redirects=False).status_code, 303, path)
        self.web_login()
        self.assertEqual(self.web.get("/access").status_code, 200)
        self.assertEqual(self.web.get(API + "/snapshot").status_code, 401)  # The browser's cookie is not enough.

    def test_every_refusal_is_json_with_the_marker(self):
        answers = [
            (400, self.send("GET", "/snapshot", Host="elsewhere.example")),
            (400, self.web.post(API + "/session", json={}, headers={"Host": "elsewhere.example"})),
            (403, self.send("GET", "/snapshot", Origin="https://elsewhere.example")),
            (403, self.web.post(API + "/session", json={}, headers={"Origin": "null"})),
            (404, self.send("GET", "/nothing")), (404, self.send("GET", "/actions")), (404, self.send("PUT", "/snapshot")),
            (400, self.send("POST", "/actions", [])), (400, self.send("POST", "/actions", {})),
        ]
        headers = {"Authorization": f"Bearer {self.token}"}
        for body, status in ((b"{", 400), (b"\xff", 400), (b"[" * 60_000, 400), (b'{"a":NaN}', 400), (b'{"a":"\\ud800"}', 400),
                             (b" " * (256 * 1024 + 1), 413)):
            answers.append((status, self.web.post(API + "/actions", content=body, headers=headers)))
        for status, answer in answers:
            with self.subTest(url=answer.request.url, status=status):
                self.assertEqual((answer.status_code, answer.json()["lifeos"]), (status, 1), answer.text)
                self.assertTrue(answer.json()["error"] and answer.json()["code"])
                self.assertEqual(answer.headers["cache-control"], "no-store")
        self.assertEqual(self.send("GET", "/snapshot", Origin=self.instance.url).status_code, 200)

    def test_an_unexpected_error_is_answered_and_its_text_is_not_logged(self):
        with patch.object(snapshot, "take", side_effect=RuntimeError("虚构私密备注")), self.assertLogs(level="ERROR") as log:
            answer = self.send("GET", "/snapshot")
        self.assertEqual((answer.status_code, answer.json()["lifeos"]), (500, 1))
        self.assertIn("RuntimeError", "".join(log.output))
        self.assertNotIn("虚构私密备注", "".join(log.output) + answer.text)

    def test_works_over_the_private_https_address_only(self):
        remote = private(self.root / "remote", public_origin="https://life.example")
        body = {"username": "owner", "password": PASSWORD, "device": "x"}
        with TestClient(create_app(remote), base_url="https://life.example") as client:
            self.assertEqual(client.post(API + "/session", json=body).status_code, 201)
        with TestClient(create_app(remote), base_url="http://life.example") as client:
            self.assertEqual((client.post(API + "/session", json=body).status_code,
                              client.post(API + "/session", json=body).json()["lifeos"]), (400, 1))

    def test_the_owner_can_sign_a_lost_phone_out_on_the_web(self):
        self.web_login()
        self.assertIn("虚构手机", self.web.get("/access").text)
        number = self.sql("SELECT id FROM phone_sessions")[0][0]
        self.assertEqual(self.web.post(f"/access/phones/{number}").status_code, 403)
        self.assertEqual(self.form("/access", f"/access/phones/{number}").status_code, 303)
        self.assertNotIn("虚构手机", self.web.get("/access").text)
        self.assertEqual(self.send("GET", "/snapshot").status_code, 401)


class ActionTests(PhoneCase):
    def test_cellar(self):
        rack, store = self.do("cellar.add_location", name="纸月酒架"), self.do("cellar.add_location", name=" 灯塔储藏室 ")
        self.refuse("cellar.add_location", "已经存在", name="纸月酒架")
        self.refuse("cellar.edit_location", "已经存在", id=store, name="纸月酒架")
        self.do("cellar.edit_location", id=store, name="灯塔")
        self.assertEqual(self.changes[0]["before"], {"id": store, "name": "灯塔储藏室"})
        wine = {"name": "潮汐红", "producer": "贝灯酒庄", "vintage": 2023, "type": "红葡萄酒", "volume_ml": 750, "location_id": rack}
        bottle = self.do("cellar.add_bottle", **wine, qty=2, price_hkd=165)
        self.assertEqual(self.do("cellar.add_bottle", **wine, qty=1, notes="虚构备注"), bottle)
        self.assertEqual(self.changes[0]["before"]["qty"], 2)
        found = self.one("cellar", "bottles", bottle)
        self.assertEqual((found["qty"], found["vintage"], found["price_hkd"], found["notes"], found["location"]),
                         (3, "2023", 165, "虚构备注", "纸月酒架"))
        self.refuse("cellar.add_bottle", "说明不同", **wine, qty=1, price_hkd=99)
        self.refuse("cellar.add_bottle", "类型", **{**wine, "type": "白葡萄酒"}, qty=1)
        self.refuse("cellar.add_bottle", "已不存在", 404, **{**wine, "location_id": 99}, qty=1)

        other = self.do("cellar.add_bottle", **{**wine, "location_id": store}, qty=5)
        self.refuse("cellar.edit_bottle", "另一条记录", id=other, location_id=rack)
        self.do("cellar.edit_bottle", id=other, vintage="2024", price_hkd=80, region="砂湾")
        self.do("cellar.edit_bottle", id=other, location_id=rack, region=None)
        found = self.one("cellar", "bottles", other)
        self.assertEqual((found["location_id"], found["vintage"], found["price_hkd"], found["region"], found["qty"]), (rack, "2024", 80, None, 5))
        self.refuse("cellar.edit_bottle", "另一条记录", id=other, vintage="2023")
        # The key follows the edit, so the same wine is recognised again.
        self.assertEqual(self.do("cellar.add_bottle", **{**wine, "vintage": "2024"}, qty=1), other)

        self.do("cellar.change_qty", id=other, delta=-2)
        self.do("cellar.change_qty", id=other, delta=3, reason="correct")
        self.refuse("cellar.change_qty", "只剩 7 瓶", id=other, delta=-8)
        self.refuse("cellar.change_qty", "增减", id=other, delta=0)
        self.do("cellar.delete_bottle", id=other)
        self.assertEqual(self.changes[0]["before"]["vintage"], "2024")
        self.assertEqual(self.sql("SELECT delta, reason FROM stock_log WHERE bottle_id = ? ORDER BY id", other),
                         [(5, "add"), (1, "add"), (-2, "consume"), (3, "correct"), (-7, "delete")])
        self.refuse("cellar.delete_bottle", "已不存在", 404, id=other)

    def test_dining(self):
        place = self.do("dining.add_restaurant", name="灯贝面房", cuisine="手工面食")
        self.assertEqual(self.one("dining", "restaurants", place)["status"], "wish")
        visit = self.do("dining.add_visit", restaurant_id=place, date=day(-1), rating=4.5, spend_amount=80, spend_ccy="HKD")
        self.do("dining.add_visit", restaurant_name=" 灯贝面房", date=day(-3))
        self.assertEqual(len(self.modules["dining"]["restaurants"]), 1)
        found = self.one("dining", "restaurants", place)
        self.assertEqual((found["status"], found["visit_count"], found["last_visit"], found["last_rating"]), ("visited", 2, day(-1), 4.5))
        self.do("dining.add_visit", restaurant_name="苇岸长桌", date=day(0))
        self.assertEqual(len(self.modules["dining"]["restaurants"]), 2)
        self.refuse("dining.add_visit", "餐厅", date=day(0))
        self.refuse("dining.add_visit", "到访日期", restaurant_id=place, date=day(1))
        self.do("dining.add_restaurant", name="苇岸长桌")
        self.refuse("dining.add_visit", "同名", restaurant_name="苇岸长桌", date=day(0))
        self.do("dining.edit_visit", id=visit, rating=None, dishes="宽面")
        self.assertEqual((self.changes[0]["before"]["rating"], self.one("dining", "restaurants", place)["visits"][0]["rating"]), (4.5, None))
        self.refuse("dining.edit_visit", "到访日期", id=visit, date=None)
        self.do("dining.edit_restaurant", id=place, status="closed", cuisine=None)
        self.assertEqual((self.one("dining", "restaurants", place)["status"], self.one("dining", "restaurants", place)["cuisine"]), ("closed", None))
        self.refuse("dining.edit_restaurant", "状态", id=place, status=None)
        self.do("dining.delete_visit", id=visit)
        self.assertEqual(self.changes[0]["label"], f"灯贝面房 · {day(-1)}")
        self.do("dining.delete_restaurant", id=place)
        self.assertEqual(len(self.changes[0]["before"]["visits"]), 1)
        self.assertEqual(self.sql("SELECT count(*) FROM visits WHERE restaurant_id = ?", place), [(0,)])

    def test_travel(self):
        trip = self.do("travel.add_trip", title="折云港周末", start_date=day(-3), end_date=day(2))
        stop = self.do("travel.add_stop", trip_id=trip, city="折云港", country_code="xz", arrive=day(-3), depart=day(-1))
        self.do("travel.add_stop", trip_id=trip, city="灯贝镇", country_code="XZ")
        self.assertEqual(self.one("travel", "trips", trip)["stops"][0],
                         {"id": stop, "city": "折云港", "country_code": "XZ", "arrive": day(-3), "depart": day(-1)})
        cities = "SELECT count(*) FROM visited_cities"
        self.assertEqual(self.sql(cities), [(2,)])
        for name in ("Hong Kong", "hong  kong", "HONG KONG"):
            self.do("travel.add_stop", trip_id=trip, city=name, country_code="HK")
        self.assertEqual(self.sql("SELECT count(*) FROM cities WHERE country_iso2 = 'HK'"), [(1,)])
        for added in [x["id"] for x in self.one("travel", "trips", trip)["stops"] if x["country_code"] == "HK"]:
            self.do("travel.delete_stop", id=added)
        self.refuse("travel.add_stop", "离开日期", trip_id=trip, city="x", country_code="XZ", arrive=day(1), depart=day(0))
        self.refuse("travel.add_stop", "代码", trip_id=trip, city="x", country_code="X1")
        self.refuse("travel.edit_trip", "不能早于", id=trip, end_date=day(-4))
        self.refuse("travel.edit_trip", "不能早于", id=trip, start_date=day(3))
        self.refuse("travel.edit_trip", "出发日期", id=trip, start_date=None)
        self.do("travel.edit_trip", id=trip, start_date=day(1), purpose="work", notes="虚构备注")
        self.assertEqual(self.sql(cities), [(1,)])  # The stop without a date now lies ahead.
        self.refuse("travel.edit_trip", "目的", id=trip, purpose=None)
        self.assertEqual(self.one("travel", "trips", trip)["purpose"], "work")
        self.do("travel.delete_stop", id=stop)
        self.assertEqual(self.sql(cities), [(0,)])
        self.do("travel.delete_trip", id=trip)
        self.assertEqual((self.modules["travel"]["trips"], self.sql("SELECT count(*) FROM trip_stops")), ([], [(0,)]))

    def occurrence(self, identifier, offset):
        plan = next(entry for entry in self.modules["remind"]["days"] if entry["date"] == day(offset))
        return next((item for item in plan["items"] if item["id"] == identifier), None)

    def test_remind(self):
        daily = self.do("remind.add_reminder", title="画一片叶子", repeat="daily", date=day(-5), time="18:30")
        self.assertEqual([entry["date"] for entry in self.modules["remind"]["days"]], [day(offset) for offset in range(-1, 13)])
        self.assertEqual([self.occurrence(daily, offset)["state"] for offset in (-1, 0, 1)], ["missed", "today", "later"])
        self.do("remind.set_done", id=daily, date=day(-1), done=True)
        self.do("remind.set_done", id=daily, date=day(0), done=True)
        self.assertEqual([self.occurrence(daily, offset)["state"] for offset in (-1, 0)], ["done", "done"])
        self.do("remind.set_done", id=daily, date=day(0), done=False)
        self.assertTrue(self.changes[0]["before"]["done"])
        self.assertEqual(self.occurrence(daily, 0)["state"], "today")
        self.refuse("remind.set_done", "还没到", id=daily, date=day(1), done=True)
        self.refuse("remind.set_done", "没有这个提醒", id=daily, date=day(-6), done=True)

        weekday = TODAY.weekday()
        weekly = self.do("remind.add_reminder", title="浇水", repeat="weekly", date=day(-7), weekdays=[weekday], end_date=day(9))
        self.assertEqual(self.one("remind", "reminders", weekly)["weekdays"], [weekday])
        self.assertTrue(self.occurrence(weekly, 0) and self.occurrence(weekly, 7) and not self.occurrence(weekly, 1))
        self.do("remind.edit_reminder", id=weekly, weekdays=[(weekday + 1) % 7], end_date=None)
        self.assertTrue(self.occurrence(weekly, 1) and self.occurrence(weekly, 8) and not self.occurrence(weekly, 0))
        self.refuse("remind.edit_reminder", "至少要选一天", id=weekly, weekdays=[])
        self.refuse("remind.edit_reminder", "不能早于", id=weekly, end_date=day(-8))
        self.refuse("remind.edit_reminder", "每周", id=daily, weekdays=[1])
        self.refuse("remind.add_reminder", "星期几", title="x", repeat="weekly", date=day(0))
        self.refuse("remind.add_reminder", "每周", title="x", repeat="daily", date=day(0), weekdays=[1])
        self.refuse("remind.add_reminder", "2000", title="x", repeat="daily", date="0001-01-01")

        once = self.do("remind.add_reminder", title="寄明信片", repeat="once", date=day(-20), note="虚构备注")
        self.do("remind.set_done", id=once, date=day(-20), done=True)
        self.assertTrue(self.one("remind", "reminders", once)["done"])
        self.do("remind.edit_reminder", id=once, date=day(3), time="09:15")
        found = self.one("remind", "reminders", once)
        self.assertEqual((found["done"], found["date"], found["time"], found["repeat"]), (False, day(3), "09:15", "once"))
        self.assertEqual(self.occurrence(once, 3)["time"], "09:15")
        self.refuse("remind.set_done", "还没到", id=once, date=day(3), done=True)
        self.refuse("remind.edit_reminder", "最后一天", id=once, end_date=day(9))

        # A single reminder from before yesterday stays visible until it is done.
        late = [self.do("remind.add_reminder", title=title, repeat="once", date=day(offset), time=time)
                for title, offset, time in (("昨天", -1, None), ("寄信", -2, "08:00"), ("还书", -40, None))]
        self.assertEqual(self.modules["remind"]["overdue"], [
            {"id": late[2], "title": "还书", "date": day(-40), "time": None, "state": "missed"},
            {"id": late[1], "title": "寄信", "date": day(-2), "time": "08:00", "state": "missed"}])
        self.do("remind.set_done", id=late[2], date=day(-40), done=True)
        self.assertEqual([item["id"] for item in self.modules["remind"]["overdue"]], [late[1]])
        self.do("remind.set_done", id=late[2], date=day(-40), done=False)
        self.assertEqual(len(self.modules["remind"]["overdue"]), 2)
        for number in late:
            self.do("remind.delete_reminder", id=number)
        self.assertEqual((self.modules["remind"]["overdue"], self.changes[0]["label"]), ([], f"还书 · {day(-40)}"))

        # A moved occurrence keeps its own date as the key. Patterns the app cannot write are named 'other'.
        self.sql("INSERT INTO remind_moves VALUES (?, ?, ?, 'x')", daily, day(-3), day(0))
        self.sql("INSERT INTO remind_events (item_id, occ_date, status, at) VALUES (?, ?, 'cancelled', 'x')", daily, day(2))
        self.sql("UPDATE remind_items SET every_days = 3 WHERE id = ?", weekly)
        self.do("remind.set_done", id=daily, date=day(-3), done=True)
        self.assertIn(day(-3), [item["date"] for item in self.modules["remind"]["days"][1]["items"] if item["state"] == "done"])
        self.assertEqual(self.occurrence(daily, 2)["state"], "cancelled")
        self.assertEqual(self.one("remind", "reminders", weekly)["repeat"], "other")
        self.refuse("remind.edit_reminder", "不能在手机上", id=weekly, date=day(0))
        self.do("remind.edit_reminder", id=weekly, title="浇花")
        self.sql("UPDATE remind_items SET archived = 1 WHERE id = ?", weekly)
        self.do("remind.delete_reminder", id=daily)
        self.assertEqual([item["id"] for item in self.modules["remind"]["reminders"]], [once])
        self.assertEqual(self.sql("SELECT count(*) FROM remind_events"), [(0,)])

    def test_moving_skipping_and_pausing(self):
        daily = self.do("remind.add_reminder", title="画一片叶子", repeat="daily", date=day(-5), time="18:30")
        item = lambda: self.one("remind", "reminders", daily)
        keys = lambda offset: [(entry["date"], entry["state"]) for entry in self.modules["remind"]["days"][offset + 1]["items"]]
        self.do("remind.move_day", id=daily, date=day(1), to=day(3))
        self.assertEqual((keys(1), sorted(keys(3))), ([], [(day(1), "later"), (day(3), "later")]))
        self.do("remind.move_day", id=daily, date=day(1), to=day(1))
        self.assertEqual((keys(1), keys(3)), ([(day(1), "later")], [(day(3), "later")]))
        self.refuse("remind.move_day", "今天或以后", id=daily, date=day(0), to=day(-1))
        self.refuse("remind.move_day", "没有这个提醒", id=daily, date=day(-9), to=day(2))
        self.do("remind.skip_day", id=daily, date=day(2), skip=True)
        self.assertEqual(keys(2), [(day(2), "cancelled")])
        self.refuse("remind.move_day", "已经完成或跳过", id=daily, date=day(2), to=day(4))
        self.do("remind.skip_day", id=daily, date=day(2), skip=False)
        self.assertEqual(keys(2), [(day(2), "later")])
        self.do("remind.set_done", id=daily, date=day(-1), done=True)
        self.refuse("remind.skip_day", "标记完成", id=daily, date=day(-1), skip=True)
        self.refuse("remind.skip_day", "没有这个提醒", id=daily, date=day(-9), skip=True)
        self.assertIsNone(item()["paused"])
        for _ in range(2):
            self.do("remind.pause", id=daily, paused=True)
        self.assertEqual((item()["paused"], keys(-1), keys(0), keys(5)), (day(0), [(day(-1), "done")], [], []))
        self.assertEqual(self.sql("SELECT count(*) FROM remind_pauses"), [(1,)])
        self.do("remind.pause", id=daily, paused=False)
        self.assertEqual((item()["paused"], keys(0), self.sql("SELECT count(*) FROM remind_pauses")), (None, [(day(0), "today")], [(0,)]))
        self.sql("INSERT INTO remind_pauses (item_id, paused_on, at) VALUES (?, ?, 'x')", daily, day(-3))
        self.do("remind.pause", id=daily, paused=False)
        self.assertEqual(self.sql("SELECT paused_on, resumed_on FROM remind_pauses"), [(day(-3), day(0))])

        once = self.do("remind.add_reminder", title="寄明信片", repeat="once", date=day(-4))
        self.refuse("remind.skip_day", "一次性", id=once, date=day(-4), skip=True)
        self.refuse("remind.pause", "重复", id=once, paused=True)
        self.refuse("remind.move_day", "没有这个提醒", id=once, date=day(0), to=day(1))
        self.do("remind.move_day", id=once, date=day(-4), to=day(1))
        self.assertEqual((self.one("remind", "reminders", once)["date"], self.modules["remind"]["overdue"]), (day(1), []))
        self.assertEqual(self.changes[0]["before"]["date"], day(-4))

        for _ in range(2):
            self.do("remind.set_busy", date=day(2), busy=True)
        self.assertEqual(self.modules["remind"]["busy"], [day(2)])
        self.do("remind.set_busy", date=day(2), busy=False)
        self.assertEqual(self.modules["remind"]["busy"], [])

    def test_every_few_days(self):
        self.refuse("remind.add_reminder", "每几天一次", title="浇水", repeat="interval", date=day(0))
        self.refuse("remind.add_reminder", "每隔几天", title="浇水", repeat="daily", date=day(0), every_days=3)
        number = self.do("remind.add_reminder", title="浇水", repeat="interval", date=day(0), every_days=3)
        days = lambda: [offset for offset in range(13) if self.occurrence(number, offset)]
        found = self.one("remind", "reminders", number)
        self.assertEqual((found["repeat"], found["every_days"], days()), ("interval", 3, [0, 3, 6, 9, 12]))
        self.do("remind.edit_reminder", id=number, every_days=5)
        self.assertEqual(days(), [0, 5, 10])
        self.refuse("remind.edit_reminder", "每几天一次", id=number, every_days=None)
        self.refuse("remind.edit_reminder", "每几天一次", id=number, every_days=1)
        daily = self.do("remind.add_reminder", title="散步", repeat="daily", date=day(0))
        self.assertIsNone(self.one("remind", "reminders", daily)["every_days"])
        self.refuse("remind.edit_reminder", "每隔几天", id=daily, every_days=3)

    def test_countdowns_topics_and_hours(self):
        goal = self.do("remind.add_goal", title="纸船证书考试", exam_date=day(30), target_hours=40)
        later = self.do("remind.add_goal", title="还没定日子")
        first = self.do("remind.add_topic", goal_id=goal, name="折法")
        second = self.do("remind.add_topic", goal_id=goal, name="纸张", pct=20)
        self.do("remind.edit_topic", id=first, pct=60)
        self.refuse("remind.edit_topic", "进度", id=first, pct=101)
        self.refuse("remind.edit_topic", "进度", id=first, pct=None)
        study = self.do("remind.add_reminder", title="练折纸", repeat="daily", date=day(-3), goal_id=goal)
        self.do("remind.set_done", id=study, date=day(-1), done=True, hours=1.5)
        self.do("remind.set_done", id=study, date=day(0), done=True, hours=2)
        self.do("remind.set_done", id=study, date=day(0), done=True, hours=1)
        self.refuse("remind.set_done", "时长", id=study, date=day(0), done=False, hours=1)
        found = self.one("remind", "goals", goal)
        self.assertEqual((found["hours"], found["target_hours"], found["exam_date"]), (2.5, 40, day(30)))
        self.assertEqual(found["topics"], [{"id": first, "name": "折法", "pct": 60}, {"id": second, "name": "纸张", "pct": 20}])
        self.assertEqual([entry["id"] for entry in self.modules["remind"]["goals"]], [goal, later])
        self.do("remind.edit_goal", id=goal, exam_date=None, note="虚构备注")
        self.refuse("remind.edit_goal", "考试或目标", id=goal, title=None)
        self.do("remind.delete_topic", id=second)
        self.assertEqual(self.changes[0]["label"], "纸张")
        self.do("remind.delete_goal", id=goal)
        self.assertIsNone(self.one("remind", "reminders", study)["goal_id"])
        self.assertEqual(self.sql("SELECT count(*) FROM remind_topics"), [(0,)])
        self.refuse("remind.add_topic", "已不存在", 404, goal_id=goal, name="x")

    def test_the_details_that_had_no_page(self):
        rack = self.do("cellar.add_location", name="纸月酒架")
        wine = {"name": "潮汐红", "location_id": rack}
        bottle = self.do("cellar.add_bottle", **wine, qty=2, drink_window="2025-2030", pairing="烤南瓜")
        self.do("cellar.change_qty", id=bottle, delta=-1)
        found = self.one("cellar", "bottles", bottle)
        self.assertEqual((found["drink_window"], found["pairing"], found["scores"]), ("2025-2030", "烤南瓜", None))
        self.do("cellar.add_bottle", **wine, qty=1, scores="虚构 91")
        self.assertEqual(self.one("cellar", "bottles", bottle)["scores"], "虚构 91")
        self.refuse("cellar.add_bottle", "说明不同", **wine, qty=1, drink_window="2040")
        self.assertEqual([(line["delta"], line["reason"], line["bottle_id"]) for line in self.modules["cellar"]["log"]],
                         [(1, "add", bottle), (-1, "consume", bottle), (2, "add", bottle)])

        self.refuse("dining.add_restaurant", "预约链接", name="折云小馆", booking_url="javascript:alert(1)")
        place = self.do("dining.add_restaurant", name="折云小馆", price_band="$$", booking_platform="电话", booking_url="https://folded.example/book",
                        booking_lead_note="提前两周")
        self.sql("INSERT INTO guide_awards (restaurant_id, guide, value, year) VALUES (?, '虚构指南', '推荐', 2026)", place)
        visit = self.do("dining.add_visit", restaurant_id=place, date=day(-1), pax=4, occasion="生日", revisit="yes")
        self.refuse("dining.edit_visit", "还想再去", id=visit, revisit="always")
        self.do("dining.edit_visit", id=visit, revisit="maybe")
        found = self.one("dining", "restaurants", place)
        self.assertEqual((found["booking_url"], found["booking_lead_note"], found["awards"]),
                         ("https://folded.example/book", "提前两周", [{"guide": "虚构指南", "value": "推荐", "year": 2026}]))
        self.assertEqual([found["visits"][0][key] for key in ("pax", "occasion", "revisit")], [4, "生日", "maybe"])

        trip = self.do("travel.add_trip", title="看纸船", start_date=day(-9), end_date=day(-7))
        wish = self.do("travel.add_wish", title="灯贝看海", kind="city", best_months=[12, 1, 11], priority="1")
        plain = self.do("travel.add_wish", title="学划船", kind="experience")
        self.refuse("travel.add_wish", "最佳月份", title="x", kind="city", best_months=[13])
        self.refuse("travel.edit_wish", "有多想去", id=wish, priority=None)
        found = self.one("travel", "wishes", wish)
        self.assertEqual((found["best_months"], found["priority"], self.one("travel", "wishes", plain)["priority"]), ([1, 11, 12], 1, 2))
        self.do("travel.edit_wish", id=wish, best_months=None, done_trip_id=trip)
        found = self.modules["travel"]["wishes"][-1]
        self.assertEqual((found["id"], found["best_months"], found["done_trip"]), (wish, [], "看纸船"))
        self.do("travel.delete_trip", id=trip)
        self.assertIsNone(self.one("travel", "wishes", wish)["done_trip_id"])
        self.do("travel.delete_wish", id=wish)

        card = self.do("cards.add_card", name="云帆练习卡", due_day=TODAY.day)
        due = self.modules["cards"]["cards"][0]["due_date"]
        self.do("cards.set_paid", id=card, due_date=due, paid=True)
        self.assertIsNone(self.modules["cards"]["payments"][0]["amount_hkd"])
        self.do("cards.set_paid", id=card, due_date=due, paid=True, amount_hkd=1280.5)
        self.assertEqual([entry["amount_hkd"] for entry in self.modules["cards"]["payments"]], [1280.5])
        self.do("cards.set_paid", id=card, due_date=due, paid=True)
        self.assertEqual(self.modules["cards"]["payments"][0]["amount_hkd"], 1280.5)
        self.refuse("cards.set_paid", "还款金额", id=card, due_date=due, paid=False, amount_hkd=1)
        self.assertEqual(self.send("GET", "/snapshot").json()["snapshot"]["level"], 5)

    def test_a_restaurant_has_a_type_and_what_michelin_says(self):
        def place():
            return next(one for one in self.modules["dining"]["restaurants"] if one["name"] == "两轮月亮")

        self.do("dining.add_restaurant", name="两轮月亮", cuisine="季节菜", kind="正餐", michelin="2")
        self.assertEqual((place()["kind"], place()["michelin"]), ("正餐", "2"))
        self.do("dining.edit_restaurant", id=place()["id"], michelin="bib")
        self.assertEqual((place()["kind"], place()["michelin"], len(place()["awards"])), ("正餐", "bib", 1))
        self.do("dining.edit_restaurant", id=place()["id"], cuisine="粤菜")
        self.assertEqual(place()["michelin"], "bib")
        self.do("dining.edit_restaurant", id=place()["id"], michelin=None, kind=None)
        self.assertEqual((place()["kind"], place()["michelin"], place()["awards"]), (None, None, []))

    def test_a_restaurant_has_a_city(self):
        def city(name):
            return next(one["city"] for one in self.modules["dining"]["restaurants"] if one["name"] == name)

        self.do("dining.add_restaurant", name="一号馆", city="hong kong")
        self.assertEqual(city("一号馆"), "香港")
        self.do("dining.add_restaurant", name="二号馆", city=" Quill  haven ")
        self.assertEqual(city("二号馆"), "Quill haven")
        self.do("dining.add_restaurant", name="三号馆", city="quill haven")
        self.assertEqual(city("三号馆"), "Quill haven")
        number = next(one["id"] for one in self.modules["dining"]["restaurants"] if one["name"] == "一号馆")
        self.do("dining.edit_restaurant", id=number, cuisine="粤菜")
        self.assertEqual(city("一号馆"), "香港")
        self.do("dining.edit_restaurant", id=number, city="灯贝镇")
        self.assertEqual(city("一号馆"), "灯贝镇")
        self.do("dining.edit_restaurant", id=number, city=None)
        self.assertIsNone(city("一号馆"))
        # A trip that wrote the city first decides how it is spelled.
        self.do("travel.add_trip", title="虚构周末", start_date=day(3), end_date=day(4), purpose="leisure")
        trip = next(one["id"] for one in self.modules["travel"]["trips"] if one["title"] == "虚构周末")
        self.do("travel.add_stop", trip_id=trip, city="Lantern Bay", country_code="XZ")
        self.do("dining.add_restaurant", name="四号馆", city="lantern bay")
        self.assertEqual(city("四号馆"), "Lantern Bay")

    def test_michelin_is_read_in_the_ways_people_write_it(self):
        for value, wanted in (("3 stars", "3"), ("★★", "2"), ("一星", "1"), ("Bib Gourmand", "bib"), ("必比登推介", "bib"),
                              ("入选", "selected"), (None, "selected"), ("Plate 2019", "selected")):
            awards = [{"guide": "Repsol", "value": "3"}, {"guide": "米其林", "value": value}]
            self.assertEqual(michelin_of(awards), wanted, value)
        self.assertIsNone(michelin_of([{"guide": "黑珍珠", "value": "3"}]))

    def test_the_calendar_reaches_a_year_each_way(self):
        ahead, far = day(100), day(370)
        self.do("remind.add_reminder", title="一百天后寄明信片", repeat="once", date=ahead, time="09:00")
        daily = self.do("remind.add_reminder", title="画一片叶子", repeat="daily", date=day(-60))
        self.do("remind.set_done", id=daily, date=day(-50), done=True)
        answer = self.send("GET", f"/plan?first={ahead}&days=7").json()
        self.assertEqual([entry["date"] for entry in answer["days"]], [day(100 + offset) for offset in range(7)])
        self.assertEqual([item["title"] for item in answer["days"][0]["items"]], ["一百天后寄明信片", "画一片叶子"])
        past = self.send("GET", f"/plan?first={day(-51)}&days=2").json()["days"]
        self.assertEqual([entry["items"][0]["state"] for entry in past], ["missed", "done"])
        self.assertEqual(len(self.send("GET", f"/plan?first={far}&days=42").json()["days"]), 42)
        for query in ("", "?first=soon&days=7", f"?first={day(0)}&days=0", f"?first={day(0)}&days=43", f"?first={day(401)}&days=7", "?first=0001-01-01&days=7"):
            self.assertEqual(self.send("GET", "/plan" + query).status_code, 400, query)
        self.assertEqual(self.web.get(API + f"/plan?first={ahead}&days=7").status_code, 401)

    def test_the_closet_of_a_trip_and_what_the_owner_packs(self):
        coat = self.do("wardrobe.add_garment", name="滑雪外套", category="outer", qty=1, status="ready")
        trip = self.do("travel.add_trip", title="日本滑雪", start_date=day(20), end_date=day(24), purpose="leisure")
        advice = self.send("GET", "/advice").json()["advice"]
        self.assertEqual([(item["kind"], item["module"], item["trip_id"]) for item in advice], [("trip", "wardrobe", trip)])
        closet = self.send("GET", f"/trips/{trip}/closet").json()["closet"]
        self.assertEqual((closet["activity"], [(thing["id"], thing["said"]) for thing in closet["things"]]), ("滑雪", [(coat, None)]))
        thing = closet["things"][0]["thing_id"]
        for things in (None, "x", [True], ["1"]):
            self.assertEqual(self.send("POST", f"/trips/{trip}/closet", {"things": things}).status_code, 400)
        self.assertEqual(self.send("POST", f"/trips/{trip}/closet", {"things": [999]}).status_code, 404)
        self.assertEqual(self.send("GET", "/trips/999/closet").status_code, 404)
        self.assertEqual(self.send("POST", f"/trips/{trip}/closet", {"things": [thing]}).status_code, 200)
        self.assertEqual(self.send("GET", f"/trips/{trip}/closet").json()["closet"]["things"][0]["said"], "packed")
        self.assertEqual(self.send("GET", "/advice").json()["advice"], [])
        self.assertEqual(self.send("POST", f"/trips/{trip}/closet", {"things": [], "left": ["1"]}).status_code, 400)
        self.assertEqual(self.send("POST", f"/trips/{trip}/closet", {"things": [], "left": [thing]}).status_code, 200)
        self.assertNotEqual(self.send("GET", f"/trips/{trip}/closet").json()["closet"]["things"][0]["said"], "packed")
        self.assertEqual(self.web.get(API + "/advice").status_code, 401)
        self.send("POST", f"/trips/{trip}/closet", {"things": [thing]})
        self.sql("UPDATE links SET rel = 'used' WHERE rel = 'packed'")  # Said by the owner after the trip.
        for body in ({"things": [thing]}, {"things": [], "left": [thing]}):
            self.assertEqual(self.send("POST", f"/trips/{trip}/closet", body).status_code, 200)
            self.assertEqual(self.send("GET", f"/trips/{trip}/closet").json()["closet"]["things"][0]["said"], "used")

    def test_a_training_number_is_never_used_again(self):
        for name, args in (("workout", {"date": day(0), "sets": "squat: 60x8"}), ("plan", {"name": "甲", "days": "# A\nsquat 3x5"})):
            first = self.do(f"training.add_{name}", **args)
            self.propose({"client_id": name, "module": "training", "action": f"delete_{name}", "args": {"id": first}})
            self.do(f"training.delete_{name}", id=first)
            second = self.do(f"training.add_{name}", **args)
            self.assertNotEqual(first, second)
            waiting = next(item["id"] for item in self.inbox["open"] if item["action"] == f"delete_{name}")
            self.assertEqual(self.send("POST", f"/inbox/{waiting}/confirm", {"args": {"id": first}}).status_code, 404)
        first = self.do("training.set_weight", date=day(0), weight_kg=70.4)
        self.do("training.set_weight", date=day(0), weight_kg=50)
        self.assertEqual(json.loads(self.sql("SELECT before FROM phone_changes ORDER BY id DESC LIMIT 1")[0][0])["weight_kg"], 70.4)
        self.do("training.delete_weight", id=first)
        self.assertNotEqual(self.do("training.set_weight", date=day(0), weight_kg=70), first)

    def test_a_deleted_garment_leaves_its_days_in_the_history(self):
        shirt = self.do("wardrobe.add_garment", name="云纹白衬衫", category="top", qty=1)
        self.do("wardrobe.wear", id=shirt, date=day(-3), worn=True)
        self.do("wardrobe.delete_garment", id=shirt)
        self.assertEqual(json.loads(self.sql("SELECT before FROM phone_changes ORDER BY id DESC LIMIT 1")[0][0])["worn_days"], [day(-3)])

    def test_huge_numbers_and_far_years_are_refused(self):
        self.do("cards.add_card", name="虚构卡", due_day=5)
        self.refuse("travel.add_trip", "结束", title="很久", start_date=day(3), end_date="9999-12-31", purpose="leisure")
        self.refuse("cellar.add_location", "", name=int("9" * 400))
        for huge in (10**19, int("9" * 400)):
            self.assertEqual(self.propose({"module": "training", "action": "delete_workout", "args": {"id": huge}}).status_code, 400)
        self.refuse("training.add_workout", "", date=day(0), sets="squat: 100x5\nrun: 0min")
        self.web_login()
        self.assertEqual(self.form("/travel", "/travel/trips", title="很久", start_date=day(3), end_date="9999-12-31").status_code, 400)
        self.sql("INSERT INTO trips (title, start_date, end_date, purpose, created_at) VALUES ('旧的', ?, '9999-12-31', 'leisure', '')", day(3))
        for path in ("/", "/pending", "/wardrobe", "/travel"):
            self.assertEqual(self.web.get(path).status_code, 200, path)

    def test_what_was_worn(self):
        shirt = self.do("wardrobe.add_garment", name="云纹白衬衫", category="top", qty=1)
        coat = self.do("wardrobe.add_garment", name="折云薄外套", category="outer", qty=1)
        for garment, when in ((shirt, day(-1)), (shirt, day(0)), (coat, day(0)), (coat, day(0))):
            self.do("wardrobe.wear", id=garment, date=when, worn=True)
        self.assertEqual(self.modules["wardrobe"]["worn"], [{"date": day(0), "ids": [shirt, coat]}, {"date": day(-1), "ids": [shirt]}])
        found = self.one("wardrobe", "garments", shirt)
        self.assertEqual((found["times"], found["last_worn"]), (2, day(0)))
        self.do("wardrobe.wear", id=shirt, date=day(0), worn=False)
        self.assertEqual(self.one("wardrobe", "garments", shirt)["last_worn"], day(-1))
        self.refuse("wardrobe.wear", "哪一天", id=shirt, date=day(1), worn=True)
        self.refuse("wardrobe.wear", "已不存在", 404, id=99, date=day(0), worn=True)

    def test_training(self):
        own = self.do("training.add_exercise", name="纸船划臂", muscle="back", measure="reps")
        days = f"# 推 | thu mon\nbench_press 3x8-12 rest 90\n# 拉 | tue\nown-{own} 3x10"
        first = self.do("training.add_plan", name="三天", days=days, active=True)
        self.assertEqual(self.modules["training"]["plans"][0]["days"], days.replace("thu mon", "mon thu"))
        second = self.do("training.add_plan", name="两天", days="# A\nsquat 5x5")
        self.assertEqual([(plan["id"], plan["active"]) for plan in self.modules["training"]["plans"]], [(first, True), (second, False)])
        self.do("training.edit_plan", id=second, active=True)  # One plan is followed at a time.
        self.assertEqual([(plan["id"], plan["active"]) for plan in self.modules["training"]["plans"]], [(second, True), (first, False)])
        self.refuse("training.edit_plan", "每天练什么", id=second, days="# A\nsquat lots")
        self.refuse("training.edit_plan", "已不存在", id=second, days="# A\nown-99 3x5")

        done = self.do("training.add_workout", date=day(0), name="拉", plan_id=first, sets=f"own-{own}: 10@2 9\nbench_press: w20x8 40x8", minutes=40, feeling="right")
        self.assertEqual(self.changes[0]["module"], "training")
        self.refuse("training.add_workout", "每组记录", date=day(0), sets="bench_press: heavy")
        self.refuse("training.add_workout", "已不存在", date=day(0), sets="own-99: 5")
        self.refuse("training.add_workout", "日期", date=day(1), sets="squat: 60x5")
        self.do("training.edit_workout", id=done, sets=f"own-{own}: 10@2 10")
        self.assertEqual(self.changes[0]["before"]["minutes"], 40)
        self.refuse("training.delete_exercise", "还有", id=own)
        self.web_login()
        page = self.web.get("/training").text
        for words in ("两天", "纸船划臂", "10 次、10 次", "40 分钟", "ACSM"):
            self.assertIn(words, page)

        self.do("training.delete_plan", id=first)
        self.assertIsNone(self.one("training", "workouts", done)["plan_id"])
        self.do("training.delete_workout", id=done)
        self.do("training.delete_exercise", id=own)
        self.assertGreater(self.do("training.add_exercise", name="另一个动作", muscle="core", measure="time"), own)

        weight = self.do("training.set_weight", date=day(-1), weight_kg=70.4)
        self.assertEqual(self.do("training.set_weight", date=day(-1), weight_kg=70.2), weight)
        self.assertEqual(self.modules["training"]["weights"], [{"id": weight, "date": day(-1), "weight_kg": 70.2}])
        self.do("training.delete_weight", id=weight)
        self.assertEqual(self.sql("SELECT count(*) FROM links")[0][0], 0)  # Health is never linked.

    def test_cards(self):
        due = TODAY + timedelta(days=2)
        card = self.do("cards.add_card", name="云帆练习卡", due_day=due.day, last4="7391", bank="纸月银行", remind_days=5)
        found = self.one("cards", "cards", card)
        self.assertEqual((found["due_date"], found["days"], found["state"], found["last4"]), (due.isoformat(), 2, "soon", "7391"))
        self.refuse("cards.set_paid", due.isoformat(), id=card, due_date=day(1), paid=True)
        self.do("cards.set_paid", id=card, due_date=due.isoformat(), paid=True)
        self.assertGreater(self.one("cards", "cards", card)["due_date"], due.isoformat())
        self.assertEqual(self.modules["cards"]["payments"][0]["card_name"], "云帆练习卡")
        self.do("cards.set_paid", id=card, due_date=due.isoformat(), paid=False)
        self.assertEqual((self.modules["cards"]["payments"], self.changes[0]["before"]["paid"]), ([], True))
        for bad in ({"name": "4111 1111 1111 1111"}, {"notes": "卡号 4111-1111-1111-1111"}, {"last4": "4111111111111111"}):
            self.refuse("cards.edit_card", "完整卡号", id=card, **bad)
        self.refuse("cards.edit_card", "尾号", id=card, last4="73911")
        self.refuse("cards.edit_card", "还款日", id=card, due_day=None)
        self.do("cards.edit_card", id=card, bank=None, statement_day=3)
        found = self.one("cards", "cards", card)
        self.assertEqual((found["remind_days"], found["bank"], found["statement_day"]), (5, None, 3))
        self.refuse("cards.edit_card", "提前几天显示在总览", id=card, remind_days=None, notes="虚构备注")
        self.do("cards.delete_card", id=card)
        self.assertEqual(self.modules["cards"], {"cards": [], "payments": []})

    def test_moving_the_due_day_keeps_paid_months_paid(self):
        card = self.do("cards.add_card", name="苇岸练习卡", due_day=5)
        self.sql("UPDATE cards SET created_at = '2020-01-01T00:00:00+00:00'")
        for back in range(1, 14):
            month = TODAY.replace(day=1)
            for _ in range(back):
                month = (month - timedelta(days=1)).replace(day=1)
            self.sql("INSERT INTO card_payments (card_id, due_date, paid_at) VALUES (?, ?, 'x')", card, month.replace(day=5).isoformat())
        self.do("cards.edit_card", id=card, due_day=31)
        self.assertGreaterEqual(self.one("cards", "cards", card)["due_date"], TODAY.isoformat())

    def test_signals_and_news(self):
        self.assertEqual(self.do("signals.record_day", date=day(0), exposure=1, close="1,234.5"), day(0))
        self.sql("UPDATE signal_days SET flip_level = 90")
        self.do("signals.record_day", date=day(0), exposure="0", sma200=99)
        self.assertEqual(self.modules["signals"]["days"], [{"date": day(0), "exposure": 0, "close": 1234.5, "sma200": 99, "flip_level": 90}])
        self.do("signals.record_day", date=day(0), exposure="1", close=None)
        self.assertEqual(self.modules["signals"]["days"], [{"date": day(0), "exposure": 1, "close": None, "sma200": 99, "flip_level": 90}])
        self.assertEqual(self.changes[0]["args"], {"date": day(0), "exposure": "1", "close": None})
        self.refuse("signals.record_day", "状态", date=day(0), exposure=None)
        self.assertEqual(self.changes[0]["before"]["close"], 1234.5)
        self.do("signals.record_day", date=day(0), exposure="1", flip_level=88)
        self.assertEqual(self.modules["signals"]["days"][0]["flip_level"], 88)
        self.refuse("signals.record_day", "日期", date=day(1), exposure="1")
        self.do("signals.delete_day", date=day(0))
        self.refuse("signals.delete_day", "已不存在", 404, date=day(0))

        note = self.do("news.add_note", title="纸船展", summary="第一段\n\n第二段")
        self.assertEqual((self.modules["news"]["items"][0]["summary"], self.modules["news"]["items"][0]["local"]), ("第一段\n\n第二段", True))
        self.do("news.edit_note", id=note, title="纸船展的想法")
        self.assertEqual(self.modules["news"]["items"][0]["summary"], "第一段\n\n第二段")
        self.refuse("news.edit_note", "正文", id=note, summary=None)
        self.sql("UPDATE news_items SET source_id = 'feed'")
        self.sql("INSERT INTO news_item_keys VALUES ('feed', ?)", note)
        self.refuse("news.edit_note", "不能改", id=note, title="x")
        self.do("news.delete_item", id=note)
        self.assertEqual(self.modules["news"]["items"], [])

    def test_every_action_in_the_catalog_has_a_handler(self):
        self.assertEqual({f"{module}.{action}" for module, action in checks.ACTIONS}, set(actions.HANDLERS))


class CheckTests(unittest.TestCase):
    """The catalog's rules, checked without trusting the phone."""

    def test_every_refusal_is_written_in_both_languages(self):
        app, found = Path(accounts.__file__).parent, 0
        for path in (app / "accounts.py", *(app / "modules" / "phone").glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                name = isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", None))
                if name not in {"Refused", "app_error"}:
                    continue
                chinese, english = node.args[name == "app_error":][:2]
                if isinstance(chinese, ast.Call):  # str(refusal), refusal.english
                    self.assertEqual(ast.unparse(english), "refusal.english")
                    continue
                with self.subTest(file=path.name, line=node.lineno):
                    self.assertRegex(ast.unparse(chinese), CHINESE)
                    self.assertIsInstance(english, (ast.Constant, ast.JoinedStr))
                    self.assertRegex(ast.unparse(english), r"[A-Z].*\.['\"]$")
                    self.assertNotRegex(ast.unparse(english), CHINESE)
                    found += 1
        self.assertGreater(found, 40)
        for spec in checks.ACTIONS.values():
            for field in spec["fields"]:
                self.assertNotRegex(field["label"]["en"], CHINESE)

    def value(self, value, **field):
        found = checks._value({"key": "x", **field}, value, date(2026, 6, 15))
        return "BAD" if found is checks._BAD else found

    def test_every_field_type(self):
        for field, good, bad in (
            ({"type": "text", "max": 5}, {" a\u202eb\x00c ": "ab c", 12: "12", " ": None}, ["123456", True, [], "\u200b"]),
            ({"type": "longtext", "max": 9}, {"a\r\n\n\n\nb": "a\n\nb"}, ["1234567890"]),
            ({"type": "text", "digits": 4}, {"0042": "0042"}, ["42", "00421", "４２４２", "ab12"]),
            ({"type": "text", "letters": 2}, {"xz": "XZ"}, ["x", "x1", "xyz"]),
            ({"type": "integer", "min": -3, "max": 9}, {3: 3, "3": 3, 3.0: 3, "-2": -2, "": None}, [1.5, 10, -4, True, "x", "1e3", float("inf")]),
            ({"type": "number", "min": 0.5, "max": 5, "step": 0.5}, {4.5: 4.5, "4.5": 4.5}, [0.4, 4.6, 5.5, float("nan"), False]),
            ({"type": "date"}, {"2026-02-28": "2026-02-28", "2027-01-01": "2027-01-01"}, ["2026-02-30", "20260228", 20260228, "2026-2-8"]),
            ({"type": "date", "past": True}, {"2026-06-15": "2026-06-15"}, ["2026-06-16"]),
            ({"type": "time"}, {"09:05": "09:05", "23:59": "23:59"}, ["24:00", "9:05", "09:60", 905]),
            ({"type": "enum", "options": [{"value": "0"}, {"value": "1"}]}, {"1": "1", 0: "0"}, ["2", True, ["1"]]),
            ({"type": "ref", "ref": "cellar.bottle"}, {7: 7, "7": 7}, [0, -1, 2**53, 1.5, True, "x"]),
            ({"type": "ref", "ref": "signals.day"}, {"2026-01-02": "2026-01-02"}, ["x", 3]),
            ({"type": "ref", "ref": "news.item"}, {"abc": "abc"}, [3, "x" * 301]),
        ):
            for value, expected in good.items():
                with self.subTest(field=field, value=value):
                    self.assertEqual(self.value(value, **field), expected)
            for value in bad:
                with self.subTest(field=field, value=value):
                    self.assertEqual(self.value(value, **field), "BAD")
        self.assertIs(self.value(False, type="boolean"), False)
        self.assertEqual(self.value(1, type="boolean"), "BAD")
        self.assertEqual(self.value([3, 1, 3], type="weekdays"), [1, 3])
        self.assertIsNone(self.value([], type="weekdays"))
        for value in ([7], [True], [1.5], "1", 1):
            self.assertEqual(self.value(value, type="weekdays"), "BAD")

    def test_the_catalog_uses_only_types_that_are_checked(self):
        for (module, action), spec in checks.ACTIONS.items():
            for field in spec["fields"]:
                with self.subTest(action=action, field=field["key"]):
                    checks._value(field, "1", TODAY)
                    if field["type"] == "ref":
                        self.assertIn(field["ref"], snapshot.RECORDS)

    def test_whole_changes(self):
        for module, action, args, words in (
            ("cellar", "drop_tables", {}, "不认识"), ("training", "add", {}, "不认识"), (["x"], "add", {}, "不认识"),
            ("cellar", "add_location", {"name": "x", "sort": 1}, "不认识的字段"), ("cellar", "add_location", None, "不认识的字段"),
            ("cellar", "add_bottle", {"name": "x"}, "瓶数、仓位"), ("cellar", "edit_bottle", {"id": 1}, "没有要修改"),
            ("cellar", "edit_bottle", {"id": 1, "name": None}, "酒名"), ("cellar", "edit_bottle", {"id": 1, "location_id": None}, "仓位"),
            ("cellar", "edit_bottle", {"id": 1, "qty": 9}, "不认识的字段"),
        ):
            with self.subTest(action=action, args=args), self.assertRaisesRegex(checks.Refused, words):
                checks.check_args(module, action, args, TODAY)
        self.assertEqual(checks.check_args("cellar", "edit_bottle", {"id": 1, "notes": "", "grape": None}, TODAY), {"id": 1, "notes": None, "grape": None})
        self.assertEqual(checks.check_args("cellar", "add_location", {"name": "纸月"}, TODAY), {"name": "纸月"})


class OnceTests(PhoneCase):
    def setUp(self):
        super().setUp()
        self.rack = self.do("cellar.add_location", name="纸月酒架")
        self.bottle = self.do("cellar.add_bottle", name="潮汐红", qty=5, location_id=self.rack)

    def qty(self):
        return self.sql("SELECT qty FROM bottles WHERE id = ?", self.bottle)[0][0]

    def test_a_repeated_request_gets_the_first_answer(self):
        request = self.request("cellar.change_qty", {"id": self.bottle, "delta": -1}, source="ai")
        answers = [self.send("POST", "/actions", request) for _ in range(3)]
        self.assertEqual({(answer.status_code, answer.json()["id"]) for answer in answers}, {(200, self.bottle)})
        self.assertEqual((self.qty(), answers[2].json()["snapshot"]["changes"][0]["source"]), (4, "ai"))
        self.assertEqual(self.send("POST", "/actions", {**request, "args": {"id": self.bottle, "delta": -2}}).status_code, 400)
        self.assertEqual(self.qty(), 4)
        # A refused request stored nothing, so it may be corrected and sent under the same id.
        request = self.request("cellar.change_qty", {"id": self.bottle, "delta": -99})
        self.assertEqual(self.send("POST", "/actions", request).status_code, 400)
        self.assertEqual(self.send("POST", "/actions", {**request, "args": {"id": self.bottle, "delta": -1}}).status_code, 200)
        self.assertEqual(self.qty(), 3)
        for bad in ({"source": "camera"}, {"request_id": ""}, {"request_id": 3}, {"extra": 1}, {"source": ["ai"]}):
            self.assertEqual(self.send("POST", "/actions", {**request, "request_id": "new", **bad}).status_code, 400, bad)

    def test_a_crash_in_the_middle_leaves_nothing_behind(self):
        self.propose({"module": "cellar", "action": "change_qty", "args": {"id": self.bottle, "delta": 1}})
        with db.use_space(self.instance.database):
            pending.add({"id": "s1", "kind": "wine", "name": "白帆"}, "虚构扫描")
        before = self.dump()
        calls = (
            f"repo.act({self.request('cellar.change_qty', {'id': self.bottle, 'delta': -1})!r})",
            f"repo.confirm('item-1', {{'id': {self.bottle}, 'delta': 1}})",
            f"repo.confirm('scan-1', {{'name': '白帆', 'qty': 1, 'location_id': {self.rack}}})",
        )
        for call in calls:
            with self.subTest(call=call):
                # The process dies after the module's own functions have "committed", just before the change is recorded.
                code = textwrap.dedent(f"""
                    import os, sys
                    from app import db
                    from app.modules.phone import actions, repo
                    db.set_key({str(self.instance.database)!r}, {db._keys[self.instance.database.resolve()]!r})
                    for name in ("cellar.change_qty", "cellar.add_bottle"):
                        def crash(*args, work=actions.HANDLERS[name], **extra):
                            work(*args, **extra)
                            os._exit(9)
                        actions.HANDLERS[name] = crash
                    with db.use_space({str(self.instance.database)!r}):
                        {call}
                """)
                died = subprocess.run([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parents[1],
                                      capture_output=True, check=False, timeout=30)
                self.assertEqual(died.returncode, 9, died.stderr)
                self.assertEqual(self.dump(), before)
        with db.use_space(self.instance.database):
            for call in calls:
                eval(call, {"repo": phone})
        self.assertEqual(self.qty(), 5)
        self.assertEqual(self.sql("SELECT status FROM phone_inbox UNION ALL SELECT status FROM pending_items"), [("added",), ("added",)])

    def test_a_transaction_undoes_every_part_even_if_an_error_was_swallowed(self):
        with db.use_space(self.instance.database):
            with self.assertRaises(RuntimeError), db.transaction():
                travel.create_trip({"title": "x", "start_date": day(0), "end_date": day(0)})
                try:
                    with closing(db.get_connection()) as conn, conn:
                        conn.execute("INSERT INTO cellar_locations (name) VALUES ('纸月酒架')")
                except sqlite3.IntegrityError:
                    pass
            self.assertEqual(self.sql("SELECT count(*) FROM trips"), [(0,)])
            with self.assertRaises(sqlite3.OperationalError), db.transaction(read_only=True) as conn:
                conn.execute("DELETE FROM bottles")
            with closing(db.get_connection()) as conn:
                self.assertIs(type(conn), sqlite3.Connection)

    def test_suggestions_wait_until_the_owner_decides(self):
        items = [
            {"module": "cellar", "action": "add_bottle", "args": {"name": "潮汐"}, "unsure": ["name"], "source": "camera", "note": "货架", "group": "g"},
            {"module": "cellar", "action": "delete_bottle", "args": {"id": self.bottle}},
            {"module": "dining", "action": "add_visit", "args": {"restaurant_name": "灯贝面房", "rating": 99}},
        ]
        before = self.sql("SELECT * FROM bottles")
        for _ in range(2):
            answer = self.propose(*items)
            self.assertEqual((answer.status_code, answer.json()["id"]), (200, None))
        waiting = answer.json()["snapshot"]["inbox"]["open"]
        self.assertEqual([item["id"] for item in waiting], ["item-3", "item-2", "item-1"])
        self.assertEqual({key: waiting[2][key] for key in ("unsure", "source", "note", "group", "state", "decided_at", "client_id")},
                         {"unsure": ["name"], "source": "camera", "note": "货架", "group": "g", "state": "open", "decided_at": None, "client_id": "c0"})
        self.assertEqual(waiting[2]["similar"][0]["id"], self.bottle)
        self.assertEqual(self.sql("SELECT * FROM bottles"), before)

        refused = self.send("POST", "/inbox/item-1/confirm", {"args": items[0]["args"]})
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(self.sql("SELECT status FROM phone_inbox WHERE id = 1"), [("open",)])
        args = {"name": "潮汐白", "qty": 2, "location_id": self.rack}
        answers = [self.send("POST", "/inbox/item-1/confirm", {"args": args}) for _ in range(2)]
        self.assertEqual([answer.status_code for answer in answers], [200, 409])
        self.assertEqual((answers[1].json()["lifeos"], answers[1].json()["code"]), (1, "conflict"))
        fresh = answers[0].json()["snapshot"]
        self.assertEqual((fresh["inbox"]["decided"][0]["state"], fresh["inbox"]["decided"][0]["args"]), ("added", args))
        self.assertEqual((fresh["changes"][0]["source"], fresh["changes"][0]["args"]), ("camera", args))
        self.assertEqual(self.send("POST", "/inbox/item-3/settle", {"as": "matched"}).status_code, 200)
        self.assertEqual(self.send("POST", "/inbox/item-3/settle", {"as": "skipped"}).status_code, 409)
        self.assertEqual(self.send("POST", "/inbox/item-2/settle", {"as": "added"}).status_code, 400)
        for path in ("item-99", "scan-99", "item-x", "x"):
            self.assertEqual(self.send("POST", f"/inbox/{path}/confirm", {"args": {}}).status_code, 404)
        self.assertEqual(self.send("POST", "/inbox/item-2/confirm", {"args": {"id": self.bottle}}).status_code, 200)
        # A resend after the decision does not bring them back.
        self.assertEqual(self.propose(*items).json()["snapshot"]["inbox"]["open"], [])

    def test_a_suggestion_stored_from_its_card_is_not_stored_again(self):
        item = {"client_id": "x1", "module": "cellar", "action": "change_qty", "args": {"id": self.bottle, "delta": 1}}
        self.propose(item)
        request = self.request("cellar.change_qty", item["args"], request_id="x1", source="ai")
        self.assertEqual(self.send("POST", "/actions", request).status_code, 200)
        answer = self.send("POST", "/inbox/item-1/confirm", {"args": {"id": self.bottle, "delta": 3}})
        self.assertEqual((answer.status_code, answer.json()["id"], self.qty()), (200, self.bottle, 6))
        decided = answer.json()["snapshot"]["inbox"]["decided"][0]
        self.assertEqual((decided["state"], decided["args"]), ("added", item["args"]))  # What was really stored.
        self.assertEqual(self.send("POST", "/inbox/item-1/confirm", {"args": item["args"]}).status_code, 409)

        # The other way round, and with a correction made while confirming.
        self.propose({**item, "client_id": "x2"})
        self.assertEqual(self.send("POST", "/inbox/item-2/confirm", {"args": {"id": self.bottle, "delta": 2}}).status_code, 200)
        for _ in range(2):
            answer = self.send("POST", "/actions", {**request, "request_id": "x2"})
            self.assertEqual((answer.status_code, answer.json()["id"], self.qty()), (200, self.bottle, 8))
        other = self.request("cellar.add_location", {"name": "灯塔"}, request_id="x2")
        self.assertEqual(self.send("POST", "/actions", other).status_code, 400)

        # A skipped suggestion stored nothing, so its number is still free.
        self.propose({**item, "client_id": "x3"})
        self.send("POST", "/inbox/item-3/settle", {"as": "skipped"})
        self.assertEqual(self.send("POST", "/actions", {**request, "request_id": "x3"}).status_code, 200)
        self.assertEqual(self.qty(), 9)
        self.assertEqual(self.sql("SELECT status FROM phone_inbox WHERE id = 3"), [("skipped",)])

    def test_a_confirmed_deletion_says_what_was_deleted(self):
        trip = self.do("travel.add_trip", title="折云港周末", start_date=day(0), end_date=day(0))
        stop = self.do("travel.add_stop", trip_id=trip, city="灯贝镇", country_code="XZ")
        self.propose({"module": "cellar", "action": "delete_bottle", "args": {"id": self.bottle}},
                     {"module": "travel", "action": "delete_stop", "args": {"id": stop}},
                     {"module": "cellar", "action": "add_location", "args": {"name": "灯塔"}})
        for number, args in ((1, {"id": self.bottle}), (2, {"id": stop}), (3, {"name": "灯塔"})):
            fresh = self.send("POST", f"/inbox/item-{number}/confirm", {"args": args}).json()["snapshot"]
        self.assertEqual({item["id"]: item.get("label") for item in fresh["inbox"]["decided"]},
                         {"item-1": "潮汐红 · 纸月酒架", "item-2": "灯贝镇 · 折云港周末", "item-3": None})
        self.assertEqual([change.get("label") for change in fresh["changes"][:3]], [None, "灯贝镇 · 折云港周末", "潮汐红 · 纸月酒架"])

    def test_similar_visits_are_those_of_the_same_day(self):
        self.do("dining.add_visit", restaurant_name="灯贝面房", date=day(-3), meal="午餐")
        place, visit = self.sql("SELECT restaurant_id, id FROM visits")[0]
        visits = [{"restaurant_name": " 灯贝面房", "date": day(-3)}, {"restaurant_id": place, "date": day(-3)},
                  {"restaurant_name": "灯贝面房", "date": day(-2)}, {"restaurant_name": "灯贝", "date": day(-3)}, {"restaurant_name": "灯贝面房"}]
        answer = self.propose(*({"module": "dining", "action": "add_visit", "args": args} for args in visits),
                              {"module": "dining", "action": "add_restaurant", "args": {"name": "灯贝"}})
        found = [item["similar"] for item in reversed(answer.json()["snapshot"]["inbox"]["open"])]
        same = [{"id": visit, "label": f"灯贝面房 · {day(-3)} · 午餐"}]
        self.assertEqual(found, [same, same, [], [], [], [{"id": place, "label": "灯贝面房"}]])

    def test_suggestions_that_are_refused(self):
        good = {"module": "cellar", "action": "add_location"}
        for bad in ({"module": "training"}, {"action": "x"}, {"args": {"sort": 1}}, {"args": {"name": {"a": 1}}}, {"args": {"name": "x" * 10_001}},
                    {"unsure": ["x"]}, {"unsure": "name"}, {"source": "owner"}, {"source": ["ai"]}, {"client_id": ""}, {"note": 3}, {"extra": 1}):
            with self.subTest(bad=bad):
                self.assertEqual(self.propose(good, {**good, **bad}).status_code, 400)
        card = {"module": "cards", "action": "add_card"}
        for bad in ({"note": "4111 1111 1111 1111"}, {"args": {"name": "4111111111111111"}}):
            self.assertIn("完整卡号", self.propose({**card, **bad}).json()["error"])
        self.assertEqual(self.propose(*[good] * 101).status_code, 400)
        self.assertEqual(self.send("POST", "/inbox", {"items": {}}).status_code, 400)
        self.assertEqual(self.sql("SELECT count(*) FROM phone_inbox"), [(0,)])

    def test_older_scans_use_the_same_inbox(self):
        with db.use_space(self.instance.database):
            for number in range(1, 4):
                pending.add({"id": f"s{number}", "kind": "wine", "name": "潮汐红", "vintage": "2020", "position": "上层",
                             "unsure": ["vintage", "position"]}, "虚构扫描")
        found = self.send("GET", "/snapshot").json()["snapshot"]["inbox"]["open"][0]
        self.assertEqual((found["id"], found["module"], found["action"], found["source"], found["unsure"], found["args"]),
                         ("scan-3", "cellar", "add_bottle", "device", ["vintage"], {"name": "潮汐红", "vintage": "2020"}))
        self.assertIn("上层（看不准）", found["note"])
        self.assertEqual(found["similar"][0]["id"], self.bottle)
        self.assertEqual(self.send("POST", "/inbox/scan-1/confirm", {"args": {"name": "潮汐红"}}).status_code, 400)
        args = {"name": "潮汐红", "vintage": "2021", "region": "砂湾", "qty": 2, "location_id": self.rack}
        answers = [self.send("POST", "/inbox/scan-1/confirm", {"args": args}) for _ in range(2)]
        self.assertEqual([answer.status_code for answer in answers], [200, 409])
        number = answers[0].json()["id"]
        self.assertEqual(self.sql("SELECT status, bottle_id, qty_added FROM pending_items WHERE id = 1"), [("added", number, 2)])
        self.assertEqual(self.sql("SELECT vintage, region FROM bottles WHERE id = ?", number), [("2021", "砂湾")])
        self.assertEqual(self.sql("SELECT reason FROM stock_log WHERE bottle_id = ?", number), [("scan",)])
        self.assertEqual([self.send("POST", f"/inbox/scan-{number}/settle", {"as": status}).status_code
                          for number, status in ((2, "skipped"), (3, "matched"), (3, "skipped"))], [200, 200, 409])
        self.assertEqual(self.send("GET", "/snapshot").json()["snapshot"]["inbox"]["open"], [])

    def test_hidden_characters_in_scans_are_removed(self):
        with db.use_space(self.instance.database):
            pending.add({"id": "s1", "kind": "wine", "name": "潮\u202e汐\u200b红", "producer": "\u2066", "position": "上\x00层"}, "扫描")
        self.assertEqual(self.sql("SELECT name, producer, position FROM pending_items"), [("潮汐红", None, "上 层")])
        # A row stored before scans were cleaned.
        self.sql("UPDATE pending_items SET name = '潮\u202e汐\u200b红', type = '\u200b', position = '上\u202e层', source = '扫\u202e描'")
        found = self.send("GET", "/snapshot").json()["snapshot"]["inbox"]["open"][0]
        self.assertEqual((found["args"], found["note"]), ({"name": "潮汐红"}, "来自 扫描\n位置：上层"))

    def test_web_pages_show_the_waiting_suggestions(self):
        self.propose({"module": "dining", "action": "add_visit", "args": {"restaurant_name": "灯贝\u202e面房", "rating": 4}, "unsure": ["rating"], "note": "小票"},
                     {"module": "cellar", "action": "change_qty", "args": {"id": self.bottle, "delta": 1, "reason": "add"}})
        self.web_login()
        self.assertRegex(self.web.get("/").text, r"<strong>2</strong> 件")
        page = self.web.get("/pending").text
        for words in ("餐厅：记一次到访", "灯贝⟨U+202E⟩面房", "看不准", "小票", "潮汐红 · 纸月酒架", "新买", "在手机应用里确认"):
            self.assertIn(words, page)
        self.assertEqual([self.form("/pending", "/pending/phone/1").status_code for _ in range(2)], [303, 409])
        self.assertEqual(self.sql("SELECT status FROM phone_inbox ORDER BY id"), [("skipped",), ("open",)])


class SnapshotTests(PhoneCase):
    def test_limits_order_and_approvals(self):
        now = datetime.now(timezone.utc)
        with closing(db.connect(self.instance.database)) as conn, conn:
            for number in range(210):
                conn.execute("INSERT INTO news_items (id, source_id, source, title, published_at, first_seen_at, updated_at, summary, analysis, "
                             "themes, securities, flags, raw_evidence) VALUES (?, 'x', 'x', 'x', ?, '', '', '', '', '[]', '[]', '[]', '{}')",
                             (f"n{number}", (now - timedelta(hours=number)).isoformat()))
            conn.executemany("INSERT INTO signal_days (date, exposure, seen_at) VALUES (?, 1, '')", [(day(-number),) for number in range(410)])
        with db.use_space(self.instance.database):
            for number in range(55):
                effect = {"verb": "book", "target": "渡船票"} if number else {"verb": "pay", "payee": "x"}
                approvals.append({"id": f"a{number}", "agent": "虚构助手", "effect": effect, "digest": approvals.digest(effect),
                                  "decision": "approved", "by": "user", "at": 1_766_500_000_000 - number, "heldMs": 1})
        found = self.send("GET", "/snapshot").json()["snapshot"]
        self.assertEqual((found["version"], found["today"]), (1, TODAY.isoformat()))
        news = found["modules"]["news"]["items"]
        self.assertEqual((len(news), news[0]["id"], len(found["modules"]["signals"]["days"])), (200, "n0", 400))
        self.assertEqual((len(found["approvals"]), found["approvals"][0]["target"], found["approvals"][1]["target"]), (50, "", "渡船票"))
        # Records beyond the list can still be changed.
        self.do("news.delete_item", id="n209")
        self.do("signals.delete_day", date=day(-409))

    @unittest.skipUnless(hasattr(time, "tzset"), "Windows takes the time zone from its own settings.")
    def test_today_follows_the_time_zone_setting(self):
        code = f"from app import db; from app.modules.phone import snapshot\ndb.set_key({str(self.instance.database)!r}, {db._keys[self.instance.database.resolve()]!r})\nwith db.use_space({str(self.instance.database)!r}): print(snapshot.take('x')['today'])"
        for zone, hours in (("Pacific/Kiritimati", 14), ("Etc/GMT+12", -12), ("Asia/Hong_Kong", 8)):  # The first two never share a date.
            around = [datetime.now(timezone(timedelta(hours=hours))).date().isoformat()]
            found = subprocess.run([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parents[1], env={**os.environ, "TZ": zone},
                                   capture_output=True, text=True, check=True, timeout=30).stdout.strip()
            around.append(datetime.now(timezone(timedelta(hours=hours))).date().isoformat())
            self.assertIn(found, around, zone)

    def test_the_number_of_queries_does_not_grow_with_the_records(self):
        def queries():
            count = []
            with db.use_space(self.instance.database), patch.object(db._Shared, "execute", autospec=True,
                    side_effect=lambda conn, *args: count.append(1) or sqlite3.Connection.execute(conn, *args)):
                snapshot.take("owner")
            return len(count)

        def fill(number):
            self.do("remind.add_reminder", title=f"x{number}", repeat="daily", date=day(0))
            trip = self.do("travel.add_trip", title=f"x{number}", start_date=day(0), end_date=day(0))
            self.do("travel.add_stop", trip_id=trip, city=f"x{number}", country_code="XZ")
            self.do("dining.add_visit", restaurant_name=f"x{number}", date=day(0))
            self.do("cards.add_card", name=f"x{number}", due_day=1)

        fill(0)
        first = queries()
        for number in range(1, 4):
            fill(number)
        self.assertEqual(queries(), first)


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def test_older_formats_upgrade_only_in_the_restored_copy(self):
        for version in range(1, instances.FORMAT + 1):  # The latest format was readable too before encryption.
            with self.subTest(version=version):
                old, saved, new = (self.root / f"{name}-{version}" for name in ("old", "saved", "new"))
                source = old_format.make(old, version, "owner", PASSWORD)
                with closing(db.connect(source)) as conn, conn:
                    conn.execute("INSERT INTO cards (name, due_day, created_at, updated_at) VALUES ('虚构卡', 3, '2026-01-01', '')")
                with self.assertRaisesRegex(InstanceError, "旧版本"):
                    open_instance(old, "private")
                backup.save(old, saved, PASSWORD)
                backup.restore(saved, new, PASSWORD)
                upgraded = open_instance(new, "private")
                with TestClient(create_app(upgraded), base_url=upgraded.url) as client:
                    self.assertEqual(client.post(API + "/session", json={"username": "owner", "password": PASSWORD, "device": "x"}).status_code, 201)
                for path, expected in ((source, version), (upgraded.database, instances.FORMAT)):
                    with closing(db.connect(path)) as conn:
                        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], expected)
                        self.assertEqual(conn.execute("SELECT name FROM cards").fetchall(), [("虚构卡",)])
                with closing(db.connect(upgraded.database)) as conn:
                    tables = conn.execute("SELECT name FROM sqlite_schema ORDER BY name").fetchall()
                    instances.upgrade(conn)  # Running it again changes nothing.
                    self.assertEqual(conn.execute("SELECT name FROM sqlite_schema ORDER BY name").fetchall(), tables)

    def test_after_a_restart_the_phone_signs_in_once_and_opens_everything(self):
        instance = private(self.root / "live")
        with TestClient(create_app(instance), base_url=instance.url) as client:
            fields = {"username": "owner", "password": PASSWORD, "device": "x"}
            token = client.post(API + "/session", json=fields).json()["token"]
            headers = {"Authorization": f"Bearer {token}"}
            self.assertEqual(client.get(API + "/snapshot", headers=headers).status_code, 200)
            open_instance(self.root / "live", "private")  # what a restart does: the key is forgotten
            answer = client.get(API + "/snapshot", headers=headers)
            self.assertEqual((answer.status_code, answer.json()["code"]), (401, "signed_out"))
            self.assertIn("password", answer.json()["error_en"])
            self.assertEqual(client.post(API + "/session", json={**fields, "password": "wrong-password"}).status_code, 401)
            self.assertEqual(client.post(API + "/session", json=fields).status_code, 201)
            self.assertEqual(client.get(API + "/snapshot", headers=headers).status_code, 200)

    def test_a_restored_backup_signs_every_phone_out_and_keeps_the_history(self):
        source = private(self.root / "live")
        with db.use_space(source.database):
            token, _ = phone.sign_in("虚构手机")
            phone.act({"request_id": "r", "module": "cellar", "action": "add_location", "args": {"name": "纸月"}, "source": "owner"})
        backup.save(self.root / "live", self.root / "saved", PASSWORD)
        backup.restore(self.root / "saved", self.root / "new", PASSWORD)
        restored = open_instance(self.root / "new", "private")
        self.assertTrue(accounts.check_password(restored, "owner", PASSWORD))
        with db.use_space(restored.database):
            self.assertIsNone(phone.authenticate(token))
            self.assertEqual(len(snapshot.take("owner")["changes"]), 1)
        with db.use_space(source.database):
            self.assertIsNotNone(phone.authenticate(token))


if __name__ == "__main__":
    unittest.main()
