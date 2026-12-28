"""Rate-limit locks: only what has expired is removed, and only a running lock counts.

Measured on the gateways:

- a lock is RELEASED by writing its key with JSON null, so the key stays in the
  row for ever. Treating the mere presence of a ``modelLock_*`` key as a reason
  to renew made the Google handler renew the OAuth token in every cycle;
- a cooldown that is still running is the gateway's protection against a
  provider that answered 429. Deleting it sends traffic straight back to the
  exhausted account.
"""

import json
import time
import unittest
import unittest.mock

from nine_rtksync.credential_check import STATE_VALID, CheckResult
from nine_rtksync.models import ConnectionRecord
from nine_rtksync.normalizer import ms_to_iso, normalize_connection_data
from nine_rtksync.providers import ApiKeyProvider, LocalProvider
from nine_rtksync.providers.google import GoogleProvider


def instant(seconds_from_now: int) -> str:
    """The text the gateway writes in a lock, relative to this moment."""
    return ms_to_iso(int(time.time() * 1000) + seconds_from_now * 1000)


def connection(provider: str, **data) -> ConnectionRecord:
    return ConnectionRecord(
        id="c1", provider=provider, name="Fake", created_at="", updated_at="",
        data_raw=json.dumps(data),
    )


def google_connection(**extra) -> ConnectionRecord:
    """An Antigravity account whose token is far from expiring."""
    data = {
        "accessToken": "access_fake",
        "refreshToken": "refresh_fake",
        "clientId": "id_fake",
        "clientSecret": "secret_fake",
        "expiresAt": instant(48 * 3600),
        "testStatus": "active",
    }
    data.update(extra)
    return connection("antigravity", **data)


class GoogleRenewalCase(unittest.TestCase):
    def check(self, conn):
        """Run the handler with the token endpoint replaced; returns its answer and the call count."""
        provider = GoogleProvider(credential_paths=[])
        with unittest.mock.patch.object(
            GoogleProvider, "refresh_oauth_token",
            return_value=(True, {"access_token": "renewed_fake", "expires_in": 3600}, "OK"),
        ) as endpoint:
            answer = provider.check_and_refresh(conn, margin_seconds=900)
        return answer, endpoint.call_count


class TestOnlyARunningLockIsAReasonToRenew(GoogleRenewalCase):
    def test_released_locks_do_not_trigger_a_renewal(self):
        # Exactly what the gateway leaves behind after releasing its locks.
        conn = google_connection(**{
            "lastError": None, "lastErrorAt": None, "errorCode": None, "backoffLevel": 0,
            "modelLock_gemini-fake-model": None, "modelLock___all": None, "rateLimitedUntil": None,
        })

        (renewed, new_data, notes), calls = self.check(conn)

        self.assertEqual(calls, 0, "a released lock must not renew the token")
        self.assertFalse(renewed)
        self.assertIsNone(new_data)
        self.assertTrue(any("Token valid for another" in n for n in notes))

    def test_expired_locks_do_not_trigger_a_renewal(self):
        conn = google_connection(**{
            "modelLock_gemini-fake-model": instant(-600),
            "rateLimitedUntil": int(time.time() * 1000) - 600000,
        })

        (renewed, new_data, _), calls = self.check(conn)

        self.assertEqual(calls, 0, "an expired lock must not renew the token")
        self.assertFalse(renewed)
        self.assertIsNone(new_data)

    def test_a_lock_value_that_is_not_an_instant_does_not_trigger_a_renewal(self):
        for value in ("garbage", "", 0, False, [], {}):
            with self.subTest(value=value):
                (renewed, new_data, _), calls = self.check(
                    google_connection(**{"modelLock_gemini-fake-model": value})
                )
                self.assertEqual(calls, 0)
                self.assertFalse(renewed)
                self.assertIsNone(new_data)

    def test_a_running_model_lock_still_counts(self):
        (renewed, _, notes), calls = self.check(
            google_connection(**{"modelLock_gemini-fake-model": instant(1800)})
        )
        self.assertEqual(calls, 1)
        self.assertTrue(renewed)
        self.assertTrue(any("pending error or model lock" in n for n in notes))

    def test_a_running_rate_limit_still_counts(self):
        (renewed, _, _), calls = self.check(google_connection(rateLimitedUntil=instant(1800)))
        self.assertEqual(calls, 1)
        self.assertTrue(renewed)

    def test_a_running_lock_renews_once_not_in_every_cycle(self):
        # The renewal keeps the cooldown, so the next cycle sees the same lock.
        (renewed, _, notes), calls = self.check(google_connection(**{
            "modelLock_gemini-fake-model": instant(7200), "lastRefreshAt": instant(-300),
        }))
        self.assertEqual(calls, 0, "the token was renewed five minutes ago for this same lock")
        self.assertFalse(renewed)
        self.assertTrue(any("Token valid for another" in n for n in notes))

    def test_a_running_lock_renews_again_after_an_hour(self):
        (renewed, _, _), calls = self.check(google_connection(**{
            "rateLimitedUntil": instant(7200), "lastRefreshAt": instant(-3700),
        }))
        self.assertEqual(calls, 1)
        self.assertTrue(renewed)

    def test_an_error_renews_even_right_after_a_renewal(self):
        (renewed, _, _), calls = self.check(google_connection(**{
            "errorCode": 401, "modelLock_gemini-fake-model": instant(7200), "lastRefreshAt": instant(-300),
        }))
        self.assertEqual(calls, 1)
        self.assertTrue(renewed)

    def test_errors_still_trigger_a_renewal(self):
        for extra in ({"errorCode": 401}, {"errorCode": 403}, {"lastError": "fake 401 from the provider"}):
            with self.subTest(extra=extra):
                (renewed, _, _), calls = self.check(google_connection(**extra))
                self.assertEqual(calls, 1)
                self.assertTrue(renewed)


class TestARenewalLeavesRunningCooldownsInPlace(GoogleRenewalCase):
    def test_running_cooldowns_stay_and_released_or_expired_locks_go(self):
        running = instant(1800)
        conn = google_connection(**{
            "modelLock_running-fake-model": running,
            "modelLock___all": running,
            "rateLimitedUntil": running,
            "modelLock_released-fake-model": None,
            "modelLock_expired-fake-model": instant(-600),
            "backoffLevel": 3,
            "errorCode": 429,
            "lastError": "fake 429 still cooling down",
            "lastErrorAt": instant(-60),
        })

        (renewed, new_data, _), calls = self.check(conn)

        self.assertEqual(calls, 1)
        self.assertTrue(renewed)
        self.assertEqual(new_data["accessToken"], "renewed_fake")
        # The cooldown the gateway is still counting is untouched, level included.
        self.assertEqual(new_data["modelLock_running-fake-model"], running)
        self.assertEqual(new_data["modelLock___all"], running)
        self.assertEqual(new_data["rateLimitedUntil"], running)
        self.assertEqual(new_data["backoffLevel"], 3)
        # What no longer locks anything is cleaned, as before.
        self.assertNotIn("modelLock_released-fake-model", new_data)
        self.assertNotIn("modelLock_expired-fake-model", new_data)
        for field in ("errorCode", "lastError", "lastErrorAt"):
            self.assertNotIn(field, new_data)

    def test_without_a_running_cooldown_everything_is_cleaned_and_backoff_resets(self):
        conn = google_connection(**{
            "modelLock_released-fake-model": None,
            "modelLock_expired-fake-model": instant(-600),
            "rateLimitedUntil": None,
            "backoffLevel": 2,
            "errorCode": 401,
            "lastError": "fake 401 from the provider",
        })

        (renewed, new_data, _), _ = self.check(conn)

        self.assertTrue(renewed)
        self.assertEqual([k for k in new_data if k.startswith("modelLock_")], [])
        self.assertNotIn("rateLimitedUntil", new_data)
        self.assertEqual(new_data["backoffLevel"], 0)

    def test_a_lock_value_that_cannot_be_read_is_left_alone(self):
        conn = google_connection(**{"modelLock_gemini-fake-model": "garbage", "errorCode": 401})

        (renewed, new_data, _), _ = self.check(conn)

        self.assertTrue(renewed)
        self.assertEqual(new_data["modelLock_gemini-fake-model"], "garbage")


class TestApiKeyHandlerLeavesARunningRateLimit(unittest.TestCase):
    def test_nothing_is_written_when_only_a_running_rate_limit_is_there(self):
        running = instant(1800)
        conn = connection("groq", apiKey="sk-FAKE-0000000000000004", rateLimitedUntil=running, backoffLevel=2)

        renewed, new_data, notes = ApiKeyProvider(validate_credentials=False).check_and_refresh(conn)

        self.assertFalse(renewed)
        self.assertIsNone(new_data, "the handler has nothing to write: the cooldown is the gateway's")
        self.assertEqual(notes, ["API key unchanged"])

    def test_what_the_validation_writes_still_carries_the_running_rate_limit(self):
        running = instant(1800)
        conn = connection("groq", apiKey="sk-FAKE-0000000000000004", rateLimitedUntil=running, backoffLevel=2)

        with unittest.mock.patch(
            "nine_rtksync.providers.api_keys.check_api_key",
            return_value=CheckResult(state=STATE_VALID, detail="HTTP 200", checked_at="2026-01-01T00:00:00Z"),
        ):
            _, new_data, _ = ApiKeyProvider(validate_credentials=True).check_and_refresh(conn)

        self.assertEqual(new_data["rateLimitedUntil"], running)
        self.assertEqual(new_data["backoffLevel"], 2)


class TestLocalHandlerLeavesARunningRateLimit(unittest.TestCase):
    def local_connection(self, **extra):
        data = {
            "apiKey": "sk-FAKE-local-000000000000",
            "baseUrl": "http://127.0.0.1:11434/v1",
            "testStatus": "active",
            "discoveredModels": ["fake-model"],
            "rateLimitedUntil": instant(1800),
            "backoffLevel": 2,
        }
        data.update(extra)
        return connection("openai-compatible-chat-ollama-local", **data)

    def test_nothing_is_written_when_only_a_running_rate_limit_is_there(self):
        with unittest.mock.patch.object(LocalProvider, "discover_models", return_value=(["fake-model"], "")):
            renewed, new_data, _ = LocalProvider().check_and_refresh(self.local_connection())

        self.assertFalse(renewed)
        self.assertIsNone(new_data, "the handler has nothing to write: the cooldown is the gateway's")

    def test_what_the_probe_writes_still_carries_the_running_rate_limit(self):
        conn = self.local_connection()
        running = conn.data["rateLimitedUntil"]

        with unittest.mock.patch.object(LocalProvider, "discover_models", return_value=([], "Connection refused")):
            _, new_data, _ = LocalProvider().check_and_refresh(conn)

        self.assertEqual(new_data["credentialState"], "unreachable")
        self.assertEqual(new_data["rateLimitedUntil"], running)
        self.assertEqual(new_data["backoffLevel"], 2)


class TestTheNormalizerStillRemovesWhatHasExpired(unittest.TestCase):
    """The providers stopped removing locks; this is who removes the expired ones."""

    def test_expired_goes_running_and_released_stay(self):
        running = instant(1800)
        modified, data, _ = normalize_connection_data({
            "apiKey": "sk-FAKE-0000000000000004",
            "rateLimitedUntil": instant(-600),
            "modelLock_expired-fake-model": instant(-600),
            "modelLock_running-fake-model": running,
            "modelLock_released-fake-model": None,
            "backoffLevel": 2,
        })

        self.assertTrue(modified)
        self.assertNotIn("rateLimitedUntil", data)
        self.assertNotIn("modelLock_expired-fake-model", data)
        self.assertEqual(data["modelLock_running-fake-model"], running)
        self.assertIn("modelLock_released-fake-model", data)


if __name__ == "__main__":
    unittest.main()
