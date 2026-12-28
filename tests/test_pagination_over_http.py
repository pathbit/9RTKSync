"""Pagination reaches the browser: `?page_<grid>=2` shows the second page.

`pagination.py` and `render.py` already knew how to paginate, and their tests
call the renderer directly. What was missing was `web.py` handing it the query
string: over HTTP, the link to page 2 always reloaded the first one. These tests
start the server and request the page the way the browser does.
"""

import base64
import json
import os
import re
import sqlite3
import tempfile
import unittest
import urllib.request
from contextlib import closing

from nine_rtksync import pagination
from nine_rtksync import web as web_server
from nine_rtksync.config import Settings

# More than one page and less than two: the second exists and is not full.
TOTAL = pagination.PER_PAGE + 2


class TestPaginationOverHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmp_dir.name, "data.sqlite")
        with closing(sqlite3.connect(cls.db_path)) as conn, conn:
            conn.execute(
                "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
                "data TEXT, createdAt TEXT, updatedAt TEXT)"
            )
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT, models TEXT, kind TEXT)")
            for i in range(1, TOTAL + 1):
                conn.execute(
                    "INSERT INTO providerConnections VALUES (?,?,?,?,?,?)",
                    (f"c{i:02d}", "openai", f"account-page-{i:02d}", json.dumps({"apiKey": "sk-test"}),
                     "2026-09-12T00:00:00Z", "2026-09-12T00:00:00Z"),
                )

        cls.settings = Settings(
            db_path=cls.db_path, web_host="127.0.0.1", web_port=0,
            dashboard_user="admin", dashboard_password="strong-password",
            dashboard_auth_from_env=True,
        )
        cls.server = web_server.start_web_server(
            "127.0.0.1", 0, cls.db_path, router_url="", settings=cls.settings
        )
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.auth = base64.b64encode(b"admin:strong-password").decode()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp_dir.cleanup()

    def _names(self, path: str) -> set:
        req = urllib.request.Request(self.base_url + path)
        req.add_header("Authorization", f"Basic {self.auth}")
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = resp.read().decode("utf-8")
        return set(re.findall(r"account-page-\d\d", body))

    def test_the_second_page_shows_the_rows_the_first_one_does_not(self):
        first_page = self._names("/")
        second_page = self._names("/?page_connections=2")
        self.assertEqual(len(first_page), pagination.PER_PAGE)
        self.assertEqual(len(second_page), TOTAL - pagination.PER_PAGE)
        self.assertFalse(first_page & second_page, "page 2 repeated rows from page 1")

    def test_the_page_of_another_grid_does_not_move_this_one(self):
        self.assertEqual(self._names("/?page_models=2"), self._names("/"))


if __name__ == "__main__":
    unittest.main()
