"""--status marks a refused account as an error, and one with nothing to report as neither."""

import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

from nine_rtksync.cli import print_status_table
from nine_rtksync.config import Settings


class StatusMarkers(unittest.TestCase):
    def test_a_refused_key_is_an_error_and_an_unchecked_one_is_not(self):
        handle, db = tempfile.mkstemp(suffix=".sqlite")
        os.close(handle)
        self.addCleanup(os.unlink, db)
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
                         "data TEXT, createdAt TEXT, updatedAt TEXT)")
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT UNIQUE, kind TEXT, models TEXT, "
                         "createdAt TEXT, updatedAt TEXT)")
            for name, data in (("refused-key", {"apiKey": "k", "testStatus": "error", "credentialState": "invalid"}),
                               ("never-checked", {"apiKey": "k"})):
                conn.execute("INSERT INTO providerConnections VALUES (?, 'groq', ?, ?, '', '')",
                             (name, name, json.dumps(data)))
        out = io.StringIO()

        with patch("sys.stdout", out):
            print_status_table(Settings(db_path=db))

        lines = {name: next(line for line in out.getvalue().splitlines() if name in line)
                 for name in ("refused-key", "never-checked")}
        self.assertIn("[ERROR]", lines["refused-key"])
        self.assertNotIn("[ERROR]", lines["never-checked"])


if __name__ == "__main__":
    unittest.main()
