"""Offline checks for the reviewed card, reminder and signal modules."""
from contextlib import closing
from datetime import date
from pathlib import Path
import unittest

from app.engine import sqlite3
from app.modules.cards import logic as cards
from app.modules.remind import logic as remind


MODULES = Path(__file__).resolve().parents[1] / "app" / "modules"


class PortableRulesTests(unittest.TestCase):
    def test_settled_leap_day_card_moves_to_next_cycle(self):
        leap_day = date(2040, 2, 29)
        added = date(2040, 2, 1)
        self.assertEqual(cards.card_status(leap_day, 31, 3, [], added).status, "due_today")
        settled = cards.card_status(leap_day, 31, 3, [leap_day], added)
        self.assertEqual((settled.status, settled.due_date), ("ok", date(2040, 3, 31)))

    def test_interval_pause_and_moved_feedback_preserve_the_occurrence_key(self):
        item = {"kind": "repeat", "start_date": "2040-06-01", "every_days": 2}
        original = date(2040, 6, 3)
        moved = date(2040, 6, 4)
        resumed = date(2040, 6, 7)
        events = {original: {"status": "done", "done_on": moved.isoformat()}}
        pauses = [(original, resumed)]
        results = remind.states(item, resumed, resumed, events, {original: moved}, pauses)
        self.assertEqual([(o.occ, o.day, status) for o, status in results], [
            (date(2040, 6, 1), date(2040, 6, 1), "m"),
            (original, moved, "p"),
            (resumed, resumed, "t"),
        ])

    def test_from_done_intervals_advance_after_early_moves_and_feedback(self):
        first = date(2041, 8, 10)
        item = {"kind": "repeat", "start_date": first, "every_days": 4,
                "from_done": 1, "count_total": 4}
        # Cap the number of occurrences so a regression fails without hanging.
        cases = [
            ("moved exactly one interval early", {}, {first: date(2041, 8, 6)}, [10, 14, 18, 22]),
            ("old feedback predates two intervals", {first: {"status": "done", "done_on": "2041-08-01"}},
             {}, [10, 13, 17, 21]),
            ("moved within the interval", {}, {first: date(2041, 8, 8)}, [10, 12, 16, 20]),
            ("completed late", {first: {"status": "done", "done_on": "2041-08-14"}},
             {}, [10, 18, 22, 26]),
        ]
        for name, events, moves, expected_days in cases:
            with self.subTest(name=name):
                dates = [o.occ for o in remind.scheduled(item, date(2041, 8, 31), events, moves)]
                self.assertEqual(dates, [date(2041, 8, day) for day in expected_days])
                self.assertTrue(all(a < b for a, b in zip(dates, dates[1:])))

    def test_reviewed_schemas_start_empty_and_apply_twice(self):
        with closing(sqlite3.connect(":memory:")) as db:
            for module, table in [("cards", "cards"), ("remind", "remind_items"), ("signals", "signal_days")]:
                with self.subTest(module=module):
                    ddl = (MODULES / module / "schema.sql").read_text(encoding="utf-8")
                    db.executescript(ddl)
                    db.executescript(ddl)
                    self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone(), (0,))

    def test_signal_history_preserves_each_distinct_trading_date(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript((MODULES / "signals" / "schema.sql").read_text(encoding="utf-8"))
            insert = "INSERT INTO signal_days(date, exposure, seen_at) VALUES (?, ?, ?)"
            first = ("2040-06-01", 0, "2040-06-01T18:00:00Z")
            second = ("2040-06-04", 1, "2040-06-04T18:00:00Z")
            db.executemany(insert, [first, second])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(insert, second)
            self.assertEqual(db.execute("SELECT date, exposure FROM signal_days ORDER BY date").fetchall(),
                             [(first[0], first[1]), (second[0], second[1])])


if __name__ == "__main__":
    unittest.main()
