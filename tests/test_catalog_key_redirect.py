"""The key that reads the model catalogue goes to the configured gateway and nowhere else.

``urllib`` follows a 3xx answer and repeats the ordinary request headers at the
destination, ``Authorization`` included. Measured with two servers on the
loopback: the address configured as the gateway answered 302 pointing at
another host name, and that other host received ``Bearer <the gateway key>``,
for 301, 302, 303, 307 and 308 alike.

No mock here: two real HTTP servers and the real client. Every secret is fake.
"""

import http.server
import sys
import threading
import unittest

from nine_rtksync.gateway import fetch_gateway_models

FAKE_KEY = "sk-FAKE-catalogue-key-0000000"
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


class ConfiguredGateway(http.server.BaseHTTPRequestHandler):
    """The address in ROUTER_URL: records the bearer and answers with a redirect."""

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


class TestTheKeyDoesNotFollowARedirect(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.other = serve(OtherHost)
        cls.gateway = serve(ConfiguredGateway)
        # Another host NAME on purpose: the gateway is configured as 127.0.0.1.
        ConfiguredGateway.destination = f"http://localhost:{cls.other.server_address[1]}/v1/models"
        cls.gateway_url = f"http://127.0.0.1:{cls.gateway.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        for server in (cls.other, cls.gateway):
            server.shutdown()
            server.server_close()

    def test_the_host_a_redirect_points_at_never_receives_the_key(self):
        for status in REDIRECTS:
            with self.subTest(status=status):
                ConfiguredGateway.status = status
                ConfiguredGateway.seen = []
                OtherHost.seen = []

                state, models = fetch_gateway_models(self.gateway_url, FAKE_KEY)

                self.assertEqual(ConfiguredGateway.seen, [f"Bearer {FAKE_KEY}"])
                self.assertNotIn(f"Bearer {FAKE_KEY}", OtherHost.seen)
                expected = [None] if status in FOLLOWED else []
                self.assertEqual(OtherHost.seen, expected, "the redirect is followed without the key")
                self.assertEqual((state, models), ("unreachable", []))


if __name__ == "__main__":
    unittest.main()
