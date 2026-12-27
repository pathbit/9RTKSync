"""With the live check off, the verdict it left on a key goes away instead of staying on screen."""

import unittest

from nine_rtksync.models import ConnectionRecord
from nine_rtksync.providers.api_keys import ApiKeyProvider


class CheckSwitchedOff(unittest.TestCase):
    def test_the_old_verdict_is_removed(self):
        conn = ConnectionRecord(id="c", provider="groq", name="k", data={
            "apiKey": "k", "credentialState": "invalid", "credentialCheckedAt": "2026-12-25T00:00:00Z"})

        _, data, _ = ApiKeyProvider(validate_credentials=False).check_and_refresh(conn)

        self.assertIsNotNone(data, "nothing was written")
        self.assertNotIn("credentialState", data)
        self.assertNotIn("credentialCheckedAt", data)


if __name__ == "__main__":
    unittest.main()
