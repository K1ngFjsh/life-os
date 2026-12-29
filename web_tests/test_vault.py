"""L8: what is on the disk, who can open it, and what happens after a crash. Fictional data only."""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3 as plain_sqlite  # what any other program on the computer would use
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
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

    def quick(self):
        """Cheap locks, for tests that open many of them."""
        start, stop = old_format.quick_locks()
        start()
        self.addCleanup(stop)
        self.path = self.root / "quick"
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
        key = vault.open_box(keys["boxes"], "password", PASSWORD)
        self.assertEqual(len(key), 32)
        self.assertEqual(vault.open_box(keys["boxes"], "recovery", recovery.lower().replace("-", " ")), key)
        for slot, secret in (("password", PASSWORD + " "), ("password", recovery), ("recovery", PASSWORD),
                             ("recovery", vault.recovery_key()), ("setup", self.claim)):
            self.assertIsNone(vault.open_box(keys["boxes"], slot, secret))
        # A box moved to another place does not open there.
        keys["boxes"]["recovery"] = keys["boxes"]["password"]
        self.assertIsNone(vault.open_box(keys["boxes"], "recovery", PASSWORD))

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

    def restart(self):
        self.instance = open_instance(self.path, "private")

    def test_setup_makes_everything_from_before_it_worthless(self):
        before = self.root / "before"
        shutil.copytree(self.path, before)
        first = vault.open_box(vault.read(before / "instance")["boxes"], "setup", self.claim)
        self.assertTrue(vault.opens(self.instance.database, first))
        self.own()
        self.assertFalse(vault.opens(self.instance.database, first))
        # An older key file that comes back is refused, and changes nothing.
        path, good = self.instance.database.parent / vault.KEY_FILE, vault.read(self.instance.database.parent)
        shutil.copyfile(before / "instance" / vault.KEY_FILE, path)
        old = path.read_bytes()
        self.restart()
        with self.assertRaisesRegex(vault.VaultError, "不是同一份"):
            self.own()
        self.assertEqual(path.read_bytes(), old)
        vault.write(path.parent, good)
        self.restart()
        self.assertTrue(accounts.check_password(self.instance, "owner", PASSWORD))

    def test_setup_goes_on_after_a_stop_at_any_step(self):
        self.quick()
        real_write, real_change, real_unlink = vault.write, vault.change_key, Path.unlink

        def stop(*args, **more):
            raise RuntimeError("fictional power cut")

        def stop_after_change(*args):
            real_change(*args)
            stop()

        def stop_at_last_write(folder, keys):
            real_write(folder, keys) if "next" in keys else stop()

        def stop_before_rekey(folder, keys):
            real_write(folder, keys)
            stop()

        steps = {"the first write": (vault, "write", stop), "the change of key": (vault, "write", stop_before_rekey),
                 "the owner": (vault, "change_key", stop_after_change), "the last write": (vault, "write", stop_at_last_write)}
        for number, (step, (module, name, act)) in enumerate(steps.items()):
            with self.subTest(before=step):
                self.path = self.root / str(number)
                self.restart()
                self.claim = self.instance.claim_file.read_text(encoding="ascii").strip()
                with patch.object(module, name, act), self.assertRaises(RuntimeError):
                    self.own()
                self.restart()
                self.assertFalse(accounts.owner_exists(self.instance))
                if step in ("the owner", "the last write"):
                    with self.assertRaisesRegex(vault.VaultError, "上次用的密码"):
                        accounts.claim_owner(self.instance, self.claim, "owner", "another-long-password")
                recovery = self.own()
                self.assertTrue(recovery)
                self.restart()
                self.assertTrue(accounts.check_password(self.instance, "owner", PASSWORD))
                keys = vault.read(self.instance.database.parent)
                self.assertTrue(vault.opens(self.instance.database, vault.open_box(keys["boxes"], "recovery", recovery)))

    def test_a_change_of_password_can_stop_anywhere(self):
        self.quick()
        real_write, real_change = vault.write, vault.change_key

        def stop(*args, **more):
            raise RuntimeError("fictional power cut")

        def stop_after(*args):
            real_change(*args)
            stop()

        def stop_before_rekey(folder, keys):
            real_write(folder, keys)
            stop()

        for name, act, works in (("write", stop, PASSWORD), ("write", stop_before_rekey, PASSWORD), ("change_key", stop_after, "another-long-password")):
            with self.subTest(works=works, step=act.__name__):
                self.path = self.root / act.__name__
                self.restart()
                self.claim = self.instance.claim_file.read_text(encoding="ascii").strip()
                self.own()
                with patch.object(vault, name, act), self.assertRaises(RuntimeError):
                    backup.renew(self.path, PASSWORD, "another-long-password")
                backup.save(self.path, self.root / (act.__name__ + "-saved"), works)
                for password in (PASSWORD, "another-long-password"):
                    self.restart()
                    self.assertEqual(accounts.check_password(self.instance, "owner", password), password == works)
                self.assertNotIn("next", vault.read(self.instance.database.parent))
                self.assertTrue(accounts.check_password(self.instance, "owner", works))  # The password inside the database follows.

    def test_a_real_kill_while_the_key_changes(self):
        self.own()
        with db.use_space(self.instance.database), db.transaction() as conn:
            conn.executemany("INSERT INTO cards (name, due_day, created_at, updated_at) VALUES (?, 1, '', '')", [(MARK * 40 + str(n),) for n in range(8000)])
        code = f"from app import backup; print('go', flush=True); backup.renew({str(self.path)!r}, {PASSWORD!r}, 'another-long-password')"
        for number, delay in enumerate((0.9, 1.0, 1.1, 1.2, 1.4)):
            copy = self.root / f"kill-{number}"
            shutil.copytree(self.path, copy)
            running = subprocess.Popen([sys.executable, "-B", "-c", code.replace(str(self.path), str(copy))], stdout=subprocess.PIPE,
                                       cwd=Path(__file__).resolve().parents[1])
            running.stdout.readline()
            time.sleep(delay)
            running.kill()
            running.communicate()
            instance = open_instance(copy, "private")
            passwords = [accounts.check_password(open_instance(copy, "private"), "owner", word) for word in (PASSWORD, "another-long-password")]
            self.assertEqual(sum(passwords), 1)
            accounts.check_password(instance, "owner", PASSWORD) or accounts.check_password(instance, "owner", "another-long-password")
            with closing(db.connect(instance.database)) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM cards").fetchone()[0], 8000)
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchall(), [("ok",)])

    def test_a_busy_database_refuses_the_change_and_keeps_the_password(self):
        self.own()
        with closing(db.connect(self.instance.database)) as other:
            other.execute("PRAGMA journal_mode = WAL")
            other.execute("BEGIN IMMEDIATE")
            before = vault.read(self.instance.database.parent)
            with self.assertRaises(Exception):
                backup.renew(self.path, PASSWORD, "another-long-password")
            self.assertEqual(vault.read(self.instance.database.parent), before)
        self.restart()
        self.assertTrue(accounts.check_password(self.instance, "owner", PASSWORD))

    def test_keys_cannot_change_while_the_server_runs(self):
        self.own()
        before = vault.read(self.instance.database.parent)
        command = [sys.executable, "-B", "-m", "app.server", "serve", "--port", "18437", "--data-dir", str(self.path)]
        checkout = Path(__file__).resolve().parents[1]
        server = subprocess.Popen(command, stdout=subprocess.PIPE, cwd=checkout)
        try:
            self.assertIn(b"LIFE-OS private", server.stdout.readline())
            with self.assertRaisesRegex(InstanceError, "请先停止"):
                backup.renew(self.path, PASSWORD, "another-long-password")
            second = subprocess.run(command, capture_output=True, cwd=checkout, timeout=30)
            self.assertEqual(second.returncode, 2)
            backup.save(self.path, self.root / "while-running", PASSWORD)  # A backup only reads the keys.
            self.assertEqual(vault.read(self.instance.database.parent), before)
        finally:
            server.kill()
            server.communicate()
        backup.renew(self.path, PASSWORD, "another-long-password")  # The lock ends with the process, even after a kill.
        with vault.hold(self.instance.database.parent), self.assertRaisesRegex(InstanceError, "请先停止"):
            backup.renew(self.path, "another-long-password", None)

    def test_sign_ins_at_the_same_moment_leave_one_recovery_key_that_works(self):
        self.quick()
        self.own()
        self.restart()

        def sign_in(_):
            self.assertTrue(accounts.check_password(self.instance, "owner", PASSWORD))
            return accounts.new_recovery(self.instance, PASSWORD)

        with ThreadPoolExecutor(8) as pool:
            shown = list(pool.map(sign_in, range(24)))
        folder = self.instance.database.parent
        self.assertEqual(sum(vault.open_box(vault.read(folder)["boxes"], "recovery", key) is not None for key in shown), 1)
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(sum(pool.map(lambda key: vault.confirm(folder, key), shown)), 1)
        keys = vault.read(folder)
        with self.assertRaisesRegex(vault.VaultError, "刚刚被改动过"):
            vault.update(folder, {**keys, "confirmed": False}, keys)

    def test_a_stopped_change_or_a_full_disk_says_what_to_do(self):
        self.quick()
        self.own()
        self.restart()
        key, keys = vault.find(self.instance.database, PASSWORD, ("password",))
        with patch.object(vault, "opens", return_value=False), self.assertRaisesRegex(vault.VaultError, "硬盘空间"):
            vault.change_key(self.instance.database, key, keys, bytes(32), keys["boxes"])
        with patch.object(db, "connect") as connect, self.assertRaisesRegex(vault.VaultError, "用密码登录一次"):
            connect.return_value.execute.side_effect = plain_sqlite.OperationalError("attempt to write a readonly database")
            with patch.object(vault, "sqlite3", plain_sqlite):
                vault.opens(self.instance.database, key, mode="ro")

    def test_an_unconfirmed_recovery_key_is_replaced_at_the_next_sign_in(self):
        lost = self.own()
        self.restart()
        web = self.enterContext(TestClient(create_app(self.instance), base_url=self.instance.url))

        def sign_in():
            token = re.search(r'name="csrf" value="([^"]+)"', web.get("/login").text).group(1)
            return web.post("/login", data={"csrf": token, "username": "owner", "password": PASSWORD}, follow_redirects=False)

        page = sign_in()
        shown = re.search(r'class="recovery-key">([^<]+)<', page.text).group(1)
        self.assertIn("作废", page.text)
        keys = vault.read(self.instance.database.parent)
        self.assertIsNone(vault.open_box(keys["boxes"], "recovery", lost))
        self.assertIsNotNone(vault.open_box(keys["boxes"], "recovery", shown))
        token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
        self.assertEqual(web.post("/recovery-saved", data={"csrf": token, "recovery": lost}, follow_redirects=False).status_code, 409)
        self.assertFalse(vault.read(self.instance.database.parent)["confirmed"])  # a page from before must not vouch for the new key
        self.assertEqual(web.post("/recovery-saved", data={"csrf": token, "recovery": shown}, follow_redirects=False).status_code, 303)
        web.cookies.clear()
        self.assertEqual(sign_in().status_code, 303)
        self.assertEqual(vault.read(self.instance.database.parent)["boxes"], keys["boxes"])

    def test_damaged_missing_or_swapped_key_files_are_refused(self):
        recovery = self.own()
        path = self.instance.database.parent / vault.KEY_FILE
        good = path.read_text(encoding="utf-8")
        keys = json.loads(good)
        weak = {**keys, "boxes": {"password": {**keys["boxes"]["password"], "n": 2}}}
        odd = [{**keys, "boxes": {**keys["boxes"], "recovery": {**keys["boxes"]["recovery"], part: value}}}
               for part, value in (("salt", 5), ("box", "%%"), ("nonce", ""), ("n", "131072"), ("r", 8.0))]
        for content in ("", "[]", "{", good[:-40], *map(json.dumps, (weak, {**keys, "boxes": {}}, {**keys, "boxes": {"password": keys["boxes"]["password"]}}, *odd))):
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
        path.with_name(vault.NEW_KEY_FILE).chmod(0o666)
        vault.confirm(path.parent, recovery)
        if os.name != "nt":  # Windows has no such permission bits.
            self.assertEqual(path.stat().st_mode & 0o077, 0)
        path.with_name(vault.NEW_KEY_FILE).write_text("{", encoding="utf-8")
        self.assertTrue(accounts.check_password(open_instance(self.path, "private"), "owner", PASSWORD))
        # The right key with another instance's name is not accepted either.
        path.write_text(json.dumps({**keys, "identifier": "0" * 24}), encoding="utf-8")
        with self.assertRaises(InstanceError):
            accounts.check_password(open_instance(self.path, "private"), "owner", PASSWORD)

    def test_old_secrets_open_old_backups_only(self):
        self.quick()
        recovery = self.own()
        backup.save(self.path, self.root / "saved", recovery)
        for password in ("another-long-password", None):  # a new password, then only a new recovery key
            newer = backup.renew(self.path, recovery if password else "another-long-password", password)
            with self.assertRaisesRegex(InstanceError, "不对"):
                backup.save(self.path, self.root / "refused", recovery)
            recovery = newer
        # Not even a key file from the backup opens the database of today.
        old = vault.open_box(vault.read(self.root / "saved" / backup.ARCHIVE)["boxes"], "password", PASSWORD)
        self.assertFalse(vault.opens(self.instance.database, old))
        with self.assertRaisesRegex(InstanceError, "不对"):
            backup.save(self.path, self.root / "refused", PASSWORD)
        self.restart()
        self.assertTrue(accounts.check_password(self.instance, "owner", "another-long-password"))
        backup.save(self.path, self.root / "saved-2", recovery)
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
