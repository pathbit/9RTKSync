"""Attack surface tests of the dashboard: CSRF on the actions and secret leaks in the API."""

import base64
import json
import os
import sqlite3
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from contextlib import closing

from nine_rtksync.config import Settings
from nine_rtksync.prefs import get_preference
from nine_rtksync import web as web_server


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Does not follow the 303: the test needs to see the response, not the destination."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


ACCESS_TOKEN = "ya29.ACCESS-SECRET-THAT-MUST-NOT-LEAK"
REFRESH_TOKEN = "1//REFRESH-SECRET-THAT-MUST-NOT-LEAK"
API_KEY = "sk-KEY-SECRET-THAT-MUST-NOT-LEAK"


class TestWebSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmp_dir.name, "data.sqlite")
        with closing(sqlite3.connect(cls.db_path)) as conn, conn:
            conn.execute(
                "CREATE TABLE providerConnections ("
                "id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
                "createdAt TEXT, updatedAt TEXT, data TEXT)"
            )
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT, models TEXT)")
            conn.execute(
                "INSERT INTO providerConnections VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "conn-1",
                    "google-antigravity",
                    "Antigravity",
                    "2026-09-12T00:00:00Z",
                    "2026-09-12T00:00:00Z",
                    json.dumps(
                        {
                            "accessToken": ACCESS_TOKEN,
                            "refreshToken": REFRESH_TOKEN,
                            "apiKey": API_KEY,
                            "expiresAt": int(time.time() * 1000) + 3_600_000,
                        }
                    ),
                ),
            )

        cls.settings = Settings(
            db_path=cls.db_path,
            web_host="127.0.0.1",
            web_port=0,
            dashboard_user="admin",
            dashboard_password="test-password",
        )
        cls.server = web_server.start_web_server(
            cls.settings.web_host, cls.settings.web_port, cls.db_path, router_url="", settings=cls.settings
        )
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp_dir.cleanup()

    def auth_header(self):
        raw = base64.b64encode(b"admin:test-password").decode()
        return {"Authorization": f"Basic {raw}"}

    def post(self, path, headers=None, body=b"lang=pt"):
        """Fires the POST without following the redirect, to inspect the response."""
        req = urllib.request.Request(f"{self.base_url}{path}", data=body, method="POST")
        for key, value in self.auth_header().items():
            req.add_header(key, value)
        for key, value in (headers or {}).items():
            req.add_header(key, value)

        opener = urllib.request.build_opener(NoRedirect)
        try:
            with opener.open(req, timeout=5) as resp:
                return resp.status, resp.headers.get("Location", "")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.headers.get("Location", "")

    def assertRejected(self, result):
        """The refusal returns the user to the dashboard with the notice, not to a raw error page."""
        status, location = result
        self.assertEqual(status, 303)
        self.assertIn("tone=danger", location)

    def assertAccepted(self, result):
        status, _ = result
        self.assertEqual(status, 303)

    # --- CSRF ---------------------------------------------------------------

    def test_cross_site_post_is_rejected(self):
        """Basic Auth goes along on a POST from another site; without this barrier it would be possible to
        change the dashboard password from a malicious page."""
        self.assertRejected(self.post("/actions/language", {"Sec-Fetch-Site": "cross-site"}))

    def test_same_site_post_is_rejected(self):
        """A subdomain is another origin too."""
        self.assertRejected(self.post("/actions/language", {"Sec-Fetch-Site": "same-site"}))

    def test_cross_origin_by_origin_header_is_rejected(self):
        """Old browser, without Sec-Fetch-Site: falls back to comparing Origin with Host."""
        self.assertRejected(self.post("/actions/language", {"Origin": "http://site-malicioso.example"}))

    def test_same_origin_post_is_accepted(self):
        self.assertAccepted(self.post("/actions/language", {"Sec-Fetch-Site": "same-origin"}))

    def test_a_rejected_post_changes_no_language_and_an_accepted_one_does(self):
        path = self.settings.get_prefs_path()
        self.assertAccepted(self.post("/actions/language", body=b"lang=es"))
        self.assertEqual(get_preference(path, "language"), "es")
        self.assertRejected(self.post("/actions/language", {"Sec-Fetch-Site": "cross-site"}))
        self.assertEqual(get_preference(path, "language"), "es")

    def test_direct_navigation_is_accepted(self):
        """Sec-Fetch-Site: none is the navigation typed in the address bar."""
        self.assertAccepted(self.post("/actions/language", {"Sec-Fetch-Site": "none"}))

    def test_matching_origin_is_accepted(self):
        self.assertAccepted(self.post("/actions/language", {"Origin": self.base_url}))

    def test_non_browser_client_is_accepted(self):
        """curl and scripts send neither of the two headers and have no session to hijack."""
        self.assertAccepted(self.post("/actions/language"))

    def test_csrf_guard_also_covers_the_json_endpoints(self):
        self.assertRejected(
            self.post("/api/change-password", {"Sec-Fetch-Site": "cross-site"}, b"{}")
        )

    def test_a_mismatched_origin_wins_over_a_friendly_fetch_site(self):
        """Origin is the strong evidence: checking Sec-Fetch-Site before it made an
        unexpected value from the browser refuse a legitimate POST of the dashboard itself."""
        self.assertRejected(
            self.post(
                "/actions/language",
                {"Origin": "http://site-malicioso.example", "Sec-Fetch-Site": "same-origin"},
            )
        )

    def test_a_matching_origin_wins_over_an_unexpected_fetch_site(self):
        self.assertAccepted(
            self.post("/actions/language", {"Origin": self.base_url, "Sec-Fetch-Site": "unexpected-value"})
        )

    # --- Secret leaks ------------------------------------------------------

    def test_api_status_never_returns_credentials(self):
        req = urllib.request.Request(f"{self.base_url}/api/status")
        for key, value in self.auth_header().items():
            req.add_header(key, value)
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = resp.read().decode("utf-8")

        for secret in (ACCESS_TOKEN, REFRESH_TOKEN, API_KEY):
            self.assertNotIn(secret, body)

        payload = json.loads(body)
        connection = payload["connections"][0]
        self.assertEqual(connection["id"], "conn-1")
        self.assertTrue(connection["isOAuth"])
        # The raw database row carries the tokens and cannot be serialized.
        for forbidden in ("accessToken", "refreshToken", "apiKey", "raw", "data"):
            self.assertNotIn(forbidden, connection)

    def test_dashboard_html_never_returns_credentials(self):
        req = urllib.request.Request(self.base_url + "/")
        for key, value in self.auth_header().items():
            req.add_header(key, value)
        with urllib.request.urlopen(req, timeout=5) as resp:
            page = resp.read().decode("utf-8")

        for secret in (ACCESS_TOKEN, REFRESH_TOKEN, API_KEY):
            self.assertNotIn(secret, page)

    def test_the_401_body_never_teaches_the_credentials(self):
        """The authentication response cannot teach the password to someone who has not signed in yet."""
        try:
            urllib.request.urlopen(f"{self.base_url}/", timeout=5)
            self.fail("should require authentication")
        except urllib.error.HTTPError as e:
            with e:
                self.assertEqual(e.code, 401)
                body = e.read().decode("utf-8", errors="replace").lower()

        for leak in ("pathbit", "admin /", "password", "senha"):
            self.assertNotIn(leak, body)

    def test_no_page_prints_a_live_credential(self):
        req = urllib.request.Request(self.base_url + "/")
        for key, value in self.auth_header().items():
            req.add_header(key, value)
        with urllib.request.urlopen(req, timeout=5) as resp:
            page = resp.read().decode("utf-8")
        # The banner explains that a password is missing without showing the factory one.
        self.assertNotIn("admin / pathbit", page)


class TestSecurityHeadersOnEveryResponse(unittest.TestCase):
    """Starts its own server: unittest orders the classes by name and this one runs
    before TestWebSecurity, which is the one that sets up the other fixture."""

    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmp_dir.name, "data.sqlite")
        with closing(sqlite3.connect(cls.db_path)) as conn, conn:
            conn.execute(
                "CREATE TABLE providerConnections ("
                "id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
                "createdAt TEXT, updatedAt TEXT, data TEXT)"
            )
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT, models TEXT)")
        cls.settings = Settings(
            db_path=cls.db_path,
            web_host="127.0.0.1",
            web_port=0,
            dashboard_user="admin",
            dashboard_password="test-password",
            validate_credentials=False,
        )
        cls.server = web_server.start_web_server(
            cls.settings.web_host, cls.settings.web_port, cls.db_path, router_url="", settings=cls.settings
        )
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp_dir.cleanup()

    """The security headers cannot apply only to the main page.

    Before this coverage they were emitted in a single place, that of the dashboard
    page. The body of the 401 and the updated credentials page are also HTML that the
    browser renders, and they went out without any of them; there was no
    Content-Security-Policy in any response.
    """

    REQUIRED_HEADERS = (
        "Referrer-Policy",
        "X-Content-Type-Options",
        "X-Frame-Options",
        "Content-Security-Policy",
    )

    def headers_of(self, path, authenticated=True):
        req = urllib.request.Request(f"{self.base_url}{path}")
        if authenticated:
            raw = base64.b64encode(b"admin:test-password").decode()
            req.add_header("Authorization", f"Basic {raw}")
        opener = urllib.request.build_opener(NoRedirect)
        try:
            with opener.open(req, timeout=5) as resp:
                return resp.headers
        except urllib.error.HTTPError as e:
            with e:
                return e.headers

    def test_the_dashboard_carries_every_header(self):
        headers = self.headers_of("/")
        for name in self.REQUIRED_HEADERS:
            self.assertIsNotNone(headers.get(name), f"{name} missing on /")

    def test_the_401_body_carries_every_header(self):
        """And the body the browser shows when ESC is pressed: it has to be protected."""
        headers = self.headers_of("/", authenticated=False)
        for name in self.REQUIRED_HEADERS:
            self.assertIsNotNone(headers.get(name), f"{name} missing on the 401")

    def test_the_credentials_updated_page_carries_every_header(self):
        headers = self.headers_of("/credentials-updated", authenticated=False)
        for name in self.REQUIRED_HEADERS:
            self.assertIsNotNone(headers.get(name), f"{name} missing on the notice")

    def test_the_json_endpoint_carries_every_header(self):
        headers = self.headers_of("/api/status")
        for name in self.REQUIRED_HEADERS:
            self.assertIsNotNone(headers.get(name), f"{name} missing on /api/status")

    def test_the_policy_allows_exactly_the_origins_the_page_uses(self):
        csp = self.headers_of("/").get("Content-Security-Policy")
        # Bootstrap and the icons come from jsDelivr; the fonts, from Google.
        self.assertIn("https://cdn.jsdelivr.net", csp)
        self.assertIn("https://fonts.gstatic.com", csp)
        # And nothing beyond that: no destination to exfiltrate to and no framing.
        self.assertIn("connect-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("form-action 'self'", csp)
        self.assertIn("base-uri 'none'", csp)

    def test_no_header_is_emitted_twice(self):
        """The helper cannot duplicate a header the route has already sent."""
        headers = self.headers_of("/")
        for name in self.REQUIRED_HEADERS:
            self.assertEqual(len(headers.get_all(name) or []), 1, f"{name} duplicated")


if __name__ == "__main__":
    unittest.main()
