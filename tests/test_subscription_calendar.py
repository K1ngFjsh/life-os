"""Offline calendar and currency examples for the subscription preview."""
from datetime import date
import unittest

from app.modules.subscriptions.logic import format_amount, next_due, occurrences, parse_amount


class SubscriptionCalendarTests(unittest.TestCase):
    def test_weekly_and_fortnightly_windows_include_both_bounds(self):
        first = date(2040, 12, 25)
        start, end = date(2041, 1, 1), date(2041, 1, 29)
        for frequency, days in [("weekly", [1, 8, 15, 22, 29]), ("biweekly", [8, 22])]:
            with self.subTest(frequency=frequency):
                self.assertEqual(occurrences(first, frequency, start, end),
                                 [date(2041, 1, day) for day in days])
        self.assertEqual(next_due(first, "weekly", date(2041, 1, 2)), date(2041, 1, 8))
        self.assertEqual(next_due(first, "weekly", start), start)

    def test_month_end_shortens_without_shifting_later_bills(self):
        first = date(2040, 1, 31)
        self.assertEqual(occurrences(first, "monthly", date(2040, 2, 1), date(2040, 5, 1)),
                         [date(2040, 2, 29), date(2040, 3, 31), date(2040, 4, 30)])
        self.assertEqual(next_due(first, "monthly", date(2041, 2, 28)), date(2041, 2, 28))
        self.assertEqual(next_due(first, "monthly", date(2041, 3, 1)), date(2041, 3, 31))

    def test_multi_month_cycles_keep_their_anchor_year_and_day(self):
        first = date(2039, 8, 31)
        self.assertEqual(occurrences(first, "quarterly", first, date(2040, 5, 31)),
                         [first, date(2039, 11, 30), date(2040, 2, 29), date(2040, 5, 31)])
        self.assertEqual(next_due(first, "semiannual", date(2040, 3, 1)), date(2040, 8, 31))
        leap = date(2040, 2, 29)
        self.assertEqual(next_due(leap, "yearly", date(2041, 1, 1)), date(2041, 2, 28))
        self.assertEqual(next_due(leap, "yearly", date(2043, 3, 1)), date(2044, 2, 29))

    def test_no_charge_before_start_or_outside_window(self):
        first, earlier = date(2040, 5, 17), date(2040, 2, 1)
        for frequency in ("monthly", "biweekly"):
            self.assertEqual(next_due(first, frequency, earlier), first)
            self.assertEqual(occurrences(first, frequency, earlier, earlier), [])
            self.assertEqual(occurrences(first, frequency, first, first), [first])
        with self.assertRaises(ValueError):
            next_due(first, "sometimes", earlier)

    def test_exact_amounts_and_currency_precision(self):
        for code, text, minor, display in [
            ("SGD", "0.29", 29, "0.29"), ("USD", "1200.5", 120050, "1,200.50"),
            ("JPY", "12345", 12345, "12,345"), ("HKD", "999999999.99", 99999999999, "999,999,999.99"),
        ]:
            with self.subTest(currency=code):
                self.assertEqual(parse_amount(text, code), minor)
                self.assertEqual(format_amount(minor, code), display)

    def test_inexact_or_invalid_amounts_are_rejected(self):
        for text in ("", "-1", "+2", "0.00", "1.", "1e3", "1,000", "0.001", "NaN", "9999999999"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_amount(text, "SGD")
        with self.assertRaises(ValueError):
            parse_amount("1.01", "JPY")
        with self.assertRaises(ValueError):
            parse_amount("20", "XXX")
