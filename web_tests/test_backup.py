"""Back up only temporary private instances containing fictional account and business data."""

import io
import re
import secrets
import shutil
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import accounts, backup, db, vault
from app.engine import sqlite3
from app.demo_data import seed_demo
from app.instance import InstanceError, open_instance
from app.main import create_app
from app.modules.news import repo as news


TABLES = ("bottles", "restaurants", "trips", "remind_items", "cards", "signal_days", "news_items")


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source = self.root / "life-os-private"
        self.archive = self.root / "life-os-backup-01"
        self.target = self.root / "life-os-restored"
        self.instance = open_instance(self.source, "private")
        self.password = secrets.token_urlsafe(18)

    def claim(self):
        key = self.instance.claim_file.read_text(encoding="ascii").strip()
        recovery = accounts.claim_owner(self.instance, key, "fictional-owner", self.password)
        self.assertTrue(recovery)
        vault.confirm(self.instance.database.parent, recovery)

    def login(self, client, instance):
        response = client.get("/login")
        self.assertEqual(response.status_code, 200)
        token = re.search(r'name="csrf" value="([^"]+)"', response.text)
        self.assertIsNotNone(token)
        response = client.post("/login", headers={"Origin": instance.url}, data={
            "username": "fictional-owner", "password": self.password, "csrf": token.group(1)
        }, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(client.get("/").status_code, 200)

    def test_live_wal_snapshot_restores_data_and_login_without_reusing_sessions(self):
        self.claim()
        original = self.enterContext(TestClient(create_app(self.instance), base_url=self.instance.url))
        self.login(original, self.instance)
        with closing(db.connect(self.instance.database)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("PRAGMA wal_autocheckpoint=0")
            with writer:
                seed_demo(writer)
            with db.use_space(self.instance.database):
                nid = news.create_local_item("琉璃树屋季报", "这是一条在快照前保存的虚构记录。")
            self.assertTrue(Path(str(self.instance.database) + "-wal").is_file())
            before = {name: writer.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall() for name in TABLES}
            self.assertTrue(all(before.values()))
            writer.execute("UPDATE news_items SET summary='uncommitted revision' WHERE id=?", (nid,))
            backup.save(self.source, self.archive, self.password)
            writer.rollback()
            with writer:
                writer.execute("UPDATE news_items SET summary='later committed revision' WHERE id=?", (nid,))
            backup.restore(self.archive, self.target, self.password)
            self.assertEqual(writer.execute("SELECT summary FROM news_items WHERE id=?", (nid,)).fetchone()[0],
                             "later committed revision")
        restored = open_instance(self.target, "private")
        self.assertNotEqual(restored.identifier, self.instance.identifier)
        self.assertNotEqual(restored.csrf_key, self.instance.csrf_key)
        self.assertFalse(restored.claim_file.exists())
        self.assertTrue(accounts.check_password(restored, "fictional-owner", self.password))
        with closing(db.connect(restored.database)) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM instance_sessions").fetchone()[0], 0)
            self.assertEqual(before, {
                name: conn.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall() for name in TABLES
            })
        recovered = self.enterContext(TestClient(create_app(restored), base_url=restored.url))
        recovered.cookies.update(original.cookies)
        self.assertEqual(recovered.get("/", follow_redirects=False).headers["location"], "/login")
        self.login(recovered, restored)
        self.assertEqual(original.get("/", follow_redirects=False).status_code, 200)

    def test_excludes_unclaimed_or_demo_instances_and_existing_destinations(self):
        with self.assertRaises(InstanceError):
            backup.save(self.source, self.archive, self.password)
        self.assertFalse(self.archive.exists())
        demo = self.root / "demo"
        open_instance(demo, "demo")
        with self.assertRaises(InstanceError):
            backup.save(demo, self.archive, self.password)
        self.assertFalse(self.archive.exists())
        self.claim()
        with self.assertRaises(InstanceError):
            backup.save(self.source, self.source / "archive", self.password)
        unrelated = self.root / "existing-target"
        unrelated.mkdir()
        sentinel = unrelated / "keep"
        sentinel.write_text("untouched", encoding="utf-8")
        with self.assertRaises(InstanceError):
            backup.save(self.source, unrelated, self.password)
        backup.save(self.source, self.archive, self.password)
        with self.assertRaises(InstanceError):
            backup.restore(self.archive, unrelated, self.password)
        with self.assertRaises(InstanceError):
            backup.restore(self.archive, self.source, self.password)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "untouched")

    def test_invalid_archive_leaves_no_published_destination(self):
        self.claim()
        backup.save(self.source, self.archive, self.password)
        database = self.archive / backup.ARCHIVE / backup.SQLITE_FILE
        key = vault.open_box(vault.read(database.parent)["boxes"], "password", self.password)
        with closing(db.connect(database, key=key)) as conn, conn:
            conn.execute("PRAGMA application_id=0")
        with self.assertRaises(InstanceError):
            backup.restore(self.archive, self.target, self.password)
        self.assertFalse(self.target.exists())
        self.assertTrue(self.instance.database.exists())
        with closing(db.connect(database, key=key)) as conn, conn:
            conn.execute(f"PRAGMA application_id={backup.APPLICATION_ID}")
            conn.execute("DROP TABLE news_report_delivery")
        with self.assertRaises(InstanceError):
            backup.restore(self.archive, self.target, self.password)
        self.assertFalse(self.target.exists())

    def test_rejects_directory_aliases(self):
        self.claim()
        alias = self.root / "alias"
        try:
            alias.symlink_to(self.source, target_is_directory=True)
        except OSError:
            self.skipTest("This account cannot create symbolic links.")
        with self.assertRaises(InstanceError):
            backup.save(alias, self.archive, self.password)
        with self.assertRaises(InstanceError):
            backup.save(self.source, alias / "child", self.password)
        with self.assertRaises(InstanceError):
            backup.save(self.source, alias / ".." / "aliased-destination", self.password)
        self.assertFalse(self.archive.exists())

    def test_a_terminal_without_chinese_still_shows_the_recovery_key(self):
        self.claim()
        shown = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")  # what a pipe gets on an English Windows
        with (patch.object(sys, "argv", ["backup", "new-recovery-key", str(self.source)]), patch.object(sys, "stdout", shown),
              patch.object(sys, "stdin", io.StringIO(self.password + "\n"))):
            backup.main()
        recovery = re.search(rb"([A-Z2-7]{4}-){7}[A-Z2-7]{4}", shown.buffer.getvalue()).group().decode()
        keys = vault.read(self.instance.database.parent)
        self.assertTrue(keys["confirmed"])
        self.assertIsNotNone(vault.open_box(keys["boxes"], "recovery", recovery))

    def test_readme_backup_paths_from_a_checkout_beside_the_private_instance(self):
        self.claim()
        checkout = self.root / "life-os"
        package = checkout / "app"
        source_package = Path(__file__).resolve().parents[1] / "app"
        names = ("__init__", "backup", "db", "engine", "instance", "owner", "places", "vault")
        files = [Path(name + ".py") for name in names] + [Path("core/schema.sql")]
        files.extend(Path("modules") / name / "schema.sql" for name in backup.MODULES)
        for relative in files:
            destination = package / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_package / relative, destination)

        def run(*args, typed=None):
            # The password goes in by keyboard or pipe and never appears in the command.
            return subprocess.run(
                [sys.executable, "-B", "-E", "-m", "app.backup", *args],
                cwd=checkout, capture_output=True, check=False, timeout=30, input=(typed or self.password + "\n").encode(),
            )

        source = "../life-os-private"
        archive = "../life-os-backup-01"
        restored = "../life-os-restored"
        for args in (("save", source, archive), ("restore", archive, restored)):
            result = run(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
        instance = open_instance(self.target, "private")
        self.assertTrue(accounts.check_password(instance, "fictional-owner", self.password))

        self.assertNotEqual(run("save", source, "../refused", typed="wrong-password\n").returncode, 0)
        self.assertFalse((self.root / "refused").exists())

        # The recovery key can be renewed with the password, and a forgotten password replaced with the recovery key.
        result = run("new-recovery-key", restored)
        recovery = re.search(rb"([A-Z2-7]{4}-){7}[A-Z2-7]{4}", result.stdout).group().decode()
        self.assertEqual(run("new-password", restored, typed="wrong-one\nanother-long-password\n").returncode, 1)
        self.assertEqual(run("new-password", restored, typed=recovery.lower().replace("-", " ") + "\nanother-long-password\n").returncode, 0)
        instance = open_instance(self.target, "private")
        self.assertFalse(accounts.check_password(instance, "fictional-owner", self.password))
        self.assertTrue(accounts.check_password(instance, "fictional-owner", "another-long-password"))

        other = self.root / "another-instance"
        open_instance(other, "private")
        for target in ("../life-os/inside-source", "../life-os-private/within-instance",
                       "../another-instance/nested-backup", "../life-os-backup-01/other"):
            with self.subTest(target=target):
                self.assertNotEqual(run("save", source, target).returncode, 0)
                self.assertFalse((checkout / target).exists())
