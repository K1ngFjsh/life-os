"""酒窖, 餐厅 and 衣柜 with more records than fit on one page. Fictional records only."""
from __future__ import annotations

import re
import unittest
from html import unescape
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app import db
from app.instance import open_instance
from app.main import create_app
from app.paging import SIZE

WINES = [("红葡萄酒", 230), ("白葡萄酒", 40), ("起泡酒", 5)]


class LongListTests(unittest.TestCase):
    def setUp(self):
        self.instance = open_instance(Path(self.enterContext(TemporaryDirectory())) / "demo", "demo")
        self.web = self.enterContext(TestClient(create_app(self.instance), base_url=self.instance.url))

    def sql(self, statement, rows=None):
        with db.use_space(self.instance.database), db.transaction() as conn:
            if rows is None:
                return [tuple(row) for row in conn.execute(statement)]
            conn.executemany(statement, rows)

    def get(self, path):
        response = self.web.get(path)
        self.assertEqual(response.status_code, 200)
        return unescape(response.text)

    def follow(self, path):
        """Every part from this one on, by its 下一页 link."""
        pages = [self.get(path)]
        while link := re.search(r'rel="next" href="([^"]+)"', pages[-1]):
            pages.append(self.get(link.group(1)))
            self.assertLess(len(pages), 20)
        return pages

    def post(self, page, action, **fields):
        token = re.search(r'name="csrf" value="([^"]+)"', self.get(page)).group(1)
        return self.web.post(action, data={"csrf": token, **fields}, headers={"Referer": self.instance.url + page}, follow_redirects=False)

    def fill_cellar(self):
        self.sql("DELETE FROM bottles WHERE id > ?", [(0,)])
        rack = self.sql("SELECT id FROM cellar_locations ORDER BY id")[0][0]
        self.sql("INSERT INTO bottles(name, type, region, grape, qty, price_hkd, match_key, location_id) VALUES (?, ?, ?, ?, 2, 10, ?, ?)",
                 [(f"纸酒{number:03d}", kind, f"产区{number % 7}", f"品种{number % 30:02d}", f"{kind}{number}", rack)
                  for kind, count in WINES for number in range(count)])

    def names(self, pages, pattern=r"<h3>([^<]+)</h3>"):
        return [name for page in pages for name in re.findall(pattern, page)]

    def test_a_large_cellar_keeps_its_totals_and_shows_a_few_of_each_group(self):
        self.fill_cellar()
        page = self.get("/cellar")
        self.assertIn("275 款酒", page)
        self.assertIn("550 瓶", page)
        self.assertIn("HK$ 5,500", page)
        for kind, count in WINES:
            self.assertIn(f"{kind} <b>{2 * count}</b> 瓶", page)  # the colour bar counts every bottle
        self.assertEqual(len(self.names([page])), 8 + 8 + 5)
        self.assertEqual(page.count('class="wine-more"'), 2)  # 起泡酒 is shown whole.
        # Opened, a group shows every bottle once, in parts.
        link = re.search(r'class="wine-more"><a class="module-link" href="([^"]+)"', page).group(1)
        pages = self.follow(link)
        names = self.names(pages)
        self.assertEqual((len(pages), len(names), len(set(names))), (3, 230, 230))
        # More groups than fit on one page come in parts too, and no group is lost.
        groups = self.names(self.follow("/cellar?group=grape"), r"<h2>(品种\d+)</h2>")
        self.assertEqual((len(groups), len(set(groups))), (30, 30))

    def test_taking_a_bottle_returns_to_the_same_part(self):
        self.fill_cellar()
        place = "/cellar?group=type&in=%E7%BA%A2%E8%91%A1%E8%90%84%E9%85%92&page=2"
        number = self.sql("SELECT id FROM bottles WHERE name = '纸酒150'")[0][0]
        self.assertEqual(self.post(place, f"/cellar/bottles/{number}/consume").headers["location"], place)
        token = re.search(r'name="csrf" value="([^"]+)"', self.get("/cellar")).group(1)
        for elsewhere in ("https://elsewhere.example/cellar?page=2", self.instance.url + "/dining?page=2"):
            response = self.web.post(f"/cellar/bottles/{number}/consume", data={"csrf": token}, follow_redirects=False,
                                     headers={"Origin": self.instance.url, "Referer": elsewhere})
            self.assertTrue(response.headers["location"].startswith("/cellar"))

    def test_search_finds_records_on_any_part_and_takes_words_literally(self):
        self.fill_cellar()
        self.sql("INSERT INTO restaurants(name, created_at, updated_at) VALUES (?, '', '2020-01-01')", [(f"纸馆{number:03d}",) for number in range(250)] + [("100%_纸馆",)])
        self.assertEqual(self.names([self.get("/cellar?q=纸酒219")]), ["纸酒219"])
        self.assertEqual(len(self.names(self.follow("/dining?q=纸馆24"), r"<h2>(纸馆\d+)</h2>")), 10)
        self.assertEqual(self.names([self.get("/dining?q=%25_")], r"<h2>([^<]*纸馆[^<]*)</h2>"), ["100%_纸馆"])
        self.assertIn("没有找到「<b>」", self.get("/cellar?q=<b>"))
        self.assertNotIn("「<b>」", self.web.get("/cellar?q=<b>").text)

    def test_every_restaurant_is_on_exactly_one_part(self):
        total = self.sql("SELECT count(*) FROM restaurants")[0][0]
        self.sql("INSERT INTO restaurants(name, created_at, updated_at) VALUES (?, '', '2020-01-01')", [(f"纸馆{number:03d}",) for number in range(250)])
        pages = self.follow("/dining")
        names = self.names(pages, r'<article class="catalog-card dining-record">.*?<h2>([^<]+)</h2>'.replace(".*?", r"[\s\S]*?"))
        self.assertEqual((len(names), len(set(names))), (total + 250, total + 250))
        self.assertIn(f"{total + 250} 家收藏", pages[0])
        for page, expected in (("999", len(pages)), ("0", 1), ("-1", 1), ("x", 1), ("9" * 40, 1)):
            self.assertIn(f"第 {expected} / {len(pages)} 页", self.get(f"/dining?page={page}"))

    def test_a_large_closet_and_what_was_worn(self):
        self.sql("INSERT INTO garments(name, category, qty, created_at, updated_at) VALUES (?, 'top', 1, '', '')", [(f"纸衣{number:03d}",) for number in range(250)])
        self.sql("INSERT INTO belongings(name, kind, created_at, updated_at) VALUES (?, 'other', '', '')", [(f"纸物{number:03d}",) for number in range(150)])
        clothes = self.names([self.get(f"/wardrobe?page={number}") for number in (1, 2, 3)], r"<h2>(纸衣\d+)</h2>")
        self.assertEqual(sorted(clothes), [f"纸衣{number:03d}" for number in range(250)])
        things = {name for number in (1, 2) for name in self.names([self.get(f"/wardrobe?things={number}")], r"<h2>(纸物\d+)</h2>")}
        self.assertEqual(len(things), 150)
        number = self.sql("SELECT id FROM garments WHERE name = '纸衣249'")[0][0]
        box = f'name="garment" value="{number}"'
        self.assertNotIn(box, self.get("/wardrobe"))
        self.assertIn(box, self.get("/wardrobe?find=纸衣249"))
        day = "2026-12-01"
        self.assertEqual(self.post("/wardrobe", "/wardrobe/worn", day=day, garment=str(number)).status_code, 303)
        # A garment that is already ticked stays in the form, so saving again cannot drop it.
        for path in (f"/wardrobe?day={day}", f"/wardrobe?day={day}&find=纸衣001"):
            self.assertIn(box + " checked", self.get(path))
        self.assertEqual(self.post("/wardrobe", "/wardrobe/worn", day=day, garment="999999").status_code, 400)
        self.assertEqual(self.sql(f"SELECT garment_id FROM worn WHERE day = '{day}'"), [(number,)])

    def test_a_list_that_fits_looks_as_before(self):
        for path in ("/cellar", "/dining", "/wardrobe"):
            page = self.get(path)
            for extra in ('class="pager"', "list-search", "wine-more"):
                self.assertNotIn(extra, page)
        self.assertGreater(SIZE, 50)


if __name__ == "__main__":
    unittest.main()
