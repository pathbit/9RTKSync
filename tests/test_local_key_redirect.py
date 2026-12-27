"""The key of a local instance goes to the address stored for it and nowhere else.

``urllib`` follows a 3xx answer and repeats the ordinary request headers at the
destination, ``Authorization`` included. Two real HTTP servers on the loopback
and the real client: the configured instance answers with a redirect to another
host name, and that host must never see the key. Every secret is fake.
"""

import http.server
import sys
import threading
import unittest

from nine_rtksync.providers.local import LocalProvider

FAKE_KEY = "sk-FAKE-local-instance-key-000"
REDIRECTS = (301, 302, 303, 307, 308)
# urllib follows a 308 only from Python 3.11; before that the redirect is refused outright.
FOLLOWED = REDIRECTS if sys.version_info >= (3, 11) else REDIRECTS[:-1]


class OtherHost(http.server.BaseHTTPRequestHandler):
    """Where the redirect points: records what arrives and refuses a request without a key."""

    seen = []

    def do_GET(self):
        type(self).seen.append(self.headers.get("Authorization"))
        self.send_response(401)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


class ConfiguredInstance(http.server.BaseHTTPRequestHandler):
    """The baseUrl of the connection: records the bearer and answers with a redirect."""

    seen = []
    status = 302
    destination = ""

    def do_GET(self):
        type(self).seen.append(self.headers.get("Authorization"))
        self.send_response(type(self).status)
        self.send_header("Location", type(self).destination)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


def serve(handler):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class TestTheLocalKeyDoesNotFollowARedirect(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.other = serve(OtherHost)
        cls.instance = serve(ConfiguredInstance)
        # Another host NAME on purpose: the instance is configured as 127.0.0.1.
        ConfiguredInstance.destination = f"http://localhost:{cls.other.server_address[1]}/v1/models"
        cls.base_url = f"http://127.0.0.1:{cls.instance.server_address[1]}/v1"

    @classmethod
    def tearDownClass(cls):
        for server in (cls.other, cls.instance):
            server.shutdown()
            server.server_close()

    def test_the_host_a_redirect_points_at_never_receives_the_key(self):
        for status in REDIRECTS:
            with self.subTest(status=status):
                ConfiguredInstance.status = status
                ConfiguredInstance.seen = []
                OtherHost.seen = []

                models, error = LocalProvider().discover_models(self.base_url, FAKE_KEY)

                self.assertTrue(ConfiguredInstance.seen)
                self.assertEqual(set(ConfiguredInstance.seen), {f"Bearer {FAKE_KEY}"})
                if status in FOLLOWED:
                    self.assertTrue(OtherHost.seen, "the redirect is followed")
                    self.assertEqual(set(OtherHost.seen), {None}, "and followed without the key")
                else:
                    self.assertEqual(OtherHost.seen, [])
                self.assertEqual(models, [])
                self.assertNotIn(FAKE_KEY, error)

    def test_the_error_says_that_the_key_stayed_behind(self):
        """Without it the operator reads a bare 401 for a key that is right."""
        ConfiguredInstance.status = 307
        _, error = LocalProvider().discover_models(self.base_url, FAKE_KEY)
        self.assertIn("HTTP Error 401", error)
        self.assertIn("after a redirect: the key is not sent", error)
        self.assertIn("baseUrl", error)

    def test_an_instance_without_a_key_gets_no_sentence_about_one(self):
        ConfiguredInstance.status = 307
        _, error = LocalProvider().discover_models(self.base_url, "")
        self.assertIn("HTTP Error 401", error)
        self.assertNotIn("the key", error)


if __name__ == "__main__":
    unittest.main()
