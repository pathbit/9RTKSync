"""O `/healthz` só diz que o banco está pronto quando ele é mesmo deste gateway.

Antes bastava o arquivo existir. Um `data.sqlite` de outro projeto, ou um
arquivo que nem é SQLite, deixava o container saudável enquanto todo ciclo
falhava. A pergunta agora é a mesma que o ciclo faz: `gateway.banco_utilizavel`.
"""

import os
import sqlite3
import tempfile
import unittest
import unittest.mock
import urllib.error
import urllib.request

from nine_rtksync import gateway
from nine_rtksync import web as web_server
from nine_rtksync.config import Settings

GATEWAY_DB = (
    "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
    "data TEXT, createdAt TEXT, updatedAt TEXT)"
)
FOREIGN_DB = "CREATE TABLE contas (id INTEGER PRIMARY KEY, nome TEXT)"


class TestHealthzRefusesForeignDb(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "data.sqlite")
        self.server = None

    def tearDown(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
        self.tmp_dir.cleanup()

    def _healthz(self):
        settings = Settings(
            db_path=self.db_path, web_host="127.0.0.1", web_port=0,
            dashboard_user="admin", dashboard_password="senha-forte",
        )
        self.server = web_server.start_web_server(
            "127.0.0.1", 0, self.db_path, router_url="", settings=settings
        )
        url = f"http://127.0.0.1:{self.server.server_address[1]}/healthz"
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode()

    def _create_db(self, sql: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(sql)

    def test_the_database_of_this_gateway_is_ready(self):
        self._create_db(GATEWAY_DB)
        self.assertEqual(self._healthz(), (200, "OK"))

    def test_a_database_this_user_cannot_write_is_not_ready(self):
        # The compose file's user: differs from the gateway's uid: the file can
        # be read, every write fails. Asked through os.access so the test also
        # holds when the suite runs as root, for whom every file is writable.
        # Only the WRITE question is answered "no": with every question answered
        # "no" the file was refused as unreadable before the write check ran,
        # and this test passed with the write check removed.
        self._create_db(GATEWAY_DB)

        def readable_but_not_writable(_path, mode):
            return not mode & os.W_OK

        with unittest.mock.patch("nine_rtksync.gateway.os.access", side_effect=readable_but_not_writable):
            self.assertEqual(self._healthz(), (503, "DATABASE_NOT_READY"))

    def test_repeating_the_probe_does_not_open_the_database_every_time(self):
        # Sem sessão nem senha: quem repete o pedido não faz o SQLite ser aberto a cada vez.
        self._create_db(GATEWAY_DB)
        self.assertEqual(self._healthz(), (200, "OK"))
        url = f"http://127.0.0.1:{self.server.server_address[1]}/healthz"
        with unittest.mock.patch("sqlite3.connect", wraps=sqlite3.connect) as openings:
            for _ in range(3):
                urllib.request.urlopen(url, timeout=5).close()
            self.assertEqual(openings.call_count, 0)
            with unittest.mock.patch.object(gateway, "READINESS_TTL_SECONDS", 0, create=True):
                urllib.request.urlopen(url, timeout=5).close()
            self.assertEqual(openings.call_count, 1)

    def test_a_database_of_another_project_is_not_ready(self):
        self._create_db(FOREIGN_DB)
        self.assertEqual(self._healthz(), (503, "DATABASE_NOT_READY"))

    def test_a_file_that_is_not_sqlite_is_not_ready(self):
        with open(self.db_path, "w", encoding="utf-8") as file_path:
            file_path.write('{"providerConnections": []}\n' * 40)
        self.assertEqual(self._healthz(), (503, "DATABASE_NOT_READY"))

    def test_a_missing_database_is_not_ready(self):
        self.assertEqual(self._healthz(), (503, "DATABASE_NOT_READY"))


if __name__ == "__main__":
    unittest.main()
