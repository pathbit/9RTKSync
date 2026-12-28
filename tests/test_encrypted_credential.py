"""A credential we cannot read is not an invalid credential.

The gateway may keep the credential encrypted at rest
(`enc:v1:<iv>:<cipher>:<tag>`). Reading the raw field from the database, the
synchronizer sent the ciphertext to the provider, got the expected refusal and
concluded "invalid" -- writing that back into the gateway database, which then
showed in red an account nobody had actually tested. Not being able to read is a
different state from knowing it is bad, and only one of the two justifies asking
the user to reauthenticate.
"""

import unittest

from nine_rtksync.credential_check import (
    STATE_INVALID,
    STATE_UNSUPPORTED,
    check_connection,
    looks_encrypted,
)

CIPHERTEXT = "enc:v1:00112233445566778899aabbccddeeff:00:00112233445566778899aabbccddeeff"


class FakeConnection:
    def __init__(self, **fields):
        self.provider = "gemini"
        self.is_local = False
        self.is_oauth = False
        self.has_api_key = False
        self.access_token = None
        self.api_key = None
        self.base_url = None
        for name, value in fields.items():
            setattr(self, name, value)


class EncryptedCredential(unittest.TestCase):
    def test_recognises_ciphertext(self):
        self.assertTrue(looks_encrypted(CIPHERTEXT))
        self.assertFalse(looks_encrypted("gsk_a_plaintext_key"))
        self.assertFalse(looks_encrypted(None))

    def test_encrypted_token_is_not_marked_invalid(self):
        r = check_connection(FakeConnection(is_oauth=True, access_token=CIPHERTEXT))
        self.assertEqual(r.state, STATE_UNSUPPORTED)
        self.assertNotEqual(r.state, STATE_INVALID)
        self.assertIn("encrypted at rest", r.detail)

    def test_encrypted_api_key_is_not_marked_invalid(self):
        r = check_connection(FakeConnection(has_api_key=True, api_key=CIPHERTEXT))
        self.assertEqual(r.state, STATE_UNSUPPORTED)
        self.assertIn("encrypted at rest", r.detail)

    def test_sends_no_request_with_an_encrypted_value(self):
        """The probe must not even go out: sending ciphertext is what polluted the dashboard."""
        was_called = []

        def opener(*a, **k):
            was_called.append(a)
            raise AssertionError("should not have made a request")

        check_connection(FakeConnection(is_oauth=True, access_token=CIPHERTEXT), opener=opener)
        check_connection(FakeConnection(has_api_key=True, api_key=CIPHERTEXT), opener=opener)
        self.assertEqual(was_called, [])

    def test_plaintext_credential_is_still_probed(self):
        """The guard must not silence validation for what is readable."""
        was_sent = []

        def opener(req, timeout=None):
            was_sent.append(getattr(req, "full_url", str(req)))
            raise RuntimeError("cut here: what matters is that the probe went out")

        check_connection(FakeConnection(has_api_key=True, api_key="gsk_plaintext"), opener=opener)
        self.assertEqual(len(was_sent), 1)


if __name__ == "__main__":
    unittest.main()
