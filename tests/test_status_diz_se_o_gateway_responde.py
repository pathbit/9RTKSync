"""`GET /api/status` diz se o gateway respondeu, sem mudar o que `status` significa.

`status` continua sendo "online": quer dizer que ESTE serviço respondeu, e há
monitor que depende disso. Faltava a outra metade, o gateway atrás dele. O
campo `gatewayReachable` traz o resultado da mesma sondagem do `/healthz`:
`true`, `false`, ou `null` quando nenhum endereço de gateway foi configurado.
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
from http.server import BaseHTTPRequestHandler, HTTPServer

from nine_rtksync import web as web_server
from nine_rtksync.config import Settings


class GatewayDeMentira(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


def porta_fechada() -> int:
    """Uma porta do loopback em que ninguém escuta."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestStatusDizSeOGatewayResponde(unittest.TestCase):
    def setUp(self):
        web_server._gateway_probe_cache.clear()
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "data.sqlite")
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
                "data TEXT, createdAt TEXT, updatedAt TEXT)"
            )
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT, models TEXT, kind TEXT)")
        self.servidores = []

    def tearDown(self):
        for servidor in self.servidores:
            servidor.shutdown()
            servidor.server_close()
        web_server._gateway_probe_cache.clear()
        self.tmp_dir.cleanup()

    def _status(self, endereco_do_gateway: str) -> dict:
        settings = Settings(
            db_path=self.db_path, web_host="127.0.0.1", web_port=0,
            dashboard_user="admin", dashboard_password="senha-forte",
            dashboard_auth_from_env=True,
        )
        painel = web_server.start_web_server(
            "127.0.0.1", 0, self.db_path, router_url=endereco_do_gateway, settings=settings
        )
        self.servidores.append(painel)
        req = urllib.request.Request(f"http://127.0.0.1:{painel.server_address[1]}/api/status")
        req.add_header("Authorization", "Basic " + base64.b64encode(b"admin:senha-forte").decode())
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_a_gateway_that_answers_is_reachable(self):
        gateway = HTTPServer(("127.0.0.1", 0), GatewayDeMentira)
        threading.Thread(target=gateway.serve_forever, daemon=True).start()
        self.servidores.append(gateway)
        dados = self._status(f"http://127.0.0.1:{gateway.server_address[1]}")
        self.assertIs(dados["gatewayReachable"], True)
        self.assertEqual(dados["status"], "online")

    def test_a_gateway_that_does_not_answer_is_not_reachable(self):
        dados = self._status(f"http://127.0.0.1:{porta_fechada()}")
        self.assertIs(dados["gatewayReachable"], False)
        # `status` fala deste serviço, que respondeu.
        self.assertEqual(dados["status"], "online")

    def test_without_a_gateway_address_the_field_is_null(self):
        dados = self._status("")
        self.assertIn("gatewayReachable", dados)
        self.assertIsNone(dados["gatewayReachable"])


if __name__ == "__main__":
    unittest.main()
