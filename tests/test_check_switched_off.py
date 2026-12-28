"""With the live check off, the verdict it left on a key goes away instead of staying on screen."""

import unittest

from nine_rtksync.models import HEALTH_NOT_CHECKED, ConnectionRecord
from nine_rtksync.providers.api_keys import ApiKeyProvider


class CheckSwitchedOff(unittest.TestCase):
    def test_the_old_verdict_is_removed(self):
        conn = ConnectionRecord(id="c", provider="groq", name="k", data={
            "apiKey": "k", "credentialState": "invalid", "credentialCheckedAt": "2026-12-25T00:00:00Z"})

        _, data, _ = ApiKeyProvider(validate_credentials=False).check_and_refresh(conn)

        self.assertIsNotNone(data, "nothing was written")
        self.assertNotIn("credentialState", data)
        self.assertNotIn("credentialCheckedAt", data)

    def test_only_the_rejection_written_by_the_probe_is_removed(self):
        stamp = "2026-12-25T00:00:00Z"
        rejected = {"apiKey": "k", "credentialState": "invalid", "credentialCheckedAt": stamp,
                    "testStatus": "error", "lastError": "API key rejected by the provider (HTTP 401)",
                    "lastErrorAt": stamp, "lastTested": stamp}
        provider = ApiKeyProvider(validate_credentials=False)
        conn = ConnectionRecord(id="c", provider="groq", name="k", data=rejected)
        _, data, _ = provider.check_and_refresh(conn)
        self.assertEqual(data, {"apiKey": "k"})
        row = ConnectionRecord(id="c", provider="groq", name="k", data=data)
        self.assertEqual(row.health_status, HEALTH_NOT_CHECKED)
        self.assertIsNone(provider.check_and_refresh(row)[1])

        for update in ({"lastError": "Gateway refusal", "lastErrorType": "auth"},
                       {"lastErrorAt": "2026-12-26T00:00:00Z"}, {"testStatus": "expired"}):
            with self.subTest(update=update):
                row = ConnectionRecord(id="c", provider="groq", name="k", data={**rejected, **update})
                _, data, _ = provider.check_and_refresh(row)
                self.assertNotIn("credentialState", data)
                self.assertEqual(data["testStatus"], row.data["testStatus"])
                for name, value in update.items():
                    self.assertEqual(data[name], value)


if __name__ == "__main__":
    unittest.main()
