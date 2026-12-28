"""Uma validade gravada que não dá para ler tem estado próprio, e não vira "sem expiração"."""

import unittest

from nine_rtksync.models import ConnectionRecord, VirtualKeyRecord
from nine_rtksync.render import render_connections_table, render_keys_table, render_refresh_reason


def oauth(**dados):
    return ConnectionRecord(id="c1", provider="claude", name="fake",
                            data={"accessToken": "a", "refreshToken": "r", **dados})


def chave(**dados):
    return VirtualKeyRecord.from_row({"id": "k1", "name": "fake", **dados})


class ValidadeIlegivel(unittest.TestCase):
    def test_a_connection_with_an_unreadable_expiry_has_its_own_state(self):
        self.assertEqual(oauth(expiresAt="amanhã").health_status, "unknown_expiry")

    def test_a_connection_with_no_expiry_is_still_no_expiry(self):
        self.assertEqual(oauth().health_status, "no_expiration")

    def test_a_virtual_key_with_an_unreadable_expiry_has_its_own_state(self):
        self.assertEqual(chave(expiresAt="31/12").health_status, "unknown_expiry")
        self.assertEqual(chave().health_status, "no_expiration")

    def test_the_screen_says_so(self):
        for tela in (render_connections_table([oauth(expiresAt="amanhã")], 900, "en"),
                     render_keys_table([chave(expiresAt="31/12")], "en")):
            self.assertIn("Unreadable expiry", tela)
            self.assertNotIn("No expiry", tela)

    def test_the_diagnosis_does_not_say_none_is_recorded(self):
        self.assertIn("cannot be read", render_refresh_reason(oauth(expiresAt="amanhã"), 900, "en"))


if __name__ == "__main__":
    unittest.main()
