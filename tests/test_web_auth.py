"""HTTP Basic Auth authentication and protected routes tests for 9RTKSync."""

import base64
import json
import os
import sqlite3
import tempfile
import urllib.error
import urllib.request
import unittest
from contextlib import closing

from nine_rtksync.config import Settings
from nine_rtksync.web import start_web_server


class TestWebAuth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmp_dir.name, "data.sqlite")
        with closing(sqlite3.connect(cls.db_path)) as conn, conn:
            conn.execute("CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, data TEXT, createdAt TEXT, updatedAt TEXT)")
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT, kind TEXT, models TEXT, createdAt TEXT, updatedAt TEXT)")

        cls.settings = Settings(
            db_path=cls.db_path,
            web_host="127.0.0.1",
            web_port=0,
            dashboard_user="admin",
            dashboard_password="testpassword",
        )
        cls.server = start_web_server(
            host=cls.settings.web_host,
            port=cls.settings.web_port,
            db_path=cls.settings.db_path,
            settings=cls.settings,
        )
        cls.settings.web_port = cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp_dir.cleanup()

    def test_healthz_unauthenticated(self):
        """The /healthz route must respond 200 OK without requiring authentication."""
        url = f"http://127.0.0.1:{self.settings.web_port}/healthz"
        with urllib.request.urlopen(url, timeout=3.0) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.read(), b"OK")

    def test_dashboard_rejects_without_auth(self):
        """Accessing root without credentials must return 401 Unauthorized with WWW-Authenticate."""
        url = f"http://127.0.0.1:{self.settings.web_port}/"
        try:
            urllib.request.urlopen(url, timeout=3.0)
            self.fail("Expected HTTPError 401")
        except urllib.error.HTTPError as e:
            with e:
                self.assertEqual(e.code, 401)
                self.assertIn("Basic", e.headers.get("WWW-Authenticate", ""))

    def test_dashboard_rejects_invalid_auth(self):
        """Access with invalid credentials must return 401."""
        url = f"http://127.0.0.1:{self.settings.web_port}/api/status"
        bad_token = base64.b64encode(b"admin:wrongpass").decode("utf-8")
        req = urllib.request.Request(url, headers={"Authorization": f"Basic {bad_token}"})
        try:
            urllib.request.urlopen(req, timeout=3.0)
            self.fail("Expected HTTPError 401")
        except urllib.error.HTTPError as e:
            with e:
                self.assertEqual(e.code, 401)

    def test_dashboard_accepts_valid_auth(self):
        """Access with valid credentials must return 200 OK."""
        url = f"http://127.0.0.1:{self.settings.web_port}/api/status"
        valid_token = base64.b64encode(b"admin:testpassword").decode("utf-8")
        req = urllib.request.Request(url, headers={"Authorization": f"Basic {valid_token}"})
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(data["status"], "online")
            self.assertEqual(data["currentUser"], "admin")

    def test_login_cookie_with_x_forwarded_proto_includes_secure(self):
        """When behind an HTTPS reverse proxy (X-Forwarded-Proto: https), cookies must be Secure."""
        import http.client
        import urllib.parse
        conn = http.client.HTTPConnection("127.0.0.1", self.settings.web_port, timeout=3.0)
        body = urllib.parse.urlencode({"username": "admin", "password": "testpassword"})
        conn.request("POST", "/login", body=body, headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Forwarded-Proto": "https",
        })
        resp = conn.getresponse()
        self.assertEqual(resp.status, 302)
        cookie = resp.headers.get("Set-Cookie", "")
        self.assertIn("; Secure", cookie)
        conn.close()

    def test_login_cookie_without_x_forwarded_proto_no_secure(self):
        """When accessed over local plain HTTP without reverse proxy, cookies omit Secure."""
        import http.client
        import urllib.parse
        conn = http.client.HTTPConnection("127.0.0.1", self.settings.web_port, timeout=3.0)
        body = urllib.parse.urlencode({"username": "admin", "password": "testpassword"})
        conn.request("POST", "/login", body=body, headers={
            "Content-Type": "application/x-www-form-urlencoded",
        })
        resp = conn.getresponse()
        self.assertEqual(resp.status, 302)
        cookie = resp.headers.get("Set-Cookie", "")
        self.assertNotIn("Secure", cookie)
        conn.close()


if __name__ == "__main__":
    unittest.main()

