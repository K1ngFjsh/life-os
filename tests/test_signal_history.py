"""Local signal history with original fictional observations."""
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from app import db
from app.engine import sqlite3
from app.modules.signals import repo


SCHEMA = (Path(__file__).resolve().parents[1] / "app/modules/signals/schema.sql").read_text(encoding="utf-8")


class SignalHistoryTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.directory = Path(directory)
        self.enterContext(db.use_space(self.directory / "demo.sqlite3"))
        db.init_db([SCHEMA])

    def test_replay_and_corrections_keep_one_row_and_first_seen_time(self):
        day = date(2044, 4, 5)
        original = repo.Day(day, 0, close=31.0)
        corrected = repo.Day(day, 1, sma200=27.5)
        self.assertTrue(repo.record_day(original))
        self.assertFalse(repo.record_day(original))
        # Distinguish the original import time from a refresh in the same second.
        first_seen = "2044-04-05T08:37:00Z"
        with closing(db.get_connection()) as connection, connection:
            connection.execute("UPDATE signal_days SET seen_at = ? WHERE date = ?", (first_seen, day.isoformat()))
        self.assertTrue(repo.record_day(corrected))
        self.assertFalse(repo.record_day(corrected))
        self.assertEqual(repo.history(), [
            {"date": day.isoformat(), "exposure": 1, "close": None, "sma200": 27.5,
             "flip_level": None, "seen_at": first_seen},
        ])

    def test_history_is_sorted_limited_and_does_not_write(self):
        for d in (19, 16, 18):
            repo.record_day(repo.Day(date(2044, 5, d), d % 2))
        with closing(db.get_connection()) as observer:
            before = observer.execute("PRAGMA data_version").fetchone()[0]
            self.assertEqual([r["date"] for r in repo.history(2)], ["2044-05-19", "2044-05-18"])
            self.assertEqual(repo.history(0), [])
            self.assertEqual(observer.execute("PRAGMA data_version").fetchone()[0], before)
        absent = self.directory / "absent.sqlite3"
        with db.use_space(absent), self.assertRaises(sqlite3.OperationalError):
            repo.history()
        self.assertFalse(absent.exists())

    def test_two_spaces_can_record_different_states_for_the_same_date(self):
        trade_date = date(2044, 7, 7)
        repo.record_day(repo.Day(trade_date, 1))
        with db.use_space(self.directory / "second.sqlite3"):
            db.init_db([SCHEMA])
            self.assertEqual(repo.history(), [])
            repo.record_day(repo.Day(trade_date, 0))
            self.assertEqual(repo.history()[0]["exposure"], 0)
        self.assertEqual(repo.history()[0]["exposure"], 1)

    def test_invalid_input_leaves_history_empty(self):
        for observation in (repo.Day(date(2044, 7, 1), 2), repo.Day(date(2044, 7, 1), 1, close=float("nan"))):
            with self.subTest(observation=observation), self.assertRaises(ValueError):
                repo.record_day(observation)
        self.assertEqual(repo.history(), [])


if __name__ == "__main__":
    unittest.main()
