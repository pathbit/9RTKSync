"""A gateway that keeps its state in a JSON file will never create the database.

n9router does (``<data>/db.json``, no SQLite at all), and so did 9Router before
it moved to SQLite. Against it the synchronizer said "waiting for the gateway
to create the database" in every cycle, forever, and ``--once`` exited 0.

Measured against nightwalker8x/n9router 0.4.70: the data folder holds
``db.json`` and ``backups/``; ``db/data.sqlite`` never appears.

Every secret in this file is fake.
"""

import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nine_rtksync.cli import print_status_table
from nine_rtksync.config import Settings
from nine_rtksync.daemon import SyncEngine
from nine_rtksync.gateway import find_json_state, db_is_usable, load_dashboard_data

FAMILY_SCHEMA = (
    "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
    "data TEXT, createdAt TEXT, updatedAt TEXT)"
)


class JsonStateCase(unittest.TestCase):
    """The layout the example compose gives: <data>/db/data.sqlite, with <data> shared."""

    def setUp(self):
        self.data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.data, True)
        os.mkdir(os.path.join(self.data, "db"))
        self.db_path = os.path.join(self.data, "db", "data.sqlite")
        self.json_path = os.path.join(self.data, "db.json")

    def json_state(self, path=None):
        Path(path or self.json_path).write_text('{"providerConnections": []}', encoding="utf-8")

    def files(self):
        return sorted(
            os.path.relpath(os.path.join(folder, name), self.data)
            for folder, _, names in os.walk(self.data)
            for name in names
        )


class TestTheReason(JsonStateCase):
    def test_a_json_state_file_beside_the_database_folder_is_named(self):
        self.json_state()

        usable, reason = db_is_usable(self.db_path)

        self.assertFalse(usable)
        self.assertIn(self.json_path, reason)
        self.assertIn("keeps its state in a JSON file", reason)
        self.assertIn("works only with the SQLite store", reason)

    def test_a_json_state_file_inside_the_database_folder_is_named_too(self):
        inside = os.path.join(self.data, "db", "db.json")
        self.json_state(inside)

        self.assertIn(inside, db_is_usable(self.db_path)[1])

    def test_without_a_json_state_file_the_database_is_just_not_there_yet(self):
        self.assertEqual(find_json_state(self.db_path), "")
        self.assertEqual(
            db_is_usable(self.db_path), (False, f"SQLite database not found at: {self.db_path}")
        )

    def test_a_json_file_left_behind_by_a_migration_does_not_refuse_the_database(self):
        import sqlite3
        from contextlib import closing

        self.json_state()
        with closing(sqlite3.connect(self.db_path)) as con, con:
            con.execute(FAMILY_SCHEMA)

        self.assertEqual(find_json_state(self.db_path), "")
        self.assertEqual(db_is_usable(self.db_path), (True, ""))

    def test_the_json_file_is_never_opened_or_changed(self):
        self.json_state()
        before = Path(self.json_path).read_bytes()

        with patch("builtins.open", side_effect=AssertionError("the state file was opened")):
            db_is_usable(self.db_path)

        self.assertEqual(Path(self.json_path).read_bytes(), before)


class TestTheCycleAndTheCommandLine(JsonStateCase):
    def cycle(self):
        engine = SyncEngine(Settings(db_path=self.db_path))
        with patch("nine_rtksync.daemon.log_msg") as log:
            result = engine.sync_all()
        return result, [call.args for call in log.call_args_list]

    def test_the_cycle_fails_with_the_reason_instead_of_waiting(self):
        self.json_state()

        result, logged = self.cycle()

        self.assertFalse(result["success"])
        self.assertNotIn("waiting_for_gateway", result)
        self.assertIn("keeps its state in a JSON file", result["error"])
        self.assertEqual([level for level, _ in logged], ["ERROR"])

    def test_the_cycle_creates_nothing_in_the_gateway_folder(self):
        self.json_state()
        before = self.files()

        self.cycle()

        self.assertEqual(self.files(), before)

    def test_without_the_json_file_the_cycle_still_waits(self):
        result, _ = self.cycle()

        self.assertTrue(result["success"])
        self.assertTrue(result["waiting_for_gateway"])

    def test_status_exits_non_zero_with_the_reason(self):
        self.json_state()
        out, err = io.StringIO(), io.StringIO()

        with patch("sys.stdout", out), patch("sys.stderr", err):
            with self.assertRaises(SystemExit) as stop:
                print_status_table(Settings(db_path=self.db_path))

        self.assertEqual(stop.exception.code, 1)
        self.assertTrue(err.getvalue().startswith("[ERROR] No SQLite database at "))
        self.assertEqual(out.getvalue(), "")

    def test_the_panel_calls_the_store_incompatible_not_missing(self):
        self.json_state()

        dashboard = load_dashboard_data(Settings(db_path=self.db_path))

        self.assertEqual(dashboard["model_states"]["db"], "incompatible")


if __name__ == "__main__":
    unittest.main()
