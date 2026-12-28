"""A database this user may not open is not a database still to be created.

MEASURED: one gateway variant runs as uid 10001 and keeps its data directory in
mode 0700; the documented sidecar runs as 1000:1000. ``os.path.exists`` answers
False both for "it is not there" and for "you may not look", so the sidecar
waited forever for a database that already existed, saying it was waiting for
the gateway to create it.

The two cases are told apart here: the first keeps waiting, the second is an
error of the cycle whose message names the cure.
"""

import errno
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
from nine_rtksync.gateway import db_permission_error, get_db_connection
from nine_rtksync.logs import get_logger

CURE = "same uid:gid as the gateway"
WHERE_THE_CURE_GOES = "user: line of the compose file"
READ_ONLY = "attempt to write a readonly database"
CANNOT_OPEN = "unable to open database file"

REAL_STAT = os.stat
REAL_ACCESS = os.access


def make_store(path):
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT,
            data TEXT, createdAt TEXT, updatedAt TEXT);
        CREATE TABLE providerNodes (id TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT UNIQUE, kind TEXT, models TEXT,
            createdAt TEXT, updatedAt TEXT);
        """
    )
    con.commit()
    con.close()


def closed_to_this_user(directory):
    """The system refuses to look into `directory`, as it does to another uid."""

    def stat(path, *args, **kwargs):
        if os.fspath(path).startswith(directory + os.sep):
            raise PermissionError(errno.EACCES, "Permission denied", os.fspath(path))
        return REAL_STAT(path, *args, **kwargs)

    return patch("os.stat", side_effect=stat)


def not_writable(db_path):
    """The file is there and can be seen, but this user may not write it."""

    def access(path, mode, *args, **kwargs):
        if os.fspath(path) == db_path and mode & os.W_OK:
            return False
        return REAL_ACCESS(path, mode, *args, **kwargs)

    return patch("os.access", side_effect=access)


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.db_dir = os.path.join(self.base, "gateway", "db")
        os.makedirs(self.db_dir)
        self.db_path = os.path.join(self.db_dir, "data.sqlite")
        make_store(self.db_path)

    def seed(self, row_id, **data):
        con = sqlite3.connect(self.db_path)
        con.execute(
            "INSERT INTO providerConnections VALUES (?,?,?,?,?,?)",
            (row_id, "claude", f"Fake {row_id}", json.dumps(data, separators=(",", ":")),
             "2026-01-01T00:00:00.000Z", "2026-01-01T00:00:00.000Z"),
        )
        con.commit()
        con.close()

    def stored(self, row_id):
        con = sqlite3.connect(self.db_path)
        row = con.execute("SELECT data FROM providerConnections WHERE id = ?", (row_id,)).fetchone()
        con.close()
        return json.loads(row[0])


class TestTheReasonNamesTheCure(StoreCase):
    def test_a_database_that_does_not_exist_yet_is_not_a_refusal(self):
        self.assertEqual(db_permission_error(os.path.join(self.db_dir, "not-yet.sqlite")), "")
        self.assertEqual(db_permission_error(os.path.join(self.base, "no-such-dir", "data.sqlite")), "")
        self.assertEqual(db_permission_error(""), "")

    def test_a_database_this_user_can_use_gives_no_reason(self):
        self.assertEqual(db_permission_error(self.db_path), "")

    def test_a_directory_closed_to_this_user_is_a_refusal_that_names_the_cure(self):
        with closed_to_this_user(self.db_dir):
            self.assertFalse(os.path.exists(self.db_path), "this is what made the sidecar wait")
            reason = db_permission_error(self.db_path)

        owner = REAL_STAT(self.db_dir)
        self.assertIn(self.db_path, reason)
        self.assertIn(CURE, reason)
        self.assertIn(WHERE_THE_CURE_GOES, reason)
        self.assertIn(f"runs as uid:gid {os.getuid()}:{os.getgid()}", reason)
        # The owner of the nearest path that can be seen is the number the
        # operator has to write in the compose file.
        self.assertIn(f"{self.db_dir} belongs to {owner.st_uid}:{owner.st_gid}", reason)

    def test_a_file_this_user_may_not_write_is_a_refusal(self):
        with not_writable(self.db_path):
            reason = db_permission_error(self.db_path)

        self.assertIn(CURE, reason)
        self.assertIn(f"{self.db_path} belongs to", reason)

    def test_what_sqlite_says_when_access_is_refused_is_a_refusal(self):
        for said in (CANNOT_OPEN, READ_ONLY):
            with self.subTest(said=said):
                reason = db_permission_error(self.db_path, sqlite3.OperationalError(said))
                self.assertIn(said, reason)
                self.assertIn(CURE, reason)

    def test_a_directory_in_place_of_the_file_is_not_a_refusal_of_access(self):
        # SQLite cannot open a directory either, and the uid is not the cure.
        self.assertEqual(db_permission_error(self.db_dir), "")
        self.assertEqual(db_permission_error(self.db_dir, sqlite3.OperationalError(CANNOT_OPEN)), "")
        with self.assertRaises(sqlite3.OperationalError):
            get_db_connection(self.db_dir)

    def test_any_other_failure_is_not_a_refusal_of_access(self):
        for error in (
            sqlite3.OperationalError("database is locked"),
            sqlite3.DatabaseError("file is not a database"),
            sqlite3.OperationalError("no such table: providerConnections"),
            # A handler that may not read a credential file of the host is not
            # the database refusing anything.
            PermissionError(errno.EACCES, "Permission denied", "/fake/host/credentials.json"),
            OSError(READ_ONLY),
            ValueError(CANNOT_OPEN),
        ):
            with self.subTest(error=error):
                self.assertEqual(db_permission_error(self.db_path, error), "")


class TestOpeningTheDatabase(StoreCase):
    def test_a_closed_directory_is_not_reported_as_a_missing_database(self):
        with closed_to_this_user(self.db_dir):
            with self.assertRaises(PermissionError) as raised:
                get_db_connection(self.db_path)

        self.assertIn(CURE, str(raised.exception))
        self.assertNotIn("not found", str(raised.exception))

    def test_a_missing_database_is_still_reported_as_missing(self):
        with self.assertRaises(FileNotFoundError) as raised:
            get_db_connection(os.path.join(self.db_dir, "not-yet.sqlite"))

        self.assertIn("SQLite database not found at", str(raised.exception))

    def test_a_file_sqlite_may_not_open_names_the_cure(self):
        with patch("sqlite3.connect", side_effect=sqlite3.OperationalError(CANNOT_OPEN)):
            with self.assertRaises(PermissionError) as raised:
                get_db_connection(self.db_path)

        self.assertIn(CURE, str(raised.exception))
        self.assertIn(CANNOT_OPEN, str(raised.exception))

    def test_any_other_failure_to_open_is_raised_as_it_is(self):
        with patch("sqlite3.connect", side_effect=sqlite3.OperationalError("database is locked")):
            with self.assertRaises(sqlite3.OperationalError):
                get_db_connection(self.db_path)


class Handler:
    """Stands for every handler: records what reaches it and renews everything."""

    def __init__(self):
        self.reached = []

    def can_handle(self, conn):
        return True

    def check_and_refresh(self, conn, margin_seconds=0):
        self.reached.append(conn.id)
        return True, {**conn.data, "accessToken": "renewed_fake"}, ["Token renewed"]


class CycleCase(StoreCase):
    def run_cycle(self, combos=False):
        engine = SyncEngine(Settings(
            db_path=self.db_path, validate_credentials=False, enable_web=False, combos_sync_enabled=combos,
        ))
        self.handler = Handler()
        engine.providers = [self.handler]
        with self.assertLogs(get_logger(), level="INFO") as captured:
            result = engine.sync_all()
        self.refusals = [line for line in captured.output if "No access to the gateway database" in line]
        return result


class TestTheCycleSaysWhyItCannotUseTheDatabase(CycleCase):
    def test_a_closed_directory_is_an_error_of_the_cycle_not_a_wait(self):
        with closed_to_this_user(self.db_dir):
            result = self.run_cycle()

        self.assertFalse(result["success"])
        self.assertNotIn("waiting_for_gateway", result)
        self.assertIn(CURE, result["error"])
        self.assertIn(WHERE_THE_CURE_GOES, result["error"])
        self.assertEqual(len(self.refusals), 1)
        self.assertTrue(self.refusals[0].startswith("ERROR:"))

    def test_a_database_that_does_not_exist_yet_is_still_a_wait(self):
        os.remove(self.db_path)

        result = self.run_cycle()

        self.assertTrue(result["success"])
        self.assertTrue(result["waiting_for_gateway"])
        self.assertEqual(self.refusals, [])

    def test_a_database_that_may_not_be_written_stops_the_cycle_before_any_handler(self):
        # A token renewed against a database that cannot be written is lost.
        self.seed("row-a", accessToken="access_fake", expiresAt="2020-01-01T00:00:00.000Z")

        with not_writable(self.db_path):
            result = self.run_cycle()

        self.assertFalse(result["success"])
        self.assertIn(CURE, result["error"])
        self.assertEqual(self.handler.reached, [])
        self.assertEqual(self.stored("row-a")["accessToken"], "access_fake")

    def test_a_database_this_user_can_use_is_synchronized_as_before(self):
        self.seed("row-a", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")

        result = self.run_cycle()

        self.assertTrue(result["success"])
        self.assertEqual(self.handler.reached, ["row-a"])
        self.assertEqual(self.stored("row-a")["accessToken"], "renewed_fake")
        self.assertEqual(self.refusals, [])


class TestSqliteRefusingAccessDuringTheCycle(CycleCase):
    def test_a_refused_normalization_write_ends_the_cycle_with_the_cure(self):
        self.seed("row-a", accessToken="access_fake", expiresAt=1893456000000)   # to be normalized
        self.seed("row-b", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")

        with patch("nine_rtksync.daemon.update_connection_data",
                   side_effect=sqlite3.OperationalError(READ_ONLY)):
            result = self.run_cycle()

        self.assertFalse(result["success"])
        self.assertIn(CURE, result["error"])
        self.assertIn(READ_ONLY, result["error"])
        # Nothing else can be written either: no later row reaches a handler.
        self.assertEqual(self.handler.reached, [])
        self.assertEqual(len(self.refusals), 1)

    def test_a_refused_write_after_a_handler_ends_the_cycle_with_the_cure(self):
        self.seed("row-a", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")
        self.seed("row-b", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")

        with patch("nine_rtksync.daemon.update_connection_data",
                   side_effect=sqlite3.OperationalError(READ_ONLY)):
            result = self.run_cycle()

        self.assertFalse(result["success"])
        self.assertIn(CURE, result["error"])
        self.assertEqual(self.handler.reached, ["row-a"])

    def test_a_refused_combo_write_ends_the_cycle_with_the_cure(self):
        self.seed("row-a", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")

        with patch("nine_rtksync.daemon.sync_combos", side_effect=sqlite3.OperationalError(READ_ONLY)):
            result = self.run_cycle(combos=True)

        self.assertFalse(result["success"])
        self.assertIn(CURE, result["error"])
        self.assertEqual(self.handler.reached, [])

    def test_a_refused_read_ends_the_cycle_with_the_cure(self):
        with patch("nine_rtksync.daemon.get_all_connections",
                   side_effect=sqlite3.OperationalError(CANNOT_OPEN)):
            result = self.run_cycle()

        self.assertFalse(result["success"])
        self.assertIn(CURE, result["error"])
        self.assertIn(CANNOT_OPEN, result["error"])

    def test_any_other_failure_to_read_is_reported_as_before(self):
        with patch("nine_rtksync.daemon.get_all_connections",
                   side_effect=sqlite3.OperationalError("database is locked")):
            result = self.run_cycle()

        self.assertEqual(result, {"success": False, "error": "database is locked"})
        self.assertEqual(self.refusals, [])

    def test_a_handler_that_may_not_read_a_host_file_is_not_the_database(self):
        self.seed("row-a", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")
        self.seed("row-b", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")

        class Denied(Handler):
            def check_and_refresh(self, conn, margin_seconds=0):
                self.reached.append(conn.id)
                raise PermissionError(errno.EACCES, "Permission denied", "/fake/host/credentials.json")

        engine = SyncEngine(Settings(db_path=self.db_path, validate_credentials=False, enable_web=False,
                                     combos_sync_enabled=False))
        handler = Denied()
        engine.providers = [handler]
        with self.assertLogs(get_logger(), level="INFO"):
            result = engine.sync_all()

        # The cycle goes on to the next row, and the error is the row's.
        self.assertEqual(handler.reached, ["row-a", "row-b"])
        self.assertNotIn("error", result)
        self.assertEqual(len(result["errors"]), 2)


class TestStatus(StoreCase):
    def status(self):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with patch("sys.stdout", out), patch("sys.stderr", err):
            try:
                print_status_table(Settings(db_path=self.db_path))
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def test_a_closed_directory_exits_non_zero_with_the_cure(self):
        with closed_to_this_user(self.db_dir):
            code, _, err = self.status()

        self.assertEqual(code, 1)
        self.assertIn(CURE, err)
        self.assertIn(WHERE_THE_CURE_GOES, err)
        self.assertNotIn("not found", err)

    def test_what_sqlite_refuses_while_reading_names_the_cure(self):
        with patch("nine_rtksync.cli.get_all_connections", side_effect=sqlite3.OperationalError(READ_ONLY)):
            code, _, err = self.status()

        self.assertEqual(code, 1)
        self.assertIn(CURE, err)

    def test_a_database_that_can_be_read_but_not_written_is_shown_and_exits_non_zero(self):
        # --status only reads, but no cycle can finish: a script must not read this as healthy.
        self.seed("row-a", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")

        with not_writable(self.db_path):
            code, out, err = self.status()

        self.assertEqual(code, 1)
        self.assertIn("Fake row-a", out)
        self.assertIn(CURE, err)


@unittest.skipUnless(hasattr(os, "geteuid"), "needs POSIX users and file modes")
class TestTheCommandLineAsAnotherUser(unittest.TestCase):
    """The measured case, for real: no mock between the program and the system."""

    SOMEONE_ELSE = 65534

    def setUp(self):
        self.source = Path(__file__).resolve().parents[1] / "src"
        self.base = tempfile.mkdtemp()
        os.chmod(self.base, 0o755)
        self.addCleanup(shutil.rmtree, self.base, True)
        self.closed = os.path.join(self.base, "gateway", "db")
        os.makedirs(self.closed)
        self.db_path = os.path.join(self.closed, "data.sqlite")
        make_store(self.db_path)
        self.workspace = os.path.join(self.base, "sidecar")
        os.makedirs(self.workspace)
        os.chmod(self.workspace, 0o777)

        self.owner = os.stat(self.closed)
        self.as_someone_else = {}
        if os.geteuid() == 0:
            # No mode closes a directory to root, so the gateway is root here
            # and the program runs as somebody else.
            os.chmod(self.closed, 0o700)
            self.as_someone_else = {
                "user": self.SOMEONE_ELSE, "group": self.SOMEONE_ELSE, "extra_groups": [],
            }
        else:
            # Mode 000 closes it even to its owner.
            os.chmod(self.closed, 0o000)
        self.addCleanup(os.chmod, self.closed, 0o700)

        probe = self.run_python("-c", "import nine_rtksync")
        if probe.returncode != 0:
            self.skipTest("the package cannot be imported by an unprivileged user here")

    def run_python(self, *arguments):
        environment = {
            "PYTHONPATH": str(self.source),
            "HOST_HOME": self.workspace,
            "DATA_DIR": self.workspace,
            "LOG_DIR": os.path.join(self.workspace, "logs"),
            "LOG_TO_STDOUT": "0",
        }
        return subprocess.run(
            [sys.executable, *arguments],
            cwd=self.workspace,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
            **self.as_someone_else,
        )

    def test_once_exits_non_zero_with_the_cure_instead_of_waiting(self):
        result = self.run_python("-m", "nine_rtksync", "--once", "--db-path", self.db_path)

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Synchronization failed: No access to the gateway database", result.stderr)
        self.assertIn(CURE, result.stderr)
        self.assertIn(WHERE_THE_CURE_GOES, result.stderr)
        self.assertIn(f"{self.closed} belongs to {self.owner.st_uid}:{self.owner.st_gid}", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("Waiting for the gateway", result.stdout)

    def test_status_exits_non_zero_with_the_cure(self):
        result = self.run_python("-m", "nine_rtksync", "--status", "--db-path", self.db_path)

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(CURE, result.stderr)
        self.assertIn(WHERE_THE_CURE_GOES, result.stderr)
        self.assertNotIn("not found", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


class TestWhereTheDatabaseIsLookedFor(unittest.TestCase):
    HOST_HOME = "/fake/host/home"
    FIRST = "/app/data/db/data.sqlite"
    GO_REWRITES = "/data/db/data.sqlite"
    NATIVE = "/fake/host/home/.9router/db/data.sqlite"

    def resolve(self, existing, db_path=None):
        """DB_PATH of the settings when exactly the paths in `existing` exist."""
        environment = {"HOST_HOME": self.HOST_HOME}
        if db_path is not None:
            environment["DB_PATH"] = db_path
        with patch.dict(os.environ, environment):
            if db_path is None:
                os.environ.pop("DB_PATH", None)
            with patch("os.path.exists", side_effect=lambda path: path in existing):
                return Settings.from_env(env_file=os.path.join(self.HOST_HOME, "no-such.env")).db_path

    def test_the_location_of_the_go_rewrites_is_found(self):
        self.assertEqual(self.resolve({self.GO_REWRITES}), self.GO_REWRITES)

    def test_the_location_of_the_native_install_is_found(self):
        self.assertEqual(self.resolve({self.NATIVE}), self.NATIVE)

    def test_a_location_that_was_already_searched_still_wins(self):
        for known in (
            "/app/data/db/data.sqlite",
            "/app/data/data.sqlite",
            "/app/data/storage.sqlite",
            "/fake/host/home/.9router/data/db/data.sqlite",
            "/fake/host/home/.9router/data.sqlite",
        ):
            with self.subTest(known=known):
                self.assertEqual(self.resolve({known, self.GO_REWRITES, self.NATIVE}), known)

    def test_db_path_wins_over_every_location(self):
        chosen = "/somewhere/else/data.sqlite"
        self.assertEqual(self.resolve({self.FIRST, self.GO_REWRITES, self.NATIVE}, db_path=chosen), chosen)

    def test_nothing_found_still_falls_back_to_the_first_location(self):
        self.assertEqual(self.resolve(set()), self.FIRST)


if __name__ == "__main__":
    unittest.main()
