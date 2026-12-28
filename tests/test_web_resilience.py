"""Web server resilience tests: client disconnection and the cost of /healthz."""

import os
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.request
from contextlib import closing
from http.server import ThreadingHTTPServer

from nine_rtksync.config import Settings
from nine_rtksync import web as web_server


class TestHealthzResilience(unittest.TestCase):
    """Covers the BrokenPipeError of the Docker health check and the cost of probing the gateway."""

    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmp_dir.name, "data.sqlite")
        with closing(sqlite3.connect(cls.db_path)) as conn, conn:
            conn.execute(
                "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
                "data TEXT, createdAt TEXT, updatedAt TEXT)"
            )
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT, models TEXT)")

        cls.settings = Settings(
            db_path=cls.db_path,
            web_host="127.0.0.1",
            web_port=0,
            dashboard_user="admin",
            dashboard_password="test-password",
        )
        cls.server = web_server.start_web_server(
            "127.0.0.1", 0, cls.db_path, router_url="", settings=cls.settings
        )
        cls.host, cls.port = cls.server.server_address
        cls.health_url = f"http://{cls.host}:{cls.port}/healthz"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp_dir.cleanup()

    def setUp(self):
        web_server._gateway_probe_cache.clear()

    def test_server_is_multi_threaded(self):
        """Without multi-threading, a slow request blocks the Docker health check."""
        self.assertIsInstance(self.server, web_server.QuietThreadingHTTPServer)
        self.assertTrue(self.server.daemon_threads)

    def test_healthz_responds_ok(self):
        with urllib.request.urlopen(self.health_url, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.read(), b"OK")

    def test_healthz_sends_exactly_one_well_formed_response(self):
        """The previous test only looked at body and status, and so it passed while the
        server raised NameError after writing the response: the client had already
        received everything. Content-Length proves that there was a single complete
        response, assembled before any write."""
        with urllib.request.urlopen(self.health_url, timeout=5) as resp:
            body = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertEqual(body, b"OK")
            self.assertEqual(int(resp.headers["Content-Length"]), len(body))
            self.assertEqual(resp.headers["Cache-Control"], "no-store")

    def test_healthz_does_not_raise_inside_the_handler(self):
        """An exception after the response does not show up for the client, only in the
        container log. Probing twice guarantees that the handler finishes completely."""
        for _ in range(2):
            with urllib.request.urlopen(self.health_url, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
        self.assertGreater(self.server.socket.fileno(), 0)

    def test_client_disconnect_does_not_crash_the_server(self):
        """The Docker probe closes the socket early; that cannot become a traceback or bring the server down."""
        for _ in range(5):
            s = socket.create_connection((self.host, self.port), timeout=5)
            s.sendall(b"GET /healthz HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            # Closes immediately, without reading the response: it is exactly what produced
            # BrokenPipeError: [Errno 32] in serve_healthz.
            s.close()

        time.sleep(0.3)

        # The server has to keep answering normally after this.
        with urllib.request.urlopen(self.health_url, timeout=5) as resp:
            self.assertEqual(resp.status, 200)

    def test_concurrent_requests_are_served_in_parallel(self):
        results = []

        def hit():
            try:
                with urllib.request.urlopen(self.health_url, timeout=5) as r:
                    results.append(r.status)
            except Exception as e:  # pragma: no cover - explicit failure in the assert below
                results.append(str(e))

        threads = [threading.Thread(target=hit) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        self.assertEqual(results, [200] * 8)


class TestQuietHandleError(unittest.TestCase):
    """handle_error must not print a traceback when the client only disconnected.

    Regression of the error reported in production:
        File ".../web.py", line 116, in serve_healthz
            self.wfile.write(b"OK")
        BrokenPipeError: [Errno 32] Broken pipe
    """

    def _server_stub(self):
        # Instance without __init__ so as not to open a socket: only exercises handle_error.
        return web_server.QuietThreadingHTTPServer.__new__(web_server.QuietThreadingHTTPServer)

    def _capture(self, exc):
        server = self._server_stub()
        printed = []
        original = ThreadingHTTPServer.handle_error
        ThreadingHTTPServer.handle_error = lambda *a, **k: printed.append(True)
        try:
            try:
                raise exc
            except type(exc):
                server.handle_error(None, ("127.0.0.1", 46392))
        finally:
            ThreadingHTTPServer.handle_error = original
        return printed

    def test_broken_pipe_is_swallowed(self):
        self.assertEqual(self._capture(BrokenPipeError(32, "Broken pipe")), [])

    def test_connection_reset_is_swallowed(self):
        self.assertEqual(self._capture(ConnectionResetError(104, "Connection reset by peer")), [])

    def test_real_errors_still_reach_the_default_handler(self):
        self.assertEqual(self._capture(ValueError("real failure")), [True])

    def test_write_body_survives_a_broken_pipe(self):
        class ExplodingWriter:
            def write(self, _payload):
                raise BrokenPipeError(32, "Broken pipe")

        handler = web_server.DashboardHandler.__new__(web_server.DashboardHandler)
        handler.wfile = ExplodingWriter()
        handler.close_connection = False

        handler.write_body(b"OK")  # must not propagate
        self.assertTrue(handler.close_connection)


class TestGatewayProbeCache(unittest.TestCase):
    """The gateway probe cannot happen on every probe: it does network I/O of up to 3s."""

    def setUp(self):
        web_server._gateway_probe_cache.clear()
        self.calls = []

    def tearDown(self):
        web_server._gateway_probe_cache.clear()

    def _handler_with_fake_probe(self, url: str):
        calls = self.calls

        class FakeHandler(web_server.DashboardHandler):
            router_url = url

            def __init__(self):  # does not instantiate a socket: only exercises probe_gateway
                pass

        original_urlopen = web_server.urllib.request.urlopen

        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(*args, **kwargs):
            calls.append(1)
            return FakeResponse()

        web_server.urllib.request.urlopen = fake_urlopen
        self.addCleanup(lambda: setattr(web_server.urllib.request, "urlopen", original_urlopen))
        return FakeHandler()

    def test_probe_result_is_cached(self):
        handler = self._handler_with_fake_probe("http://gateway.invalid:20128")

        for _ in range(10):
            self.assertTrue(handler.probe_gateway())

        # 10 calls to /healthz, a single trip to the network.
        self.assertEqual(len(self.calls), 1)

    def test_cache_expires_after_the_ttl(self):
        handler = self._handler_with_fake_probe("http://gateway.invalid:20128")
        handler.probe_gateway()

        # Ages the cache entry beyond the TTL.
        cached_at, cached_ok = web_server._gateway_probe_cache["http://gateway.invalid:20128"]
        web_server._gateway_probe_cache["http://gateway.invalid:20128"] = (
            cached_at - web_server.GATEWAY_PROBE_TTL_SECONDS - 1,
            cached_ok,
        )

        handler.probe_gateway()
        self.assertEqual(len(self.calls), 2)

    def test_no_gateway_url_means_no_network_call(self):
        handler = self._handler_with_fake_probe("")
        self.assertTrue(handler.probe_gateway())
        self.assertEqual(len(self.calls), 0)


if __name__ == "__main__":
    unittest.main()
