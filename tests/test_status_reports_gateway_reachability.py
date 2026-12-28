"""`GET /api/status` says whether the gateway answered, without changing what `status` means.

`status` stays "online": it means THIS service answered, and there are monitors
that depend on that. The other half was missing, the gateway behind it. The
`gatewayReachable` field carries the result of the same probe as `/healthz`:
`true`, `false`, or `null` when no gateway address was configured.
"""

import base64
import json
import os
import socket
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer

from nine_rtksync import web as web_server
from nine_rtksync.config import Settings


class FakeGateway(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


def closed_port() -> int:
    """A loopback port nobody listens on."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestStatusSaysWhetherGatewayAnswers(unittest.TestCase):
    def setUp(self):
        web_server._gateway_probe_cache.clear()
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "data.sqlite")
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
                "data TEXT, createdAt TEXT, updatedAt TEXT)"
            )
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT, models TEXT, kind TEXT)")
        self.servers = []

    def tearDown(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()
        web_server._gateway_probe_cache.clear()
        self.tmp_dir.cleanup()

    def _status(self, gateway_url: str) -> dict:
        settings = Settings(
            db_path=self.db_path, web_host="127.0.0.1", web_port=0,
            dashboard_user="admin", dashboard_password="strong-password",
            dashboard_auth_from_env=True,
        )
        dashboard = web_server.start_web_server(
            "127.0.0.1", 0, self.db_path, router_url=gateway_url, settings=settings
        )
        self.servers.append(dashboard)
        req = urllib.request.Request(f"http://127.0.0.1:{dashboard.server_address[1]}/api/status")
        req.add_header("Authorization", "Basic " + base64.b64encode(b"admin:strong-password").decode())
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_a_gateway_that_answers_is_reachable(self):
        gateway = HTTPServer(("127.0.0.1", 0), FakeGateway)
        threading.Thread(target=gateway.serve_forever, daemon=True).start()
        self.servers.append(gateway)
        data = self._status(f"http://127.0.0.1:{gateway.server_address[1]}")
        self.assertIs(data["gatewayReachable"], True)
        self.assertEqual(data["status"], "online")

    def test_a_gateway_that_does_not_answer_is_not_reachable(self):
        data = self._status(f"http://127.0.0.1:{closed_port()}")
        self.assertIs(data["gatewayReachable"], False)
        # `status` speaks about this service, which answered.
        self.assertEqual(data["status"], "online")

    def test_without_a_gateway_address_the_field_is_null(self):
        data = self._status("")
        self.assertIn("gatewayReachable", data)
        self.assertIsNone(data["gatewayReachable"])


if __name__ == "__main__":
    unittest.main()
