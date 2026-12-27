"""Unit tests for the Google provider (GoogleProvider)."""

import json
import os
import re
import tempfile
import time
import unittest
import unittest.mock

from nine_rtksync.models import ConnectionRecord, to_epoch_ms
from nine_rtksync.normalizer import ms_to_iso
from nine_rtksync.providers.google import GoogleProvider

# Same shape as JavaScript's toISOString(): UTC, three fraction digits, Z.
CANONICAL = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z$")


class TestGoogleProvider(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        self.tmp_path = self.tmp.name
        self.tmp.close()

    def tearDown(self):
        if os.path.exists(self.tmp_path):
            os.unlink(self.tmp_path)

    def test_can_handle(self):
        prov = GoogleProvider()
        conn_ag = ConnectionRecord(
            id="1", provider="antigravity", name="Antigravity", created_at="", updated_at="", data_raw='{"accessToken":"a"}'
        )
        conn_gem = ConnectionRecord(
            id="2", provider="gemini-cli", name="Gemini", created_at="", updated_at="", data_raw='{"accessToken":"b"}'
        )
        conn_other = ConnectionRecord(
            id="3", provider="groq", name="Groq", created_at="", updated_at="", data_raw='{"apiKey":"k"}'
        )
        self.assertTrue(prov.can_handle(conn_ag))
        self.assertTrue(prov.can_handle(conn_gem))
        self.assertFalse(prov.can_handle(conn_other))

    def test_sync_from_local_file_when_newer(self):
        with open(self.tmp_path, "w", encoding="utf-8") as f:
            json.dump({"access_token": "new_token_host", "refresh_token": "new_refresh",
                       "email": "owner@example.invalid"}, f)

        prov = GoogleProvider(credential_paths=[self.tmp_path])
        conn = ConnectionRecord(
            id="1",
            provider="antigravity",
            name="Google Antigravity Pro",
            created_at="",
            updated_at="",
            data_raw='{"accessToken":"old_token","expiresAt":1700000000000}',
            columns={"email": "owner@example.invalid"},
        )

        renewed, new_data, notes = prov.check_and_refresh(conn, margin_seconds=900)
        self.assertTrue(renewed)
        self.assertEqual(new_data["accessToken"], "new_token_host")
        self.assertEqual(new_data["refreshToken"], "new_refresh")
        self.assertTrue(any("host local credential file" in n for n in notes))

    def test_no_refresh_when_valid_and_no_local_override(self):
        prov = GoogleProvider(credential_paths=[])
        future_ms = int(time.time() * 1000) + 3600000  # 60 min remaining
        conn = ConnectionRecord(
            id="1",
            provider="antigravity",
            name="Google Antigravity Pro",
            created_at="",
            updated_at="",
            data_raw=json.dumps({"accessToken": "valid_token", "expiresAt": future_ms}),
        )

        renewed, new_data, notes = prov.check_and_refresh(conn, margin_seconds=900)
        self.assertFalse(renewed)
        self.assertIsNone(new_data)
        self.assertTrue(any("Token valid for another" in n for n in notes))


class TestGoogleProviderWritesExpiryAsText(unittest.TestCase):
    """Every expiresAt this provider writes is ISO 8601 text with milliseconds and Z.

    A JSON number is never refreshed by the rewrites in Go and Rust and breaks
    two providers of the original gateway.
    """

    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        self.tmp_path = self.tmp.name
        self.tmp.close()

    def tearDown(self):
        if os.path.exists(self.tmp_path):
            os.unlink(self.tmp_path)

    def host_file(self, **fields):
        with open(self.tmp_path, "w", encoding="utf-8") as f:
            json.dump(fields, f)
        return GoogleProvider(credential_paths=[self.tmp_path])

    def gateway_connection(self, **data):
        return ConnectionRecord(
            id="1", provider="antigravity", name="Fake", created_at="", updated_at="",
            data_raw=json.dumps(data),
        )

    def test_host_token_with_expiry_is_written_as_text(self):
        host_expiry_ms = (int(time.time()) + 7200) * 1000 + 190
        prov = self.host_file(access_token="host_token_fake", refresh_token="ref_fake", expiry=host_expiry_ms)
        conn = self.gateway_connection(accessToken="old_token_fake", refreshToken="ref_fake", expiresAt=1700000000000)

        renewed, new_data, _ = prov.check_and_refresh(conn, margin_seconds=900)

        self.assertTrue(renewed)
        self.assertEqual(new_data["accessToken"], "host_token_fake")
        self.assertEqual(new_data["expiresAt"], ms_to_iso(host_expiry_ms))
        self.assertRegex(new_data["expiresAt"], CANONICAL)

    def test_host_token_without_expiry_is_written_as_text(self):
        prov = self.host_file(access_token="host_token_fake", refresh_token="ref_fake")
        conn = self.gateway_connection(accessToken="old_token_fake", refreshToken="ref_fake", expiresAt=1700000000000)

        before_ms = int(time.time() * 1000)
        renewed, new_data, _ = prov.check_and_refresh(conn, margin_seconds=900)

        self.assertTrue(renewed)
        self.assertRegex(new_data["expiresAt"], CANONICAL)
        self.assertAlmostEqual(to_epoch_ms(new_data["expiresAt"]), before_ms + 3599000, delta=5000)

    def test_oauth_renewal_writes_expiry_as_text(self):
        prov = GoogleProvider(credential_paths=[])
        conn = self.gateway_connection(
            accessToken="old_token_fake", refreshToken="ref_fake", clientId="id_fake",
            clientSecret="secret_fake", expiresAt="2020-01-01T00:00:00.000Z",
        )

        before_ms = int(time.time() * 1000)
        with unittest.mock.patch.object(
            GoogleProvider, "refresh_oauth_token",
            return_value=(True, {"access_token": "renewed_token_fake", "expires_in": 3600}, "OK"),
        ):
            renewed, new_data, _ = prov.check_and_refresh(conn, margin_seconds=900)

        self.assertTrue(renewed)
        self.assertEqual(new_data["accessToken"], "renewed_token_fake")
        self.assertRegex(new_data["expiresAt"], CANONICAL)
        self.assertAlmostEqual(to_epoch_ms(new_data["expiresAt"]), before_ms + 3600000, delta=5000)

    def test_host_token_inside_the_renewal_margin_is_not_copied(self):
        # The margin is in seconds and the instants are in milliseconds: adding
        # one to the other made a host token with 60 s left pass a 900 s margin.
        about_to_expire_ms = int(time.time() * 1000) + 60000
        prov = self.host_file(access_token="host_token_fake", refresh_token="ref_fake", expiry=about_to_expire_ms)
        conn = self.gateway_connection(
            accessToken="gateway_token_fake", refreshToken="ref_fake",
            expiresAt=ms_to_iso(int(time.time() * 1000) + 3600000),
        )

        renewed, new_data, notes = prov.check_and_refresh(conn, margin_seconds=900)

        self.assertFalse(renewed)
        self.assertIsNone(new_data)
        self.assertTrue(any("Token valid for another" in n for n in notes))

    def test_host_token_beyond_the_renewal_margin_is_still_copied(self):
        comfortable_ms = int(time.time() * 1000) + 3600000
        prov = self.host_file(access_token="host_token_fake", refresh_token="ref_fake", expiry=comfortable_ms)
        conn = self.gateway_connection(
            accessToken="gateway_token_fake", refreshToken="ref_fake",
            expiresAt=ms_to_iso(int(time.time() * 1000) + 1800000),
        )

        renewed, new_data, _ = prov.check_and_refresh(conn, margin_seconds=900)

        self.assertTrue(renewed)
        self.assertEqual(new_data["accessToken"], "host_token_fake")


if __name__ == "__main__":
    unittest.main()

