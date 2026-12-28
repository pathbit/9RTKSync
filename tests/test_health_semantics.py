"""Regressions from the third round of automated review of the PR.

What each group protects, in one sentence:

- the rate-limit lock is a **deadline**, and an expired lock left the connection
  yellow forever because nothing erased the mark;
- a newly created local instance said "active" without ever having been probed;
- the dashboard announced "instance unreachable" for an empty catalog that the
  cycle had just written as active;
- `lastRefreshAt` was read by the dashboard and no provider wrote it, so
  "last refresh" showed the time of the last *check*.
"""

import json
import time
import unittest
from datetime import datetime, timedelta, timezone

from nine_rtksync.models import ConnectionRecord
from nine_rtksync.render import render_refresh_reason
from nine_rtksync.i18n import translate


def now_plus(seconds: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat().replace(
        "+00:00", "Z"
    )


def connection(provider: str = "groq", **data) -> ConnectionRecord:
    return ConnectionRecord(
        id="c1",
        provider=provider,
        name="Test",
        created_at="2026-01-01",
        updated_at="2026-01-01",
        data_raw=json.dumps(data),
    )


class TestExpiredRateLimitLock(unittest.TestCase):
    def test_a_hold_still_in_the_future_keeps_the_connection_limited(self):
        c = connection(apiKey="gsk_x", rateLimitedUntil=now_plus(600))
        self.assertTrue(c.rate_limit_active)
        self.assertEqual(c.health_status, "rate_limited")

    def test_an_expired_hold_releases_the_connection(self):
        c = connection(apiKey="gsk_x", rateLimitedUntil=now_plus(-600), credentialState="valid")
        self.assertFalse(c.rate_limit_active)
        self.assertEqual(
            c.health_status,
            "active",
            "an expired lock kept the connection yellow forever",
        )

    def test_an_epoch_in_milliseconds_is_understood_too(self):
        self.assertTrue(
            connection(apiKey="k", rateLimitedUntil=int((time.time() + 600) * 1000)).rate_limit_active
        )
        self.assertFalse(
            connection(apiKey="k", rateLimitedUntil=int((time.time() - 600) * 1000)).rate_limit_active
        )

    def test_no_hold_at_all_is_not_a_hold(self):
        self.assertFalse(connection(apiKey="k").rate_limit_active)


class TestUnprobedLocalClaimsNoHealth(unittest.TestCase):
    def test_a_brand_new_local_connection_is_not_checked_yet(self):
        c = connection("openai-compatible-chat-ollama-local", baseUrl="http://127.0.0.1:11434/v1")
        self.assertEqual(
            c.health_status,
            "not_checked",
            "with no probe at all, saying 'active' claims a health nobody checked",
        )

    def test_a_probed_local_connection_is_active(self):
        c = connection(
            "openai-compatible-chat-ollama-local",
            baseUrl="http://127.0.0.1:11434/v1",
            testStatus="active",
        )
        self.assertEqual(c.health_status, "active")

    def test_a_local_instance_that_did_not_answer_is_unknown(self):
        c = connection(
            "openai-compatible-chat-ollama-local",
            baseUrl="http://127.0.0.1:11434/v1",
            testStatus="unreachable",
        )
        self.assertEqual(c.health_status, "unknown")


class TestDashboardMatchesTheDatabase(unittest.TestCase):
    def test_an_empty_catalog_is_not_reported_as_unreachable(self):
        c = connection(
            "openai-compatible-chat-ollama-local",
            baseUrl="http://127.0.0.1:11434/v1",
            testStatus="active",
            discoveredModels=[],
        )
        sentence = render_refresh_reason(c, refresh_margin=900, lang="pt")
        self.assertNotIn(translate("reason.local_unreachable", "pt"), sentence)
        self.assertIn(translate("reason.local_empty", "pt"), sentence)

    def test_an_instance_that_really_did_not_answer_still_says_so(self):
        c = connection(
            "openai-compatible-chat-ollama-local",
            baseUrl="http://127.0.0.1:11434/v1",
            testStatus="unreachable",
        )
        self.assertIn(translate("reason.local_unreachable", "pt"),
                      render_refresh_reason(c, refresh_margin=900, lang="pt"))


class TestRefreshStamp(unittest.TestCase):
    """The cycle stamps `lastRefreshAt` only when there was a real refresh."""

    def cycle(self, renewed: bool):
        import os
        import sqlite3
        import tempfile
        from nine_rtksync.config import Settings
        from nine_rtksync.daemon import SyncEngine

        d = tempfile.mkdtemp()
        db = os.path.join(d, "storage.sqlite")
        con = sqlite3.connect(db)
        con.execute(
            "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT,"
            " data TEXT, createdAt TEXT, updatedAt TEXT)"
        )
        con.execute(
            "INSERT INTO providerConnections VALUES (?,?,?,?,?,?)",
            ("c1", "groq", "Test", json.dumps({"apiKey": "gsk_x"}), "2026-01-01", "2026-01-01"),
        )
        con.commit()
        con.close()

        class FakeProvider:
            def can_handle(self, conn):
                return True

            def check_and_refresh(self, conn, margin_seconds=0):
                return renewed, {"apiKey": "gsk_x", "testStatus": "active"}, []

        daemon = SyncEngine(Settings(db_path=db, validate_credentials=False, enable_web=False))
        daemon.providers = [FakeProvider()]
        daemon.sync_all()

        con = sqlite3.connect(db)
        con.row_factory = sqlite3.Row
        line = con.execute("SELECT data FROM providerConnections WHERE id='c1'").fetchone()
        con.close()
        return json.loads(line["data"])

    def test_a_real_renewal_is_stamped(self):
        self.assertIn(
            "lastRefreshAt",
            self.cycle(renewed=True),
            "the dashboard reads this field and no provider wrote it",
        )

    def test_a_plain_probe_is_not_stamped_as_a_renewal(self):
        self.assertNotIn(
            "lastRefreshAt",
            self.cycle(renewed=False),
            "checking is not refreshing: stamping here would make a token that has not moved "
            "for days look freshly refreshed on every cycle",
        )


if __name__ == "__main__":
    unittest.main()


class TestProbeSentence(unittest.TestCase):
    """A 400 proves authentication passed; the sentence has to say so.

    The probe sends an empty body on purpose: the provider only complains about the
    body after it accepts the key. The classification has been right for a while, but
    the sentence "API key accepted by the provider (HTTP 400)" made the dashboard
    look wrong precisely when it was right.
    """

    def messages(self, state, detail):
        import unittest.mock
        from nine_rtksync.credential_check import CheckResult
        from nine_rtksync.providers import ApiKeyProvider

        provider = ApiKeyProvider(validate_credentials=True)
        with unittest.mock.patch(
            "nine_rtksync.providers.api_keys.check_api_key",
            return_value=CheckResult(state=state, detail=detail, checked_at="2026-01-01T00:00:00Z"),
        ):
            _, _, msgs = provider.check_and_refresh(connection("groq", apiKey="gsk_a"))
        return msgs

    def test_a_plain_200_reads_as_a_clean_acceptance(self):
        from nine_rtksync.credential_check import STATE_VALID

        m = " ".join(self.messages(STATE_VALID, "HTTP 200"))
        self.assertIn("Authentication accepted", m)
        self.assertNotIn("refused", m)

    def test_a_400_says_what_the_number_means(self):
        from nine_rtksync.credential_check import STATE_VALID

        m = " ".join(self.messages(STATE_VALID, "HTTP 400"))
        self.assertIn("Authentication accepted", m)
        self.assertIn("probe request itself was refused", m)
