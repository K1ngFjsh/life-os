import json
import unittest
from pathlib import Path

from app.modules.fitness import logic

CASES = json.loads((Path(__file__).parent / "fitness_notation.json").read_text(encoding="utf-8"))


class NotationTests(unittest.TestCase):
    def test_every_plan_and_workout_has_one_way_to_be_written(self):
        for kind, cases in CASES.items():
            for text, tidy in cases["good"].items():
                with self.subTest(kind=kind, text=text):
                    self.assertEqual(logic.tidy(kind, text), tidy)
                    self.assertEqual(logic.tidy(kind, tidy), tidy)
            for text in cases["bad"]:
                with self.subTest(kind=kind, text=text):
                    self.assertIsNone(logic.tidy(kind, text))

    def test_limits(self):
        self.assertIsNone(logic.tidy("sets", "squat: " + " ".join(["60x5"] * 31)))
        self.assertIsNone(logic.tidy("sets", "\n".join(["squat: 60x5"] * 41)))
        self.assertIsNone(logic.tidy("days", "\n".join(["# A\nsquat 3x5"] * 15)))
        self.assertIsNone(logic.tidy("days", "# A\n" + "\n".join(["squat 3x5"] * 31)))

    def test_working_sets_for_each_muscle(self):
        found = logic.weekly_sets(["squat: w40x5 60x5 60x0\nrun: 5km", "leg_press: 100x10 100x10\nown-1: 5"],
                                  lambda key: logic.LIBRARY[key]["muscle"] if key in logic.LIBRARY else "back")
        self.assertEqual(found, {"quads": 3, "back": 1})

    def test_the_library_is_complete_in_both_languages(self):
        for key, item in logic.LIBRARY.items():
            with self.subTest(exercise=key):
                self.assertTrue(logic.known(key))
                self.assertIn(item["muscle"], logic.MUSCLES)
                self.assertLessEqual(set(item["also"]), set(logic.MUSCLES))
                self.assertIn(item["measure"], ("weight", "reps", "time", "distance"))
                for part in ("steps", "mistakes"):
                    self.assertEqual(len(item[part]["zh"]), len(item[part]["en"]))
                    self.assertGreaterEqual(len(item[part]["zh"]), 2)


if __name__ == "__main__":
    unittest.main()
