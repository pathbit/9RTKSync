"""Unit tests for the generic OAuth provider (GenericOAuthProvider)."""

import json
import re
import time
import unittest
import unittest.mock

from nine_rtksync.models import ConnectionRecord, to_epoch_ms
from nine_rtksync.providers.oauth import GenericOAuthProvider

# Same shape as JavaScript's toISOString(): UTC, three fraction digits, Z.
CANONICAL = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z$")


class FakeDiscovery:
    """Stands in for the host credential discovery; nothing is read from disk."""

    def __init__(self, credential):
        self.credential = credential

    def get_credential_for_provider(self, provider):
        return self.credential


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def connection(**data):
    return ConnectionRecord(
        id="1", provider="claude", name="Fake", created_at="", updated_at="",
        data_raw=json.dumps(data),
    )


class TestGenericOAuthProviderWritesExpiryAsText(unittest.TestCase):
    """Every expiresAt this provider writes is ISO 8601 text with milliseconds and Z.

    A JSON number is never refreshed by the rewrites in Go and Rust and breaks
    two providers of the original gateway.
    """

    def test_host_credential_is_written_with_text_expiry(self):
        prov = GenericOAuthProvider(discovery=FakeDiscovery({
            "accessToken": "host_token_fake",
            "refreshToken": "ref_fake",
            "source_path": "/fake/host/credentials.json",
        }))
        conn = connection(accessToken="old_token_fake", refreshToken="ref_fake", expiresAt=1700000000000)

        before_ms = int(time.time() * 1000)
        renewed, new_data, _ = prov.check_and_refresh(conn, margin_seconds=900)

        self.assertTrue(renewed)
        self.assertEqual(new_data["accessToken"], "host_token_fake")
        self.assertRegex(new_data["expiresAt"], CANONICAL)
        self.assertAlmostEqual(to_epoch_ms(new_data["expiresAt"]), before_ms + 3599000, delta=5000)

    def test_endpoint_renewal_writes_expiry_as_text(self):
        prov = GenericOAuthProvider()
        conn = connection(
            accessToken="old_token_fake", refreshToken="ref_fake", clientId="id_fake",
            expiresAt="2020-01-01T00:00:00.000Z",
        )

        before_ms = int(time.time() * 1000)
        with unittest.mock.patch(
            "urllib.request.OpenerDirector.open",
            return_value=FakeResponse({"access_token": "renewed_token_fake", "expires_in": 7200}),
        ) as fake_urlopen:
            renewed, new_data, _ = prov.check_and_refresh(conn, margin_seconds=900)

        self.assertEqual(fake_urlopen.call_count, 1)
        self.assertTrue(renewed)
        self.assertEqual(new_data["accessToken"], "renewed_token_fake")
        self.assertRegex(new_data["expiresAt"], CANONICAL)
        self.assertAlmostEqual(to_epoch_ms(new_data["expiresAt"]), before_ms + 7200000, delta=5000)


if __name__ == "__main__":
    unittest.main()
