"""A stored expiry that cannot be read has a status of its own, and does not become "no expiry"."""

import unittest

from nine_rtksync.models import ConnectionRecord, VirtualKeyRecord
from nine_rtksync.render import render_connections_table, render_keys_table, render_refresh_reason


def oauth(**data):
    return ConnectionRecord(id="c1", provider="claude", name="fake",
                            data={"accessToken": "a", "refreshToken": "r", **data})


def key(**data):
    return VirtualKeyRecord.from_row({"id": "k1", "name": "fake", **data})


class UnreadableExpiry(unittest.TestCase):
    def test_a_connection_with_an_unreadable_expiry_has_its_own_state(self):
        self.assertEqual(oauth(expiresAt="tomorrow").health_status, "unknown_expiry")

    def test_a_connection_with_no_expiry_is_still_no_expiry(self):
        self.assertEqual(oauth().health_status, "no_expiration")

    def test_a_virtual_key_with_an_unreadable_expiry_has_its_own_state(self):
        self.assertEqual(key(expiresAt="31/12").health_status, "unknown_expiry")
        self.assertEqual(key().health_status, "no_expiration")

    def test_the_screen_says_so(self):
        for screen in (render_connections_table([oauth(expiresAt="tomorrow")], 900, "en"),
                     render_keys_table([key(expiresAt="31/12")], "en")):
            self.assertIn("Unreadable expiry", screen)
            self.assertNotIn("No expiry", screen)

    def test_the_diagnosis_does_not_say_none_is_recorded(self):
        self.assertIn("cannot be read", render_refresh_reason(oauth(expiresAt="tomorrow"), 900, "en"))


if __name__ == "__main__":
    unittest.main()
