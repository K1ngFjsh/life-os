"""L8: what is on the disk, who can open it, and what happens after a crash. Fictional data only."""
from __future__ import annotations

import json
import sqlite3 as plain_sqlite  # what any other program on the computer would use
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

import old_format
from app import accounts, backup, db, vault
from app.instance import InstanceError, open_instance
from app.main import create_app
from app.modules.access import repo as access
from app.modules.news import repo as news

PASSWORD = "paper-boat-harbour"
MARK = "琉璃树屋密语"


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "private"
        self.instance = open_instance(self.path, "private")
        self.claim = self.instance.claim_file.read_text(encoding="ascii").strip()

    def own(self):
        return accounts.claim_owner(self.instance, self.claim, "owner", PASSWORD)

    def files(self, folder):
        return {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}

    def test_nothing_readable_reaches_the_disk(self):
        self.own()
        with closing(db.connect(self.instance.database)) as held:  # keeps the write-ahead log on the disk
            held.execute("PRAGMA journal_mode = WAL")
            held.execute("SELECT count(*) FROM news_items").fetchone()
            with db.use_space(self.instance.database):
                news.create_local_item(MARK, MARK * 50)
            backup.save(self.path, self.root / "saved", PASSWORD)
            files = {**self.files(self.path), **self.files(self.root / "saved")}
            self.assertTrue(any(path.name.endswith("-wal") and content for path, content in files.items()))
            for path, content in files.items():
                with self.subTest(file=path.name):
                    self.assertNotIn(MARK.encode(), content)
                    self.assertNotIn(b"SQLite format 3", content)
                    self.assertNotIn(b"CREATE TABLE", content)
                    self.assertNotIn(db._keys[self.instance.database.resolve()], content)
                    self.assertNotIn(PASSWORD.encode(), content)
        with closing(plain_sqlite.connect(self.instance.database)) as conn, self.assertRaises(plain_sqlite.DatabaseError):
            conn.execute("SELECT * FROM news_items").fetchall()

    def test_only_the_password_or_the_recovery_key_opens_it(self):
        recovery = self.own()
        keys = vault.read(self.instance.database.parent)
        self.assertEqual(set(keys["boxes"]), {"password", "recovery"})
        key = vault.open_box(keys, "password", PASSWORD)
        self.assertEqual(len(key), 32)
        self.assertEqual(vault.open_box(keys, "recovery", recovery.lower().replace("-", " ")), key)
        for slot, secret in (("password", PASSWORD + " "), ("password", recovery), ("recovery", PASSWORD),
                             ("recovery", vault.recovery_key()), ("setup", self.claim)):
            self.assertIsNone(vault.open_box(keys, slot, secret))
        # A box moved to another place does not open there.
        keys["boxes"]["recovery"] = keys["boxes"]["password"]
        self.assertIsNone(vault.open_box(keys, "recovery", PASSWORD))

    def test_while_locked_no_ai_or_device_gets_in(self):
        self.own()
        with db.use_space(self.instance.database):
            reader, writer = access.issue("虚构助手", "reader"), access.issue("虚构设备", "writer")
        web = self.enterContext(TestClient(create_app(self.instance), base_url=self.instance.url))
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        headers = {"Accept": "application/json, text/event-stream"}

        def codes():
            return [web.post("/mcp", json=call, headers={**headers, "Authorization": f"Bearer {reader}"}).status_code,
                    web.post("/api/inbox/training", json={}, headers={"Authorization": f"Bearer {writer}"}).status_code]

        self.assertEqual(codes()[0], 200)
        open_instance(self.path, "private")  # a restart
        self.assertEqual(codes(), [503, 503])
        with self.assertRaises(db.Locked), db.use_space(self.instance.database), db.transaction():
            pass
        self.assertFalse(accounts.check_password(self.instance, "someone-else", PASSWORD))
        self.assertTrue(db.is_locked(self.instance.database))
        self.assertTrue(accounts.check_password(self.instance, "owner", PASSWORD))
        self.assertEqual(codes()[0], 200)

    def test_a_crash_during_setup_loses_nothing(self):
        # Stopped before the owner was stored: the setup key still works.
        with patch.object(accounts, "hashed", side_effect=RuntimeError("fictional power cut")), self.assertRaises(RuntimeError):
            self.own()
        self.instance = open_instance(self.path, "private")
        self.assertFalse(accounts.owner_exists(self.instance))
        # Stopped after the owner was stored, before the setup key's box was removed.
        real, calls = vault.write, []

        def stop(folder, keys):
            calls.append(keys)
            if len(calls) == 2:
                raise RuntimeError("fictional power cut")
            real(folder, keys)

        with patch.object(vault, "write", stop), self.assertRaises(RuntimeError):
            self.own()
        self.instance = open_instance(self.path, "private")
        self.assertIsNone(self.own())  # The setup key makes no second owner. Trying it only finishes the clean-up.
        self.assertTrue(accounts.owner_exists(self.instance))
        self.assertTrue(accounts.check_password(self.instance, "owner", PASSWORD))

    def test_damaged_missing_or_swapped_key_files_are_refused(self):
        self.own()
        path = self.instance.database.parent / vault.KEY_FILE
        good = path.read_text(encoding="utf-8")
        keys = json.loads(good)
        weak = {**keys, "boxes": {"password": {**keys["boxes"]["password"], "n": 2}}}
        for content in ("", "[]", "{", good[:-40], json.dumps(weak), json.dumps({**keys, "boxes": {}})):
            with self.subTest(content=content[:20]):
                path.write_text(content, encoding="utf-8")
                with self.assertRaises(InstanceError):
                    open_instance(self.path, "private")
        path.unlink()
        with self.assertRaisesRegex(InstanceError, "keys.json"):
            open_instance(self.path, "private")
        # A half-written new file next to the good one does no harm.
        path.write_text(good, encoding="utf-8")
        path.with_name(vault.NEW_KEY_FILE).write_text("{", encoding="utf-8")
        self.assertTrue(accounts.check_password(open_instance(self.path, "private"), "owner", PASSWORD))
        # The right key with another instance's name is not accepted either.
        path.write_text(json.dumps({**keys, "identifier": "0" * 24}), encoding="utf-8")
        with self.assertRaises(InstanceError):
            accounts.check_password(open_instance(self.path, "private"), "owner", PASSWORD)

    def test_a_backup_opens_with_its_own_password_after_a_change(self):
        recovery = self.own()
        backup.save(self.path, self.root / "saved", recovery)
        self.assertIsNone(backup.renew(self.path, recovery, "another-long-password"))
        with self.assertRaisesRegex(InstanceError, "不对"):
            backup.save(self.path, self.root / "refused", PASSWORD)
        backup.restore(self.root / "saved", self.root / "back", PASSWORD)
        self.assertTrue(accounts.check_password(open_instance(self.root / "back", "private"), "owner", PASSWORD))

    def test_old_readable_data_needs_its_password_and_leaves_no_readable_copy(self):
        database = old_format.make(self.root / "old", 6, "owner", PASSWORD)
        with db.use_space(database):
            news.create_local_item(MARK, "虚构")
        with self.assertRaisesRegex(InstanceError, "密码不对"):
            backup.save(self.root / "old", self.root / "refused", "wrong-password")
        self.assertFalse((self.root / "refused").exists())
        backup.save(self.root / "old", self.root / "saved", PASSWORD)
        backup.restore(self.root / "saved", self.root / "new", PASSWORD)
        for folder in ("saved", "new"):
            for content in self.files(self.root / folder).values():
                self.assertNotIn(MARK.encode(), content)
        restored = open_instance(self.root / "new", "private")
        self.assertTrue(accounts.check_password(restored, "owner", PASSWORD))
        with closing(db.connect(restored.database)) as conn:
            self.assertEqual(conn.execute("SELECT title FROM news_items").fetchall(), [(MARK,)])


if __name__ == "__main__":
    unittest.main()
