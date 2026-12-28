"""A switched-off account is left alone; the local probe waits for a slow host and recovers cleanly."""

import json
import os
import shutil
import sqlite3
import tempfile
import unittest
import urllib.error
from contextlib import closing
from unittest.mock import patch

from nine_rtksync.config import Settings
from nine_rtksync.daemon import SyncEngine
from nine_rtksync.models import ConnectionRecord
from nine_rtksync.providers.local import LocalProvider

SERVER = "http://127.0.0.1:1/v1"


class SwitchedOffAccount(unittest.TestCase):
    def test_no_request_reaches_its_provider(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        db = os.path.join(folder, "data.sqlite")
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
                         "data TEXT, isActive INTEGER, createdAt TEXT, updatedAt TEXT)")
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT UNIQUE, kind TEXT, models TEXT, "
                         "createdAt TEXT, updatedAt TEXT)")
            conn.execute("INSERT INTO providerConnections VALUES ('c1', 'groq', 'off', ?, 0, '', '')",
                         (json.dumps({"apiKey": "gsk-fake"}),))
        asked = []

        def opened(director, request, *args, **kwargs):
            asked.append(getattr(request, "full_url", request))
            raise urllib.error.URLError("no network in this test")

        with patch("urllib.request.OpenerDirector.open", opened):
            SyncEngine(Settings(db_path=db, host_home=folder, router_url="http://gateway.invalid:1")).sync_all()

        self.assertEqual([url for url in asked if "groq" in url], [])


class LocalServer(unittest.TestCase):
    def test_the_probe_waits_for_a_slow_host(self):
        waited = []

        def opened(request, *args, timeout=None, **kwargs):
            waited.append(timeout)
            raise urllib.error.URLError("slow host")

        with patch("urllib.request.urlopen", opened):
            LocalProvider().discover_models(SERVER, "")

        self.assertGreaterEqual(min(waited), 10)

    def test_an_instance_that_answers_again_drops_the_old_probe_error(self):
        conn = ConnectionRecord(id="c", provider="ollama-local", name="local", data={
            "baseUrl": SERVER, "testStatus": "active", "lastError": "timed out",
            "lastErrorAt": "2026-12-26T00:00:00Z", "discoveredModels": ["qwen"]})

        with patch.object(LocalProvider, "discover_models", return_value=(["qwen"], "")):
            _, data, _ = LocalProvider().check_and_refresh(conn)

        self.assertNotIn("lastError", data or {"lastError": "nothing was written"})


class InstancesByName(unittest.TestCase):
    """A Docker service name is checked; an address that is not taken for local says why."""

    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.db = os.path.join(folder, "data.sqlite")
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
                         "data TEXT, isActive INTEGER, createdAt TEXT, updatedAt TEXT)")
        self.engine = SyncEngine(Settings(db_path=self.db, host_home=folder, validate_credentials=False,
                                          enable_web=False, combos_sync_enabled=False))

    def cycle(self, address):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("INSERT INTO providerConnections VALUES ('c1', 'ollama-local', 'llama', ?, 1, '', '')",
                         (json.dumps({"baseUrl": address}),))
        with patch.object(LocalProvider, "discover_models", return_value=(["llama3"], "")) as probe, \
                patch("nine_rtksync.daemon.log_msg") as log:
            summary = self.engine.sync_all()
        with closing(sqlite3.connect(self.db)) as conn, conn:
            stored = json.loads(conn.execute("SELECT data FROM providerConnections").fetchone()[0])
        return probe, [call.args[1] for call in log.call_args_list], summary, stored

    def test_a_service_name_is_probed(self):
        probe, _, _, stored = self.cycle("http://ollama:11434")
        probe.assert_called_once()
        self.assertEqual(stored["testStatus"], "active")

    def test_an_address_that_is_not_local_says_why_it_is_not_checked(self):
        probe, logged, summary, _ = self.cycle("http://192.168.1.10:11434")
        probe.assert_not_called()
        reasons = [line for line in logged if "192.168.1.10 is not recognised as a local instance" in line]
        self.assertEqual(len(reasons), 1, logged)
        self.assertIn("is not recognised as a local instance", " ".join(summary["details"][0]["actions"]))


if __name__ == "__main__":
    unittest.main()
