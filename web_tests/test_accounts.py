"""Account, instance lifecycle and browser-boundary checks using disposable data."""
from __future__ import annotations

import os
import re
import secrets
import subprocess
import tempfile
import unittest
from contextlib import chdir, closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import db
from app.instance import InstanceError, local_path, open_instance
from app.main import create_app


class AccountsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.password = secrets.token_urlsafe(32)

    def browser(self, instance):
        return self.enterContext(TestClient(create_app(instance), base_url=instance.url))

    def csrf(self, client, path):
        page = client.get(path)
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers["referrer-policy"], "same-origin")
        field = re.search(r'name="csrf" value="([a-f0-9]{64})"', page.text)
        self.assertIsNotNone(field)
        return field.group(1)

    @staticmethod
    def shown(response):
        return re.search(r'class="recovery-key">([^<]+)<', response.text).group(1)

    def setup_account(self, client, instance):
        fields = {"csrf": self.csrf(client, "/setup"), "username": "Fictional Owner",
                  "password": self.password, "claim": instance.claim_file.read_text(encoding="ascii").strip()}
        response = client.post("/setup", data=fields, headers={"Origin": instance.url}, follow_redirects=False)
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.text, r'class="recovery-key">([A-Z2-7]{4}-){7}[A-Z2-7]{4}<')
        token = re.search(r'name="csrf" value="([a-f0-9]{64})"', response.text).group(1)
        saved = client.post("/recovery-saved", data={"csrf": token, "recovery": self.shown(response)}, headers={"Origin": instance.url}, follow_redirects=False)
        self.assertEqual(saved.headers["location"], "/")
        return response

    def test_after_a_restart_the_owner_signs_in_once_and_sign_out_revokes_it(self):
        path = self.root / "private"
        instance = open_instance(path, "private")
        visitor = self.browser(instance)
        self.assertEqual(visitor.get("/", follow_redirects=False).headers["location"], "/setup")
        self.setup_account(visitor, instance)
        self.assertFalse(instance.claim_file.exists())
        with closing(db.connect(instance.database)) as conn:
            row = conn.execute("SELECT username, length(salt), length(password_hash) FROM instance_owner").fetchone()
            self.assertEqual(row, ("Fictional Owner", 16, 32))
        reopened = open_instance(path, "private")
        client = self.browser(reopened)
        client.cookies.update(visitor.cookies)
        self.assertEqual(client.get("/", follow_redirects=False).headers["location"], "/login")
        self.assertIn("锁上", client.get("/login").text)
        fields = {"username": "Fictional Owner", "password": self.password + "x", "csrf": self.csrf(client, "/login")}
        self.assertEqual(client.post("/login", data=fields).status_code, 401)
        self.assertTrue(db.is_locked(reopened.database))
        fields["password"] = self.password
        self.assertEqual(client.post("/login", data=fields, follow_redirects=False).status_code, 303)
        self.assertEqual(client.get("/", follow_redirects=False).status_code, 200)
        token = self.csrf(client, "/")
        signed_out = client.post("/logout", data={"csrf": token}, follow_redirects=False)
        self.assertEqual(signed_out.status_code, 303)
        self.assertEqual(client.get("/", follow_redirects=False).headers["location"], "/login")
        self.assertNotIn("锁上", client.get("/login").text)
        fields = {"username": "Fictional Owner", "password": self.password, "csrf": self.csrf(client, "/login")}
        signed_in = client.post("/login", data=fields, follow_redirects=False)
        self.assertEqual(signed_in.status_code, 303)
        self.assertEqual(client.get("/", follow_redirects=False).status_code, 200)
        self.assertEqual(client.get("/setup", follow_redirects=False).headers["location"], "/")

    def test_rejected_forms_leave_first_owner_unclaimed(self):
        instance = open_instance(self.root / "private", "private")
        client = self.browser(instance)
        token = self.csrf(client, "/setup")
        fields = {"username": "Made Up", "password": self.password,
                  "claim": instance.claim_file.read_text(encoding="ascii").strip()}
        self.assertEqual(client.post("/setup", data=fields).status_code, 403)
        self.assertEqual(client.post("/setup", data={**fields, "csrf": token},
                                     headers={"Origin": "null"}).status_code, 403)
        self.assertEqual(client.post("/setup", data={**fields, "csrf": token},
                                     headers={"Origin": "https://elsewhere.example"}).status_code, 403)
        self.assertEqual(client.post("/setup", data={**fields, "claim": "unused", "csrf": token}).status_code, 403)
        self.assertEqual(client.get("/", headers={"Host": "elsewhere.example"}).status_code, 400)
        self.assertEqual(client.get("/", follow_redirects=False).headers["location"], "/setup")

    def test_public_https_origin_supports_private_login_with_secure_cookies(self):
        instance = open_instance(self.root / "tls", "private", public_origin="https://life.example.test")
        client = self.browser(instance)
        client.headers["Host"] = "life.example.test:443"
        response = self.setup_account(client, instance)
        self.assertTrue(any("Secure" in value for value in response.headers.get_list("set-cookie")))
        self.assertEqual(client.get("/", follow_redirects=False).status_code, 200)
        self.assertEqual(client.get("http://life.example.test/", follow_redirects=False).status_code, 400)
        self.assertEqual(client.get("/", headers={"Host": "other.example.test"}).status_code, 400)

    def test_only_loopback_proxy_can_supply_the_https_scheme(self):
        instance = open_instance(self.root / "proxy", "private", public_origin="https://life.example.test")
        app = ProxyHeadersMiddleware(create_app(instance), trusted_hosts="127.0.0.1")
        for address, expected in (("127.0.0.1", 200), ("192.0.2.15", 400)):
            with self.subTest(address=address), TestClient(
                app, base_url="http://life.example.test", client=(address, 40000)
            ) as proxy:
                response = proxy.get("/setup", headers={"X-Forwarded-Proto": "https"})
                self.assertEqual(response.status_code, expected)
                if expected == 200:
                    self.assertTrue(any("Secure" in cookie for cookie in response.headers.get_list("set-cookie")))

    def test_claim_remains_consumed_if_the_local_key_file_cannot_be_removed(self):
        instance = open_instance(self.root / "cleanup", "private")
        client = self.browser(instance)
        unlink = Path.unlink

        def refuse(path, *args, **more):
            if path == instance.claim_file:
                raise PermissionError
            return unlink(path, *args, **more)

        with patch.object(Path, "unlink", refuse), self.assertLogs("app.accounts", level="WARNING"):
            self.setup_account(client, instance)
        self.assertTrue(instance.claim_file.exists())
        visitor = self.browser(instance)
        self.assertEqual(visitor.get("/setup", follow_redirects=False).headers["location"], "/login")
        with closing(db.connect(instance.database)) as conn:
            self.assertIsNone(conn.execute("SELECT claim_digest FROM instance_info").fetchone()[0])

    def test_readme_relative_paths_create_sibling_instances(self):
        checkout = self.root / "candidate"
        checkout.mkdir()
        with chdir(checkout):
            for mode in ("private", "demo"):
                name = "life-os-" + mode
                instance = open_instance(Path("..") / name, mode)
                self.assertEqual(instance.database.parent.parent, (self.root / name).resolve())
                self.assertTrue(instance.database.exists())

    def test_parent_traversal_into_the_source_and_network_paths_are_rejected(self):
        checkout = self.root / "candidate"
        checkout.mkdir()
        with patch("app.instance.APP", checkout / "app"), chdir(checkout):
            with self.assertRaises(InstanceError):
                open_instance("../candidate/inside", "private")
            self.assertFalse((checkout / "inside").exists())
        with self.assertRaises(InstanceError):
            local_path("//storage.example.test/demo")

    def test_a_parent_component_does_not_hide_a_directory_link(self):
        target = self.root / "real"
        target.mkdir()
        alias = self.root / "alias"
        try:
            alias.symlink_to(target, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
            # Use a local junction when Windows developer-mode symlinks are unavailable.
            subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", "alias", "real"],
                           cwd=self.root, check=True, capture_output=True)
        with self.assertRaises(InstanceError):
            open_instance(alias / ".." / "unused", "demo")
        self.assertFalse((self.root / "unused").exists())

    def test_unknown_directory_and_cross_mode_reuse_preserve_existing_contents(self):
        source = self.root / "existing"
        source.mkdir()
        sentinel = source / "manual-file.txt"
        sentinel.write_text("fictional marker", encoding="utf-8")
        with self.assertRaises(InstanceError):
            open_instance(source, "demo")
        self.assertEqual(list(source.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "fictional marker")
        private = open_instance(self.root / "real-mode", "private")
        with self.assertRaises(InstanceError):
            open_instance(self.root / "real-mode", "demo")
        self.assertFalse(private.database.read_bytes().startswith(b"SQLite format 3"))

    def test_failed_demo_is_not_installed_and_a_reopen_does_not_seed_again(self):
        directory = self.root / "demo"
        with patch("app.demo_data.seed_demo", side_effect=RuntimeError("fictional setup failure")):
            with self.assertRaises(RuntimeError):
                open_instance(directory, "demo")
        self.assertEqual(list(directory.iterdir()), [])
        instance = open_instance(directory, "demo")
        self.assertFalse(instance.claim_file.exists())
        with patch("app.demo_data.seed_demo", side_effect=AssertionError("unexpected second initialization")):
            reopened = open_instance(directory, "demo")
        self.assertEqual(instance.identifier, reopened.identifier)
        self.assertEqual(self.browser(reopened).get("/", follow_redirects=False).status_code, 200)
        for mode, origin in [("demo", "https://demo.example.test"), ("private", "http://life.example.test"),
                             ("private", "https://life.example.test/settings")]:
            with self.subTest(mode=mode, origin=origin), self.assertRaises(InstanceError):
                open_instance(self.root / "rejected", mode, public_origin=origin)
        self.assertFalse((self.root / "rejected").exists())
