import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from app import db
from app.engine import sqlite3


ROOT = Path(__file__).resolve().parents[1]
MODULES = ("cellar", "dining", "travel", "remind", "cards", "signals", "news",
           "approvals", "pending", "training", "access", "phone", "wardrobe", "links", "ahead", "fitness")


class SpaceStorageTests(unittest.TestCase):
    def test_all_module_schemas_can_share_a_fresh_database(self):
        schema_paths = [ROOT / "app" / "core" / "schema.sql"]
        schema_paths.extend(ROOT / "app" / "modules" / name / "schema.sql" for name in MODULES)
        schemas = [path.read_text(encoding="utf-8") for path in schema_paths]
        with TemporaryDirectory() as directory:
            with db.use_space(Path(directory) / "space.sqlite3"):
                db.init_db(schemas)
                db.init_db(schemas)
                with closing(db.get_connection()) as connection:
                    self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                    self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
                    tables = connection.execute(
                        "SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                    for row in tables:
                        identifier = '"' + row["name"].replace('"', '""') + '"'
                        with self.subTest(table=row["name"]):
                            rows = connection.execute(f"SELECT COUNT(*) FROM {identifier}").fetchone()[0]
                            # link_types holds the rules of 知识图谱, not records.
                            self.assertEqual(rows > 0, row["name"] == "link_types")

    def test_nested_spaces_restore_the_outer_database(self):
        with TemporaryDirectory() as directory:
            first = Path(directory) / "first.sqlite3"
            second = Path(directory) / "second.sqlite3"
            with db.use_space(first):
                db.init_db(["CREATE TABLE example (label TEXT);"])
                with db.use_space(second):
                    with closing(db.get_connection()) as connection:
                        self.assertIsNone(connection.execute(
                            "SELECT name FROM sqlite_schema WHERE name = 'example'"
                        ).fetchone())
                self.assertEqual(db.db_path(), first.resolve())
        with self.assertRaises(RuntimeError):
            db.get_connection()

    def test_invalid_schema_rolls_back_the_whole_batch(self):
        with TemporaryDirectory() as directory:
            with db.use_space(Path(directory) / "space.sqlite3"):
                with self.assertRaises(sqlite3.Error):
                    db.init_db(["CREATE TABLE example (id INTEGER);", "INVALID SQL;"])
                with closing(db.get_connection()) as connection:
                    self.assertIsNone(connection.execute(
                        "SELECT name FROM sqlite_schema WHERE name = 'example'"
                    ).fetchone())


if __name__ == "__main__":
    unittest.main()
