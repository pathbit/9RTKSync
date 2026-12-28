"""One row that cannot be read must not stop the cycle for the rows after it.

A payload that is a list, ``null`` or text that is not JSON, a lock whose value
cannot be converted, a handler that fails while deciding whether a row is its
own: each of these ended the whole cycle, in every cycle, and the connections
after that row were never looked at. ``--status`` ended in a TypeError when the
name of a connection was NULL, which the gateway's schema allows.

A payload that is not a JSON object is also never rewritten: a handler's result
would put an object where the gateway had stored something else.

Every secret in this file is fake.
"""

import gc
import io
import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from nine_rtksync.cli import print_status_table
from nine_rtksync.config import Settings
from nine_rtksync.daemon import PAYLOAD_NOT_AN_OBJECT, SyncEngine
from nine_rtksync.gateway import load_dashboard_data, forget_catalog, get_all_connections
from nine_rtksync.logs import get_logger

GOOD = '{"accessToken":"access_fake","expiresAt":"2099-01-01T00:00:00.000Z"}'

# What the gateway is not expected to store, and what must survive untouched.
NOT_AN_OBJECT = ("[]", "null", "5", '"text"', "this is not JSON", "enc:v1:0011223344:00:5566")


class Handler:
    """Stands for every handler: takes any row and writes a status to it."""

    def __init__(self):
        self.reached = []

    def can_handle(self, conn):
        return True

    def check_and_refresh(self, conn, margin_seconds=0):
        self.reached.append(conn.id)
        return False, {**conn.data, "testStatus": "active"}, ["checked"]


class RowsCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.db_path = os.path.join(self.folder, "data.sqlite")
        con = sqlite3.connect(self.db_path)
        # As in the gateway: name is nullable, data is not.
        con.executescript(
            """
            CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT NOT NULL, name TEXT,
                data TEXT NOT NULL, createdAt TEXT NOT NULL, updatedAt TEXT NOT NULL);
            CREATE TABLE providerNodes (id TEXT PRIMARY KEY, name TEXT);
            CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT UNIQUE, kind TEXT, models TEXT,
                createdAt TEXT, updatedAt TEXT);
            """
        )
        con.commit()
        con.close()
        forget_catalog()
        self.addCleanup(forget_catalog)

    def insert(self, row_id, data_text, name="Fake"):
        con = sqlite3.connect(self.db_path)
        con.execute(
            "INSERT INTO providerConnections VALUES (?,?,?,?,?,?)",
            (row_id, "claude", name, data_text, "2026-01-01T00:00:00.000Z", "2026-01-01T00:00:00.000Z"),
        )
        con.commit()
        con.close()

    def stored(self, row_id):
        con = sqlite3.connect(self.db_path)
        row = con.execute("SELECT data FROM providerConnections WHERE id = ?", (row_id,)).fetchone()
        con.close()
        return row[0]

    def run_cycle(self, handler=None):
        engine = SyncEngine(Settings(
            db_path=self.db_path, validate_credentials=False, enable_web=False, combos_sync_enabled=False,
        ))
        self.handler = handler or Handler()
        engine.providers = [self.handler]
        with self.assertLogs(get_logger(), level="INFO") as captured:
            result = engine.sync_all()
        self.log = captured.output
        return result


class TestAPayloadThatIsNotAnObject(RowsCase):
    def test_the_rows_after_it_are_still_synchronized(self):
        for payload in NOT_AN_OBJECT:
            with self.subTest(payload=payload):
                self.setUp()
                self.insert("before", GOOD)
                self.insert("odd", payload)
                self.insert("after", GOOD)

                result = self.run_cycle()

                self.assertEqual(self.handler.reached, ["before", "after"])
                self.assertEqual(result["total_connections"], 3)
                self.assertIn('"testStatus":"active"', self.stored("after"))

    def test_it_is_left_exactly_as_the_gateway_wrote_it(self):
        for payload in NOT_AN_OBJECT:
            with self.subTest(payload=payload):
                self.setUp()
                self.insert("odd", payload)

                self.run_cycle()

                self.assertEqual(self.stored("odd"), payload)
                self.assertEqual(self.handler.reached, [])

    def test_the_log_and_the_result_say_so_once_per_row(self):
        self.insert("odd", "[]")
        self.insert("after", GOOD)

        result = self.run_cycle()

        said = [line for line in self.log if PAYLOAD_NOT_AN_OBJECT in line]
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("WARNING:"))
        odd = next(detail for detail in result["details"] if detail["id"] == "odd")
        self.assertEqual(odd["actions"], [PAYLOAD_NOT_AN_OBJECT])
        # The other rows were synchronized: the cycle did what it could.
        self.assertTrue(result["success"])

    def test_an_empty_object_is_an_object(self):
        self.insert("empty", "{}")

        self.run_cycle()

        self.assertEqual(self.handler.reached, ["empty"])

    def test_the_reader_hands_out_only_objects(self):
        for payload in NOT_AN_OBJECT:
            with self.subTest(payload=payload):
                self.setUp()
                self.insert("odd", payload)

                (record,) = get_all_connections(self.db_path)

                self.assertEqual(record.data, {})
                self.assertEqual(record.data_raw, payload)
                # What the dashboard and --status ask of every record.
                self.assertFalse(record.is_oauth)
                self.assertFalse(record.has_api_key)

    def test_the_panel_data_loads_with_such_a_row_in_the_store(self):
        self.insert("odd", "null")
        self.insert("after", GOOD)

        with patch("urllib.request.urlopen", side_effect=OSError("no network in this test")):
            panel = load_dashboard_data(Settings(db_path=self.db_path, router_url="http://gateway.invalid:20128"))

        self.assertEqual([conn.id for conn in panel["connections"]], ["odd", "after"])
        self.assertEqual([conn.is_oauth for conn in panel["connections"]], [False, True])


class TestARowThatFailsOnItsOwn(RowsCase):
    def test_a_row_the_normalizer_fails_on_is_an_error_of_that_row_only(self):
        from nine_rtksync import daemon

        self.insert("odd", '{"accessToken":"access_fake","marker":"odd"}')
        self.insert("after", GOOD)
        normalize = daemon.normalize_connection_data

        def fails_on_the_odd_row(data):
            if data.get("marker") == "odd":
                raise OverflowError("cannot convert float infinity to integer")
            return normalize(data)

        with patch.object(daemon, "normalize_connection_data", side_effect=fails_on_the_odd_row):
            result = self.run_cycle()

        self.assertEqual(self.handler.reached, ["after"])
        self.assertFalse(result["success"])
        self.assertEqual(len(result["errors"]), 1)
        self.assertIn("[claude · Fake]", result["errors"][0])
        odd = next(detail for detail in result["details"] if detail["id"] == "odd")
        self.assertTrue(odd["actions"][0].startswith("Normalization error:"))
        self.assertEqual(self.stored("odd"), '{"accessToken":"access_fake","marker":"odd"}')

    def test_a_lock_that_is_not_an_instant_is_not_an_error(self):
        """Infinity used to raise in the normalizer; it is now simply not an instant."""
        stored = '{"accessToken":"access_fake","rateLimitedUntil":"inf"}'
        self.insert("odd", stored)
        self.insert("after", GOOD)

        result = self.run_cycle()

        self.assertEqual(self.handler.reached, ["odd", "after"])
        self.assertTrue(result["success"])
        self.assertFalse(result.get("errors"))
        # The row is handled like any other; the odd value itself is left as stored.
        self.assertIn('"rateLimitedUntil":"inf"', self.stored("odd"))

    def test_a_handler_that_fails_while_choosing_is_an_error_of_that_row_only(self):
        class Choosy(Handler):
            def can_handle(self, conn):
                if conn.id == "odd":
                    raise RuntimeError("cannot tell whose row this is")
                return True

        self.insert("odd", GOOD)
        self.insert("after", GOOD)

        result = self.run_cycle(Choosy())

        self.assertEqual(self.handler.reached, ["after"])
        self.assertEqual(len(result["errors"]), 1)
        self.assertIn("cannot tell whose row this is", result["errors"][0])
        odd = next(detail for detail in result["details"] if detail["id"] == "odd")
        self.assertEqual(odd["actions"], ["Provider error: cannot tell whose row this is"])

    def test_a_handler_that_fails_while_working_is_reported_as_before(self):
        class Failing(Handler):
            def check_and_refresh(self, conn, margin_seconds=0):
                self.reached.append(conn.id)
                if conn.id == "odd":
                    raise RuntimeError("upstream said no")
                return False, None, ["checked"]

        self.insert("odd", GOOD)
        self.insert("after", GOOD)

        result = self.run_cycle(Failing())

        self.assertEqual(self.handler.reached, ["odd", "after"])
        self.assertEqual(result["errors"], ["[claude · Fake] upstream said no"])
        odd = next(detail for detail in result["details"] if detail["id"] == "odd")
        self.assertEqual(odd["actions"], ["Provider error: upstream said no"])
        self.assertTrue(any("Provider error: upstream said no" in line for line in self.log))

    def test_every_row_is_in_the_details_exactly_once(self):
        self.insert("a-odd", "[]")
        self.insert("b-inf", '{"rateLimitedUntil":"inf"}')
        self.insert("c-good", GOOD)

        result = self.run_cycle()

        self.assertEqual([detail["id"] for detail in result["details"]], ["a-odd", "b-inf", "c-good"])


class TestStatusWithWhatTheSchemaAllows(RowsCase):
    def status(self):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        # What earlier tests left open is collected now, so its ResourceWarning
        # does not land in the stderr captured here.
        gc.collect()
        with patch("sys.stdout", out), patch("sys.stderr", err):
            try:
                print_status_table(Settings(db_path=self.db_path))
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def test_a_connection_without_a_name_is_listed(self):
        self.insert("nameless", GOOD, name=None)
        self.insert("named", GOOD, name="Fake named")

        code, out, err = self.status()

        self.assertEqual((code, err), (0, ""))
        self.assertIn("Registered Connections (2)", out)
        self.assertIn("Fake named", out)

    def test_a_payload_that_is_not_an_object_is_listed(self):
        for payload in NOT_AN_OBJECT:
            with self.subTest(payload=payload):
                self.setUp()
                self.insert("odd", payload, name="Fake odd")

                code, out, err = self.status()

                self.assertEqual((code, err), (0, ""))
                self.assertIn("Fake odd", out)


if __name__ == "__main__":
    unittest.main()
