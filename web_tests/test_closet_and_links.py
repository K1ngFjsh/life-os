"""衣柜, 知识图谱 and what an AI may see of them, using fictional records and temporary instances only."""
from __future__ import annotations

import re
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app import db
from app.instance import open_instance
from app.main import create_app
from app.modules.access import reader, repo as access
from app.modules.phone import repo as phone, snapshot


class ClosetAndLinksTests(unittest.TestCase):
    def setUp(self):
        self.instance = open_instance(Path(self.enterContext(TemporaryDirectory())) / "demo", "demo")
        self.web = self.enterContext(TestClient(create_app(self.instance), base_url=self.instance.url))

    def sql(self, query, *args):
        with closing(sqlite3.connect(self.instance.database)) as conn, conn:
            return conn.execute(query, args).fetchall()

    def post(self, page, endpoint, **fields):
        token = re.search(r'name="csrf" value="([^"]+)"', self.web.get(page).text).group(1)
        return self.web.post(endpoint, data={"csrf": token, **fields}, follow_redirects=False)

    def thing(self, label):
        return self.sql("SELECT id FROM things WHERE label = ?", label)[0][0]

    # 衣柜

    def test_clothes_are_added_changed_and_deleted_with_their_history(self):
        self.assertEqual(self.post("/wardrobe", "/wardrobe/garment", name="虚构雨衣", category="outer", warmth="2", for_rain="yes",
                                   qty="1", status="ready").status_code, 303)
        number = self.sql("SELECT id FROM garments WHERE name = '虚构雨衣' AND for_rain = 1 AND warmth = 2")[0][0]
        self.assertIn("虚构雨衣", self.web.get("/wardrobe?category=outer").text)
        self.assertNotIn("虚构雨衣", self.web.get("/wardrobe?category=shoes").text)
        path = f"/wardrobe/garment/{number}"
        self.assertEqual(self.post("/wardrobe", path, name="虚构雨衣", category="outer", qty="2", status="lent").status_code, 303)
        self.assertEqual(self.sql("SELECT for_rain, warmth, qty, status FROM garments WHERE id = ?", number), [(0, None, 2, "lent")])
        self.assertEqual(self.post("/wardrobe", path + "/delete").status_code, 303)
        self.assertEqual(self.post("/wardrobe", path + "/delete").status_code, 404)
        self.assertEqual(self.sql("SELECT action, source FROM phone_changes ORDER BY id"),
                         [("add_garment", "owner"), ("edit_garment", "owner"), ("delete_garment", "owner")])

    def test_bad_input_is_refused_and_nothing_is_stored(self):
        before = self.sql("SELECT count(*) FROM garments"), self.sql("SELECT count(*) FROM belongings")
        good = {"name": "x", "category": "top", "qty": "1", "status": "ready"}
        for changes in ({"name": ""}, {"category": "hat"}, {"qty": "0"}, {"qty": ""}, {"warmth": "9"}, {"name": "x" * 121}):
            with self.subTest(changes=changes):
                self.assertEqual(self.post("/wardrobe", "/wardrobe/garment", **{**good, **changes}).status_code, 400)
        self.assertEqual(self.post("/wardrobe", "/wardrobe/belonging", name="x", kind="other", expires_on="2027-02-30").status_code, 400)
        self.assertEqual(self.post("/wardrobe", "/wardrobe/secret", name="x").status_code, 404)
        self.assertEqual(self.web.post("/wardrobe/garment", data=good, follow_redirects=False).status_code, 403)
        self.assertEqual(before, (self.sql("SELECT count(*) FROM garments"), self.sql("SELECT count(*) FROM belongings")))

    def test_a_suggested_garment_waits_until_the_owner_saves_it(self):
        def propose(client_id, module="wardrobe", action="add_garment", args=None):
            with db.use_space(self.instance.database):
                phone.propose([{"client_id": client_id, "module": module, "action": action, "source": "camera", "note": None, "group": None,
                                "args": args or {"name": "云纹白衬衫", "category": "top", "color": "米白"}, "unsure": ["color"] if not args else []}])
        propose("a")
        count = self.sql("SELECT count(*) FROM garments")
        page = self.web.get("/pending").text
        self.assertIn("颜色（看不准）", page)
        with db.use_space(self.instance.database):
            self.assertEqual([item["label"] for item in snapshot.take("owner")["inbox"]["open"][0]["similar"]], ["云纹白衬衫 · 白"])
        self.assertEqual(self.sql("SELECT count(*) FROM garments"), count)
        number = self.sql("SELECT id FROM phone_inbox")[0][0]
        path = f"/pending/phone/{number}/save"
        self.assertEqual(self.post("/pending", path, name="虚构衬衫", category="", qty="1", status="ready").status_code, 400)
        self.assertEqual(self.sql("SELECT status FROM phone_inbox"), [("open",)])
        fields = dict(name="虚构衬衫", category="top", color="白", qty="1", status="ready")
        self.assertEqual(self.post("/pending", path, **fields).status_code, 303)
        self.assertEqual(self.post("/pending", path, **fields).status_code, 409)
        self.assertEqual(self.sql("SELECT color FROM garments WHERE name = '虚构衬衫'"), [("白",)])
        propose("b", "news", "add_note", {"title": "x"})
        self.assertEqual(self.post("/pending", f"/pending/phone/{number + 1}/save", title="x").status_code, 400)

    # 知识图谱

    def test_the_owner_walks_links_and_changes_only_their_own(self):
        trip = self.thing("折云港周末散步")
        page = self.web.get(f"/links/{trip}").text
        for words in ("折云港", "灯贝镇", "林小舟", "整理纸船展的速写", "再远一步", "折云小馆", "连接 周远"):
            self.assertIn(words, page)
        self.assertEqual(self.post(f"/links/{trip}", f"/links/{trip}/person", name="周远").status_code, 303)
        coat = self.thing("折云薄外套")
        self.assertIn("折云薄外套", self.web.get(f"/links/{trip}?q=外套").text)
        self.assertEqual(self.post(f"/links/{trip}", f"/links/{trip}/link", to=coat, choice="packed:to").status_code, 303)
        self.assertEqual(self.post(f"/links/{trip}", f"/links/{trip}/link", to=coat, choice="goes_to:to").status_code, 400)
        ids = dict(self.sql("SELECT origin, max(id) FROM links WHERE from_id = ? GROUP BY origin", trip))
        self.assertEqual(self.post(f"/links/{trip}", f"/links/{trip}/unlink", link=ids["owner"]).status_code, 303)
        self.assertEqual(self.post(f"/links/{trip}", f"/links/{trip}/unlink", link=ids["record"]).status_code, 400)
        self.assertEqual(self.sql("SELECT count(*) FROM links WHERE id = ?", ids["owner"]), [(0,)])

    def test_people_and_notes_are_kept_here_and_shown_as_text(self):
        made = self.post("/links", "/links/new", kind="note", label="<b>虚构</b>", note="<script>x</script>")
        self.assertEqual(made.status_code, 303)
        path = made.headers["location"].partition("?")[0]
        page = self.web.get(path).text
        self.assertNotIn("<script>x", page)
        self.assertNotIn("<b>虚构", page)
        self.assertEqual(self.post(path, path + "/edit", label="改名", note="").status_code, 303)
        self.assertEqual(self.post(path, path + "/delete").status_code, 303)
        for gone in (path, f"/links/{2**63}"):
            self.assertEqual(self.web.get(gone).status_code, 404)
        self.assertEqual(self.post("/links", "/links/new", kind="trip", label="x").status_code, 400)
        shirt = f"/links/{self.thing('云纹白衬衫')}"
        self.assertEqual(self.post("/links", shirt + "/delete").status_code, 400)

    def test_search_treats_wildcards_as_text(self):
        self.assertIn("没有找到", self.web.get("/links?q=%25").text)
        self.assertIn("折云港散步路线", self.web.get("/links?q=旧车站").text)

    # An AI

    def ask(self, modules, module, identifier):
        with db.use_space(self.instance.database):
            access.issue(f"虚构助手 {len(access.listing())}", "reader")
            key = max(item["id"] for item in access.listing())
            access.set_modules(key, set(modules))
            return reader.related(key, module, identifier)["links"]

    def test_an_ai_sees_a_link_only_when_both_ends_are_open(self):
        trip = str(self.sql("SELECT id FROM trips WHERE title = '折云港周末散步'")[0][0])
        self.assertEqual({item["label"] for item in self.ask({"travel"}, "travel", trip)}, {"休闲"})  # Its own purpose.
        self.assertEqual({item["label"] for item in self.ask({"travel", "places"}, "travel", trip)}, {"休闲", "折云港", "灯贝镇"})
        with self.assertRaises(reader.NotGranted):
            self.ask({"places"}, "travel", trip)
        everything = set(access.READABLE) - {access.HEALTH}
        city = self.ask(everything, "places", "city-1")
        self.assertIn("折云小馆", {item["label"] for item in city})
        self.assertNotIn("折云港散步路线", {item["label"] for item in city})  # Notes are for the owner only.
        self.assertEqual(self.ask(everything, "travel", "x' OR 1=1"), [])

    def test_every_number_it_gets_can_be_read_again(self):
        modules = set(access.READABLE) - {access.HEALTH}
        with db.use_space(self.instance.database):
            access.issue("虚构助手", "reader")
            access.set_modules(1, modules)
            seen = 0
            for module in modules:
                for record in reader.search(1, module, limit=50)["records"]:
                    for link in reader.related(1, module, record["id"])["links"]:
                        if link["id"] is not None:
                            seen += 1
                            self.assertEqual(len(reader.get(1, link["module"], link["id"])["records"]), 1, link)
            self.assertGreater(seen, 20)
            self.assertNotIn("喜欢纸船", str(reader.search(1, "people")))


if __name__ == "__main__":
    unittest.main()
