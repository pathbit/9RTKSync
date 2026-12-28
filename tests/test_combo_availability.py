"""Combos count only accounts that can serve them, and the offline one a real local model."""

import io
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error
from contextlib import closing
import unittest.mock

from nine_rtksync.combos import sync_combos
from nine_rtksync.config import Settings
from nine_rtksync.daemon import SyncEngine
from nine_rtksync.gateway import build_registered_models, read_catalog, forget_catalog
from nine_rtksync.models import ConnectionRecord


class Combos(unittest.TestCase):
    def setUp(self):
        handle, self.db = tempfile.mkstemp(suffix=".sqlite")
        os.close(handle)
        self.addCleanup(os.unlink, self.db)
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
                         "data TEXT, isActive INTEGER, createdAt TEXT, updatedAt TEXT)")
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT UNIQUE, kind TEXT, models TEXT, "
                         "createdAt TEXT, updatedAt TEXT)")

    def connect(self, provider, data, active=1):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("INSERT INTO providerConnections VALUES (?,?,?,?,?,'','')",
                         (f"{provider}-{active}-{len(data)}", provider, provider, json.dumps(data), active))

    def models(self, combo):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            row = conn.execute("SELECT models FROM combos WHERE id = ?", (combo,)).fetchone()
        return json.loads(row[0]) if row else None

    def test_a_disabled_or_rejected_account_adds_no_models(self):
        self.connect("groq", {"apiKey": "gsk-fake"}, active=0)
        self.connect("mistral", {"apiKey": "x", "credentialState": "invalid", "testStatus": "error"})
        sync_combos(self.db)
        self.assertIsNone(self.models("arsenal-rapido"))

    def test_a_key_refused_in_a_cycle_is_out_of_the_combos_of_that_cycle(self):
        self.connect("groq", {"apiKey": "gsk-fake"})
        self.connect("mistral", {"apiKey": "fake-mistral"})
        engine = SyncEngine(Settings(db_path=self.db, validate_credentials=True, enable_web=False))

        class Accepted:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def answer(request, timeout=None):
            if "groq" in request.full_url:
                raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b"{}"))
            return Accepted()

        for provider in engine.providers:
            if hasattr(provider, "opener"):
                provider.opener = answer
        with unittest.mock.patch("nine_rtksync.daemon.log_msg"):
            summary = engine.sync_all()

        self.assertTrue(summary["success"], summary)
        self.assertEqual(self.models("arsenal-rapido"), ["mistral/codestral-latest"])
        self.assertGreater(summary["combos_synced"], 0)

        # Neither a throttle nor a timeout proves the rejected key now works.
        failures = [TimeoutError("test timeout"), 429]

        def inconclusive(request, timeout=None):
            if "groq" not in request.full_url:
                return Accepted()
            failure = failures.pop()
            if isinstance(failure, TimeoutError):
                raise failure
            raise urllib.error.HTTPError(request.full_url, failure, "Throttled", {}, io.BytesIO())

        for provider in engine.providers:
            if hasattr(provider, "opener"):
                provider.opener = inconclusive
        for _ in range(2):
            with unittest.mock.patch("nine_rtksync.daemon.log_msg"):
                self.assertTrue(engine.sync_all()["success"])
            self.assertEqual(self.models("arsenal-rapido"), ["mistral/codestral-latest"])
        self.assertFalse(failures)

        # Turning the live check off restores the row and combo on disk.
        disabled = SyncEngine(Settings(db_path=self.db, validate_credentials=False, enable_web=False))
        with unittest.mock.patch("nine_rtksync.daemon.log_msg"):
            self.assertTrue(disabled.sync_all()["success"])
        self.assertIn("groq/openai/gpt-oss-120b", self.models("arsenal-rapido"))

    def test_the_offline_combo_uses_a_model_the_local_ollama_serves(self):
        self.connect("ollama-local", {"testStatus": "active",
                                      "discoveredModels": ["gpt-oss:120b-cloud", "llama3.2:3b",
                                                           "qwen2.5-coder:7b"]})
        sync_combos(self.db)
        self.assertEqual(self.models("arsenal-offline"), ["ollama-local/qwen2.5-coder:7b"])


class Catalogue(unittest.TestCase):
    def test_a_model_takes_the_best_account_of_its_provider(self):
        refused = ConnectionRecord.from_row({"id": "1", "provider": "gemini", "name": "refused",
                                             "apiKey": "x", "credentialState": "invalid"})
        working = ConnectionRecord.from_row({"id": "2", "provider": "gemini", "name": "working",
                                             "apiKey": "y", "testStatus": "active"})
        model = build_registered_models([{"id": "gemini/m", "provider": "gemini"}], [refused, working])[0]
        self.assertEqual(model.connection_name, "working")

    def test_an_aliased_model_finds_its_account(self):
        accounts = [ConnectionRecord.from_row({"id": p, "provider": p, "name": p})
                    for p in ("antigravity", "gemini-cli", "opencode-go")]
        entries = [{"id": f"{alias}/m", "provider": alias} for alias in ("ag", "gc", "ocg")]
        names = [m.connection_name for m in build_registered_models(entries, accounts)]
        self.assertEqual(names, ["antigravity", "gemini-cli", "opencode-go"])

    def test_no_key_is_asked_again_as_soon_as_one_exists(self):
        with tempfile.TemporaryDirectory() as folder:
            db = os.path.join(folder, "data.sqlite")
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("CREATE TABLE apiKeys (id TEXT, key TEXT, name TEXT, isActive INTEGER, createdAt TEXT)")
            forget_catalog()
            self.addCleanup(forget_catalog)
            url = "http://127.0.0.1:1"
            self.assertEqual(read_catalog(url, db)[0], "no_key")
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("INSERT INTO apiKeys VALUES ('1', 'sk-fake', 'k', 1, '')")
            self.assertNotEqual(read_catalog(url, db)[0], "no_key")


if __name__ == "__main__":
    unittest.main()
