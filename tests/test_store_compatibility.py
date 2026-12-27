"""A file at the right path is not, for that alone, a database of this gateway.

It can be another project's store, a corrupt file, or a database without the
connections table. Against those the cycle ended in a raw SQLite message after
having tried the combos, and the panel said the database was fine.

``banco_utilizavel`` answers before anything is read or written: whether the
file opens as SQLite and has the ``providerConnections`` table with the columns
the synchronizer uses, and a short reason when it does not.

Every secret in this file is fake.
"""

import errno
import hashlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nine_rtksync.cli import print_status_table
from nine_rtksync.config import Settings
from nine_rtksync.daemon import SyncEngine
from nine_rtksync.gateway import banco_utilizavel, carregar_painel, esquece_o_catalogo
from nine_rtksync.logs import get_logger

GATEWAY = "http://gateway.invalid:20128"

FAMILY_SCHEMA = """
    CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT,
        data TEXT, createdAt TEXT, updatedAt TEXT);
    CREATE TABLE providerNodes (id TEXT PRIMARY KEY, name TEXT);
    CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT UNIQUE, kind TEXT, models TEXT,
        createdAt TEXT, updatedAt TEXT);
    CREATE TABLE apiKeys (id TEXT PRIMARY KEY, key, name TEXT, machineId TEXT,
        isActive INTEGER, createdAt TEXT);
"""

# Another project's store: the same kind of data under other names. It even has
# combos and an active key, which the panel used to show and to send.
FOREIGN_SCHEMA = """
    CREATE TABLE provider_connections (id TEXT PRIMARY KEY, provider TEXT, name TEXT,
        access_token TEXT, refresh_token TEXT, expires_at TEXT, created_at TEXT, updated_at TEXT);
    CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT UNIQUE, kind TEXT, models TEXT,
        createdAt TEXT, updatedAt TEXT);
    CREATE TABLE apiKeys (id TEXT PRIMARY KEY, key, name TEXT, machineId TEXT,
        isActive INTEGER, createdAt TEXT);
    INSERT INTO provider_connections VALUES ('f1', 'claude', 'Foreign fake', 'access_fake',
        'refresh_fake', '2020-01-01T00:00:00Z', '2020-01-01T00:00:00Z', '2020-01-01T00:00:00Z');
    INSERT INTO combos VALUES ('c1', 'foreign-combo', 'fallback', '["x/fake-model"]', '', '');
    INSERT INTO apiKeys VALUES ('k1', 'sk-FAKE-foreign-000000000', 'fake', NULL, 1, '2020-01-01T00:00:00Z');
"""


def digest(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.db_path = os.path.join(self.folder, "data.sqlite")
        # The catalogue is memorized per gateway address for two minutes.
        esquece_o_catalogo()
        self.addCleanup(esquece_o_catalogo)

    def create(self, schema):
        con = sqlite3.connect(self.db_path)
        con.executescript(schema)
        con.commit()
        con.close()

    def seed(self, row_id, **data):
        con = sqlite3.connect(self.db_path)
        con.execute(
            "INSERT INTO providerConnections (id, provider, name, data, createdAt, updatedAt) VALUES (?,?,?,?,?,?)",
            (row_id, "claude", f"Fake {row_id}", json.dumps(data, separators=(",", ":")),
             "2026-01-01T00:00:00.000Z", "2026-01-01T00:00:00.000Z"),
        )
        con.commit()
        con.close()


class TestWhatIsAStoreOfThisGateway(StoreCase):
    def test_the_schema_of_the_family_is_usable(self):
        self.create(FAMILY_SCHEMA)
        self.assertEqual(banco_utilizavel(self.db_path), (True, ""))

    def test_more_columns_than_the_ones_used_are_fine(self):
        # The rewrites add columns of their own next to the ones every variant has.
        self.create(
            """
            CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, authType TEXT,
                name TEXT, email TEXT, priority INTEGER, isActive INTEGER, data TEXT,
                createdAt TEXT, updatedAt TEXT, tokenCiphertext BLOB, tokenWrappedDEK BLOB);
            """
        )
        self.assertEqual(banco_utilizavel(self.db_path), (True, ""))

    def test_column_names_are_compared_as_sqlite_compares_them(self):
        self.create(
            "CREATE TABLE providerConnections (ID TEXT, Provider TEXT, NAME TEXT, Data TEXT,"
            " createdat TEXT, UPDATEDAT TEXT);"
        )
        self.assertEqual(banco_utilizavel(self.db_path), (True, ""))

    def test_a_file_that_does_not_exist_is_not_usable(self):
        usable, reason = banco_utilizavel(self.db_path)
        self.assertFalse(usable)
        self.assertEqual(reason, f"SQLite database not found at: {self.db_path}")
        self.assertEqual(banco_utilizavel(""), (False, "SQLite database not found at: "))

    def test_a_file_that_is_not_sqlite_is_not_usable(self):
        Path(self.db_path).write_text("This is a synthetic invalid database.", encoding="utf-8")

        usable, reason = banco_utilizavel(self.db_path)

        self.assertFalse(usable)
        self.assertEqual(reason, f"file is not a database ({self.db_path})")

    def test_an_empty_file_is_not_usable(self):
        Path(self.db_path).write_bytes(b"")

        usable, reason = banco_utilizavel(self.db_path)

        self.assertFalse(usable)
        self.assertIn("the providerConnections table is missing", reason)

    def test_the_store_of_another_project_is_not_usable(self):
        self.create(FOREIGN_SCHEMA)

        usable, reason = banco_utilizavel(self.db_path)

        self.assertFalse(usable)
        self.assertEqual(
            reason,
            f"{self.db_path} is not a 9Router database: the providerConnections table is missing",
        )

    def test_a_connections_table_without_the_columns_used_is_not_usable(self):
        self.create("CREATE TABLE providerConnections (id TEXT PRIMARY KEY, data TEXT, updatedAt TEXT);")

        usable, reason = banco_utilizavel(self.db_path)

        self.assertFalse(usable)
        self.assertEqual(
            reason,
            f"{self.db_path} is not a 9Router database: "
            "providerConnections has no column provider, name, createdAt",
        )

    def test_a_directory_is_not_usable(self):
        usable, reason = banco_utilizavel(self.folder)
        self.assertFalse(usable)
        self.assertEqual(reason, f"{self.folder} is a directory, not a database file")

    def test_a_file_this_user_may_not_look_at_gets_the_reason_that_names_the_cure(self):
        self.create(FAMILY_SCHEMA)
        real_stat = os.stat

        def stat(path, *args, **kwargs):
            if os.fspath(path) == self.db_path:
                raise PermissionError(errno.EACCES, "Permission denied", self.db_path)
            return real_stat(path, *args, **kwargs)

        with patch("os.stat", side_effect=stat):
            usable, reason = banco_utilizavel(self.db_path)

        self.assertFalse(usable)
        self.assertIn("same uid:gid as the gateway", reason)
        self.assertNotIn("not found", reason)

    def test_what_sqlite_refuses_gets_the_reason_that_names_the_cure(self):
        self.create(FAMILY_SCHEMA)

        with patch("sqlite3.connect", side_effect=sqlite3.OperationalError("unable to open database file")):
            usable, reason = banco_utilizavel(self.db_path)

        self.assertFalse(usable)
        self.assertIn("same uid:gid as the gateway", reason)

    def test_the_reason_never_carries_what_the_store_holds(self):
        self.create(FOREIGN_SCHEMA)
        _, reason = banco_utilizavel(self.db_path)
        for secret in ("access_fake", "refresh_fake", "sk-FAKE-foreign-000000000"):
            self.assertNotIn(secret, reason)


class TestAskingLeavesNoTrace(StoreCase):
    def test_nothing_is_created_next_to_a_wal_database_nobody_has_open(self):
        con = sqlite3.connect(self.db_path)
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(FAMILY_SCHEMA)
        con.commit()
        con.close()
        before = (sorted(os.listdir(self.folder)), digest(self.db_path), os.stat(self.db_path).st_mtime_ns)
        self.assertEqual(before[0], ["data.sqlite"])

        self.assertEqual(banco_utilizavel(self.db_path), (True, ""))

        after = (sorted(os.listdir(self.folder)), digest(self.db_path), os.stat(self.db_path).st_mtime_ns)
        self.assertEqual(after, before)

    def test_what_the_gateway_has_only_in_its_wal_is_seen(self):
        # The gateway is up: the table exists, but only in the -wal file so far.
        gateway = sqlite3.connect(self.db_path)
        self.addCleanup(gateway.close)
        gateway.execute("PRAGMA journal_mode=WAL")
        gateway.execute("PRAGMA wal_autocheckpoint=0")
        gateway.executescript(FAMILY_SCHEMA)
        gateway.commit()
        self.assertTrue(os.path.exists(self.db_path + "-wal"))

        self.assertEqual(banco_utilizavel(self.db_path), (True, ""))

    def test_a_refused_store_is_left_byte_for_byte_as_it_was(self):
        self.create(FOREIGN_SCHEMA)
        before = (sorted(os.listdir(self.folder)), digest(self.db_path))

        banco_utilizavel(self.db_path)
        engine = SyncEngine(Settings(db_path=self.db_path, validate_credentials=False, enable_web=False))
        with self.assertLogs(get_logger(), level="INFO"):
            engine.sync_all()

        self.assertEqual((sorted(os.listdir(self.folder)), digest(self.db_path)), before)


class Handler:
    def __init__(self):
        self.reached = []

    def can_handle(self, conn):
        return True

    def check_and_refresh(self, conn, margin_seconds=0):
        self.reached.append(conn.id)
        return False, None, ["seen"]


class TestTheCycleRefusesAStoreThatIsNotOfThisGateway(StoreCase):
    def run_cycle(self):
        engine = SyncEngine(Settings(db_path=self.db_path, validate_credentials=False, enable_web=False))
        self.handler = Handler()
        engine.providers = [self.handler]
        with self.assertLogs(get_logger(), level="INFO") as captured:
            result = engine.sync_all()
        self.problems = [line for line in captured.output if line.startswith(("WARNING:", "ERROR:"))]
        return result

    def test_the_store_of_another_project_fails_with_one_clear_line(self):
        self.create(FOREIGN_SCHEMA)

        result = self.run_cycle()

        reason = f"{self.db_path} is not a 9Router database: the providerConnections table is missing"
        self.assertEqual(result, {"success": False, "error": reason})
        # One line, not the combos warning followed by the raw SQLite error.
        self.assertEqual(len(self.problems), 1, self.problems)
        self.assertIn(reason, self.problems[0])
        self.assertTrue(self.problems[0].startswith("ERROR:"))
        self.assertEqual(self.handler.reached, [])

    def test_a_corrupt_file_fails_with_one_clear_line(self):
        Path(self.db_path).write_text("This is a synthetic invalid database.", encoding="utf-8")

        result = self.run_cycle()

        self.assertEqual(result, {"success": False, "error": f"file is not a database ({self.db_path})"})
        self.assertEqual(len(self.problems), 1, self.problems)

    def test_a_connections_table_without_the_columns_used_is_refused(self):
        self.create(
            "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, data TEXT, updatedAt TEXT);"
            "INSERT INTO providerConnections VALUES ('r1', '{\"expiresAt\": 1893456000000}', '');"
        )
        before = digest(self.db_path)

        result = self.run_cycle()

        self.assertFalse(result["success"])
        self.assertIn("providerConnections has no column provider, name, createdAt", result["error"])
        self.assertEqual(len(self.problems), 1, self.problems)
        self.assertEqual(digest(self.db_path), before)

    def test_a_store_of_this_gateway_is_synchronized_as_before(self):
        self.create(FAMILY_SCHEMA)
        self.seed("row-a", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")

        result = self.run_cycle()

        self.assertTrue(result["success"])
        self.assertEqual(result["total_connections"], 1)
        self.assertEqual(self.handler.reached, ["row-a"])
        self.assertEqual(self.problems, [])

    def test_a_database_that_does_not_exist_yet_is_still_a_wait(self):
        result = self.run_cycle()

        self.assertTrue(result["success"])
        self.assertTrue(result["waiting_for_gateway"])
        self.assertEqual(self.problems, [])


class TestTheCommandLine(StoreCase):
    def status(self):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with patch("sys.stdout", out), patch("sys.stderr", err):
            try:
                print_status_table(Settings(db_path=self.db_path))
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def run_in_isolation(self, flag):
        source = Path(__file__).resolve().parents[1] / "src"
        with tempfile.TemporaryDirectory() as workspace:
            environment = {
                "PYTHONPATH": str(source),
                "HOST_HOME": workspace,
                "DATA_DIR": workspace,
                "LOG_DIR": os.path.join(workspace, "logs"),
                "LOG_TO_STDOUT": "0",
            }
            if os.name == "nt":
                environment["SystemRoot"] = os.environ["SystemRoot"]
            return subprocess.run(
                [sys.executable, "-m", "nine_rtksync", flag, "--db-path", self.db_path],
                cwd=workspace,
                env=environment,
                capture_output=True,
                text=True,
                timeout=30,
            )

    def test_status_of_the_store_of_another_project_exits_non_zero_with_the_reason(self):
        self.create(FOREIGN_SCHEMA)

        code, out, err = self.status()

        self.assertEqual(code, 1)
        self.assertEqual(
            err.strip(),
            f"[ERROR] {self.db_path} is not a 9Router database: the providerConnections table is missing",
        )
        self.assertEqual(out, "")

    def test_status_of_a_store_of_this_gateway_is_shown_as_before(self):
        self.create(FAMILY_SCHEMA)
        self.seed("row-a", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")

        code, out, err = self.status()

        self.assertEqual(code, 0)
        self.assertIn("Fake row-a", out)
        self.assertEqual(err, "")

    def test_once_and_status_exit_non_zero_without_a_traceback(self):
        self.create(FOREIGN_SCHEMA)
        reason = f"{self.db_path} is not a 9Router database: the providerConnections table is missing"

        for flag in ("--once", "--status"):
            with self.subTest(flag=flag):
                result = self.run_in_isolation(flag)

                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("no such table", result.stderr)
                self.assertNotIn("Synchronization completed", result.stdout)


class TestThePanelSaysTheStoreIsNotOk(StoreCase):
    def load(self):
        """The panel data with the network replaced; returns it and the bearers sent."""
        sent = []

        def answer(request, timeout=None):
            sent.append(request.get_header("Authorization"))
            raise OSError("no network in this test")

        with patch("urllib.request.urlopen", side_effect=answer):
            panel = carregar_painel(Settings(db_path=self.db_path, router_url=GATEWAY))
        return panel, sent

    def test_the_store_of_another_project_is_incompatible_and_nothing_of_it_is_used(self):
        self.create(FOREIGN_SCHEMA)

        panel, sent = self.load()

        self.assertEqual(panel["model_states"]["db"], "incompatible")
        self.assertEqual(panel["connections"], [])
        self.assertEqual(panel["combos"], [])
        self.assertEqual(panel["keys"], [])
        self.assertEqual(panel["counters"]["combos"], 0)
        # The key of a store that is not this gateway's is not sent anywhere.
        self.assertEqual(sent, [])
        self.assertEqual(panel["model_states"]["catalog"], "unreachable")

    def test_a_corrupt_file_is_incompatible(self):
        Path(self.db_path).write_text("This is a synthetic invalid database.", encoding="utf-8")

        panel, sent = self.load()

        self.assertEqual(panel["model_states"]["db"], "incompatible")
        self.assertEqual(sent, [])

    def test_a_file_that_does_not_exist_is_still_missing(self):
        panel, sent = self.load()

        self.assertEqual(panel["model_states"], {"catalog": "unreachable", "db": "missing"})
        self.assertEqual(sent, [])

    def test_a_store_of_this_gateway_is_still_ok(self):
        self.create(FAMILY_SCHEMA)
        self.seed("row-a", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")
        con = sqlite3.connect(self.db_path)
        con.execute("INSERT INTO apiKeys VALUES ('k1', 'sk-FAKE-family-0000000000', 'fake', NULL, 1, '2020-01-01T00:00:00Z')")
        con.commit()
        con.close()

        panel, sent = self.load()

        self.assertEqual(panel["model_states"]["db"], "ok")
        self.assertEqual([conn.id for conn in panel["connections"]], ["row-a"])
        self.assertEqual(sent, ["Bearer sk-FAKE-family-0000000000"])

    def test_the_eight_keys_are_always_there(self):
        self.create(FOREIGN_SCHEMA)

        panel, _ = self.load()

        self.assertEqual(
            list(panel),
            ["connections", "keys", "models", "combos", "findings", "counters", "probe", "model_states"],
        )


if __name__ == "__main__":
    unittest.main()
