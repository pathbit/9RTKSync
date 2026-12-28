"""Tests of the server-side rendering of the dashboard."""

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

from nine_rtksync import i18n
from nine_rtksync.config import Settings
from nine_rtksync.models import ConnectionRecord
from nine_rtksync import render, web as web_server


# Emoji ranges that cannot show up in the interface (the standard is an icon font).
def is_ui_emoji(char: str) -> bool:
    point = ord(char)
    return (
        0x1F300 <= point <= 0x1FAFF
        or 0x2600 <= point <= 0x27BF
        or 0x2B00 <= point <= 0x2BFF
        or 0x1F1E6 <= point <= 0x1F1FF
    )


def make_conn(provider: str, name: str, data: dict) -> ConnectionRecord:
    return ConnectionRecord(
        id=f"id-{provider}",
        provider=provider,
        name=name,
        created_at="2026-09-12T00:00:00Z",
        updated_at="2026-09-12T00:00:00Z",
        data_raw="",
        data=data,
    )


class TestRenderHelpers(unittest.TestCase):
    def test_ui_emoji_ranges_include_only_their_boundaries_and_interior(self):
        for first, last in ((0x1F300, 0x1FAFF), (0x2600, 0x27BF), (0x2B00, 0x2BFF), (0x1F1E6, 0x1F1FF)):
            with self.subTest(first=first):
                self.assertFalse(is_ui_emoji(chr(first - 1)))
                self.assertTrue(is_ui_emoji(chr(first)))
                self.assertTrue(is_ui_emoji(chr((first + last) // 2)))
                self.assertTrue(is_ui_emoji(chr(last)))
                self.assertFalse(is_ui_emoji(chr(last + 1)))

    def test_duration_formatting(self):
        self.assertEqual(render.format_duration(None), "Unlimited / N/A")
        self.assertEqual(render.format_duration(None, "en"), "Unlimited / N/A")
        self.assertEqual(render.format_duration(None, "pt"), i18n.translate("duration.unlimited", "pt"))
        self.assertEqual(render.format_duration(0), "Expired")
        self.assertEqual(render.format_duration(0, "en"), "Expired")
        self.assertEqual(render.format_duration(-5, "es"), i18n.translate("duration.expired", "es"))
        self.assertEqual(render.format_duration(45), "45s")
        self.assertEqual(render.format_duration(1440), "24 min")
        self.assertEqual(render.format_duration(3660), "1h 01min")
        self.assertEqual(render.format_duration(90000), "1d 1h")

    def test_every_health_status_has_a_badge_and_a_translation(self):
        """Pins the coupling: the model returns codes that render needs to know."""
        from nine_rtksync import i18n

        produced = {"active", "expiring_soon", "expired", "rate_limited", "no_expiration", "unknown"}
        self.assertEqual(produced - set(render.HEALTH_PRESENTATION), set())
        for status in produced:
            for lang in i18n.LANGUAGES:
                label = i18n.translate(f"health.{status}", lang)
                self.assertNotEqual(label, f"health.{status}", f"no translation: {status}/{lang}")
            self.assertNotIn("Unknown", render.health_badge(status, "en")) if status != "unknown" else None

    def test_health_badge_reflects_the_model_status(self):
        now_ms = int(time.time() * 1000)
        expired = make_conn("antigravity", "AG", {
            "accessToken": "t", "refreshToken": "r", "expiresAt": now_ms - 1000,
        })
        self.assertEqual(expired.health_status, "expired")
        self.assertIn("Expired", render.health_badge(expired.health_status, "en"))
        self.assertIn("text-bg-danger", render.health_badge(expired.health_status, "en"))

    def test_html_is_escaped(self):
        self.assertEqual(render.esc("<script>alert(1)</script>"), "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_refresh_reason_explains_why_nothing_was_renewed(self):
        """The real case: 24 min left with a 15 min margin is not refreshed — and that needs to be visible."""
        now_ms = int(time.time() * 1000)
        conn = make_conn("antigravity", "Google Antigravity Pro", {
            "accessToken": "tok",
            "refreshToken": "ref",
            "expiresAt": now_ms + (24 * 60 * 1000),
        })
        self.assertIn("Outside the 15 min margin", render.render_refresh_reason(conn, 900))
        self.assertIn("Outside the 15 min margin", render.render_refresh_reason(conn, 900, "en"))
        reason_pt = render.render_refresh_reason(conn, refresh_margin=900, lang="pt")
        # Everything before the time left: the margin and the announcement of the renewal.
        expected = i18n.translate("reason.outside_margin", "pt").split("{eta}")[0].format(margin=15)
        self.assertIn(expected, reason_pt)

    def test_refresh_reason_inside_margin(self):
        now_ms = int(time.time() * 1000)
        conn = make_conn("antigravity", "AG", {
            "accessToken": "tok", "refreshToken": "ref",
            "expiresAt": now_ms + (5 * 60 * 1000),
        })
        self.assertIn("Within the 15 min margin", render.render_refresh_reason(conn, 900))
        self.assertIn("Within the 15 min margin", render.render_refresh_reason(conn, 900, "en"))
        self.assertIn(i18n.translate("reason.inside_margin", "pt", margin=15),
                      render.render_refresh_reason(conn, 900, "pt"))

    def test_refresh_reason_for_expired_and_apikey(self):
        now_ms = int(time.time() * 1000)
        expired = make_conn("antigravity", "AG", {
            "accessToken": "t", "refreshToken": "r", "expiresAt": now_ms - 1000,
        })
        self.assertIn("expired", render.render_refresh_reason(expired, 900).lower())
        self.assertIn("expired", render.render_refresh_reason(expired, 900, "en").lower())

        apikey = make_conn("groq", "Groq", {"apiKey": "gsk-xxx"})
        self.assertIn("never expires", render.render_refresh_reason(apikey, 900))
        self.assertIn("never expires", render.render_refresh_reason(apikey, 900, "en"))
        self.assertIn(i18n.translate("reason.api_key", "pt"), render.render_refresh_reason(apikey, 900, "pt"))

    def test_local_instance_reason_reports_models(self):
        """The local Ollama needs to show up as local, with the models it serves."""
        local = make_conn("openai-compatible-chat-ollama-local", "Ollama Local Host", {
            "apiKey": "placeholder",
            "baseUrl": "http://localhost:11434/v1",
            "discoveredModels": ["llama3.2:3b", "qwen2.5-coder:7b"],
        })
        self.assertTrue(local.is_local)
        self.assertIn("2 model(s)", render.render_refresh_reason(local, 900))
        self.assertIn("2 model(s)", render.render_refresh_reason(local, 900, "en"))

    def test_unreachable_local_instance_is_reported(self):
        # What says that the instance did not answer is the probe, stored in
        # testStatus. An empty catalog alone does not prove any outage: a new
        # installation, up and with no model downloaded, answers 200 with an empty
        # list, and announcing it as unreachable contradicted the cycle itself.
        local = make_conn("ollama-local", "Ollama Local", {
            "apiKey": "k", "baseUrl": "http://localhost:11434/v1",
            "testStatus": "unreachable",
        })
        self.assertIn("did not answer", render.render_refresh_reason(local, 900))
        self.assertIn("did not answer", render.render_refresh_reason(local, 900, "en"))
        self.assertIn(i18n.translate("reason.local_unreachable", "pt"),
                      render.render_refresh_reason(local, 900, "pt"))

    def test_an_empty_catalog_is_not_called_unreachable(self):
        local = make_conn("ollama-local", "Ollama Local", {
            "apiKey": "k", "baseUrl": "http://localhost:11434/v1",
            "testStatus": "active", "discoveredModels": [],
        })
        sentence = render.render_refresh_reason(local, 900)
        self.assertNotIn("did not answer", sentence)
        self.assertIn("no model installed", sentence)
        self.assertIn("no model installed", render.render_refresh_reason(local, 900, "en"))


class TestDashboardMarkup(unittest.TestCase):
    def _page(self, **overrides):
        now_ms = int(time.time() * 1000)
        base = dict(
            connections=[
                make_conn("antigravity", "Google Antigravity Pro", {
                    "accessToken": "tok", "refreshToken": "ref",
                    "expiresAt": now_ms + (24 * 60 * 1000),
                }),
                make_conn("groq", "Groq Cloud PathBit", {"apiKey": "gsk-xxx"}),
            ],
            combos=[{"name": "arsenal-supremo", "kind": "fallback", "models": ["a", "b", "c"]}],
            cron={"active": True, "intervalSeconds": 300, "totalRuns": 4, "totalRenewals": 0,
                  "lastRunAt": "2026-09-12T13:46:53Z", "nextRunAt": "2026-09-12T13:51:53Z",
                  "lastResult": {"totalInspected": 7, "refreshedCount": 0, "durationMs": 5}},
            gateway={"url": "http://9rtk-router:20128", "online": True, "statusCode": 200,
                     "latencyMs": 9, "dbSummary": "Operational (7 connections, 5 combos)"},
            db_path="/app/data/db/data.sqlite",
            router_url="http://9rtk-router:20128",
            current_user="admin",
            is_default_password=True,
            refresh_margin=900,
        )
        base.update(overrides)
        return render.render_dashboard(**base)

    def test_page_uses_icon_fonts_and_no_emoji(self):
        page = self._page()
        self.assertIn("bootstrap-icons", page)
        self.assertIn('class="bi bi-', page)
        found = [char for char in page if is_ui_emoji(char)]
        self.assertEqual(found, [], f"emojis found in the interface: {found}")

    def test_page_loads_bootstrap_and_jquery(self):
        page = self._page()
        self.assertIn("bootstrap@5", page)
        self.assertIn("jquery@3", page)

    def test_data_is_embedded_server_side(self):
        """The page arrives ready: no fetching of database data by the browser."""
        page = self._page()
        self.assertIn("Google Antigravity Pro", page)
        self.assertIn("Groq Cloud PathBit", page)
        self.assertIn("arsenal-supremo", page)
        self.assertNotIn("fetch(", page)
        self.assertNotIn("/api/status", page)

    def test_secrets_are_never_rendered(self):
        page = self._page()
        for secret in ("tok", "ref", "gsk-xxx"):
            self.assertNotIn(f">{secret}<", page)
        self.assertNotIn("gsk-xxx", page)

    def test_refresh_controls_are_present(self):
        page = self._page()
        # "Refresh" left the bar: reloading and running the cycle became a single button
        # ("Sync now"). The route is still served for whoever has it saved.
        self.assertIn('action="/logout"', page)              # Sign out button
        # Sync fires through the scheduler, so that the manual run shows up in the
        # history along with the automatic ones.
        self.assertIn('action="/actions/cron"', page)   # Sync now
        self.assertIn('action="/actions/cron"', page)          # Run cycle
        self.assertIn('action="/actions/test-gateway"', page)

    def test_security_banner_appears_only_with_default_password(self):
        self.assertIn("Security warning", self._page(is_default_password=True))
        self.assertNotIn("Security warning", self._page(is_default_password=False))
        self.assertIn(i18n.translate("security.title", "pt"), self._page(is_default_password=True, lang="pt"))

    def test_default_language_is_english_with_pt_and_es_available(self):
        page = self._page()
        self.assertIn('lang="en"', page)
        self.assertIn("Monitored connections", page)
        self.assertIn("flag-icons", page)
        for flag in ("fi-br", "fi-us", "fi-es"):
            self.assertIn(flag, page)

    def test_page_renders_in_english_and_spanish(self):
        self.assertIn("Monitored connections", self._page(lang="en"))
        self.assertIn(i18n.translate("connections.title", "es"), self._page(lang="es"))
        self.assertIn(i18n.translate("connections.title", "pt"), self._page(lang="pt"))

    def test_local_connection_shows_base_url_and_models(self):
        local = make_conn("openai-compatible-chat-ollama-local", "Ollama Local Host", {
            "apiKey": "placeholder", "baseUrl": "http://localhost:11434/v1",
            "discoveredModels": ["llama3.2:3b", "qwen2.5-coder:7b"],
        })
        page = self._page(connections=[local])
        self.assertIn("http://localhost:11434/v1", page)
        self.assertIn("llama3.2:3b", page)
        self.assertIn("bi-hdd-network me-1", page)  # type rendered as Local

    def test_cron_history_details_are_available(self):
        page = self._page(cron={
            "active": True, "intervalSeconds": 300, "totalRenewals": 0,
            "nextRunAt": "2026-09-12T13:51:53Z",
            "lastResult": {"totalInspected": 7, "refreshedCount": 0,
                           "durationMs": 5, "success": False, "error": "gateway offline"},
            "history": [
                {"timestamp": "2026-09-12T13:46:53Z", "totalInspected": 7, "refreshedCount": 0,
                 "durationMs": 5, "success": False, "error": "gateway offline",
                 "log": ["antigravity · AG: Expiry close to the end"]},
            ],
        })
        self.assertIn("historyModal", page)
        self.assertIn("gateway offline", page)
        self.assertIn("Expiry close to the end", page)
        self.assertIn("accordion", page)

    def test_cron_failure_is_flagged_on_the_card(self):
        page = self._page(cron={
            "active": True, "intervalSeconds": 300, "totalRenewals": 0,
            "lastResult": {"totalInspected": 1, "refreshedCount": 0, "durationMs": 3,
                           "success": False, "error": "boom"},
            "history": [],
        })
        self.assertIn("text-bg-danger", page)
        self.assertIn("boom", page)

    def test_env_mode_hides_the_password_form(self):
        page = self._page(auth_from_env=True)
        self.assertNotIn('action="/actions/credentials"', page)
        self.assertIn("DASHBOARD_USER", page)

    def test_injection_in_connection_name_is_escaped(self):
        evil = make_conn("evil", "<script>alert('xss')</script>", {"apiKey": "k"})
        page = self._page(connections=[evil])
        self.assertNotIn("<script>alert('xss')</script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_empty_state_renders(self):
        page = self._page(connections=[], combos=[])
        self.assertIn("No connection registered", page)
        self.assertIn("No fallback combo", page)
        page_en = self._page(connections=[], combos=[], lang="en")
        self.assertIn("No connection registered", page_en)
        self.assertIn("No fallback combo", page_en)


class TestDashboardOverHttp(unittest.TestCase):
    """Checks the SSR end to end, with the real server up."""

    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmp_dir.name, "data.sqlite")
        now_ms = int(time.time() * 1000)
        with closing(sqlite3.connect(cls.db_path)) as conn, conn:
            conn.execute(
                "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
                "data TEXT, createdAt TEXT, updatedAt TEXT)"
            )
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT, models TEXT, kind TEXT)")
            conn.execute(
                "INSERT INTO providerConnections VALUES (?,?,?,?,?,?)",
                ("c1", "antigravity", "Google Antigravity Pro",
                 json.dumps({"accessToken": "tok", "refreshToken": "ref",
                             "expiresAt": now_ms + 24 * 60 * 1000}),
                 "2026-09-12T00:00:00Z", "2026-09-12T00:00:00Z"),
            )

        cls.settings = Settings(
            db_path=cls.db_path, web_host="127.0.0.1", web_port=0,
            dashboard_user="admin", dashboard_password="strong-password",
            dashboard_auth_from_env=True,
        )
        cls.server = web_server.start_web_server(
            cls.settings.web_host, cls.settings.web_port, cls.db_path, router_url="", settings=cls.settings
        )
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"
        cls.auth = base64.b64encode(b"admin:strong-password").decode()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp_dir.cleanup()

    def _get(self, path: str):
        req = urllib.request.Request(f"{self.base_url}{path}")
        req.add_header("Authorization", f"Basic {self.auth}")
        return urllib.request.urlopen(req, timeout=5)

    def test_dashboard_is_rendered_with_live_data(self):
        with self._get("/") as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers["Cache-Control"], "no-store, must-revalidate")
            self.assertEqual(resp.headers["X-Frame-Options"], "DENY")
            body = resp.read().decode("utf-8")

        self.assertIn("Google Antigravity Pro", body)
        self.assertIn("bootstrap-icons", body)
        self.assertNotIn("tok", body.split("<script")[0].replace("token", ""))

    def test_unauthenticated_access_is_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"{self.base_url}/", timeout=5)
        with ctx.exception:
            self.assertEqual(ctx.exception.code, 401)

    def test_flash_message_is_rendered_from_the_query_string(self):
        with self._get("/?notice=Cycle+ran&tone=success") as resp:
            body = resp.read().decode("utf-8")
        self.assertIn("Cycle ran", body)
        self.assertIn("alert-success", body)

    def test_api_status_no_longer_allows_any_origin(self):
        with self._get("/api/status") as resp:
            self.assertIsNone(resp.headers.get("Access-Control-Allow-Origin"))


if __name__ == "__main__":
    unittest.main()


class TestRemainingValidity(unittest.TestCase):
    """An OAuth token is never unlimited: without a readable expiry, the data is missing."""

    def build(self, payload):
        return ConnectionRecord(
            id="c1", provider="antigravity", name="Antigravity",
            created_at="", updated_at="", data_raw=json.dumps(payload),
        )

    def test_oauth_without_expiry_is_flagged_not_called_unlimited(self):
        page = render.render_remaining(self.build({"accessToken": "a", "refreshToken": "r"}), "en")
        self.assertIn("Expiry unknown", page)
        self.assertNotIn("Unlimited", page)

    def test_static_key_may_be_shown_without_expiry(self):
        page = render.render_remaining(self.build({"apiKey": "k"}), "en")
        self.assertIn("No expiry", page)

    def test_a_readable_expiry_is_shown_as_a_duration(self):
        conn = self.build({
            "accessToken": "a", "refreshToken": "r",
            "expiresAt": int(time.time() * 1000) + 3_600_000,
        })
        self.assertIn("min", render.render_remaining(conn, "en"))

    def test_every_language_has_both_labels(self):
        for lang in ("en", "pt", "es"):
            for key in ("duration.unknown_expiry", "duration.no_expiry"):
                self.assertTrue(i18n.translate(key, lang))
