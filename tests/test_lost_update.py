"""The synchronizer never writes over what the gateway wrote in the meantime.

Measured on the gateway: the whole ``data`` payload of a connection was rewritten
from the snapshot taken at the start of the cycle, with ``WHERE id = ?`` only.
Anything the gateway persisted in between -- a token it had just refreshed
included -- was replaced by the old snapshot.

A whole payload can only replace the version that was read. After a concurrent
change, a rotating OAuth renewal can still save its tokens for the same account.
"""

import json
import os
import sqlite3
import tempfile
import threading
import unittest
import unittest.mock
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from nine_rtksync.config import Settings
from nine_rtksync.daemon import ROW_LEFT_FOR_NEXT_CYCLE, SyncEngine
from nine_rtksync.gateway import get_all_connections, update_connection_data
from nine_rtksync.logs import get_logger
from nine_rtksync.providers import GenericOAuthProvider

# What the gateway stores: compact JSON, non-ASCII characters as they are.
STORED = '{"accessToken":"access_fake_old","refreshToken":"refresh_fake","label":"São Paulo","expiresAt":"2030-01-01T00:00:00.000Z"}'
WRITTEN_BY_GATEWAY = '{"accessToken":"access_fake_refreshed_by_gateway","refreshToken":"refresh_fake_rotated","label":"São Paulo","expiresAt":"2030-06-01T00:00:00.000Z"}'


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.db_path = os.path.join(tempfile.mkdtemp(), "data.sqlite")
        con = sqlite3.connect(self.db_path)
        con.execute(
            "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT,"
            " data TEXT, createdAt TEXT, updatedAt TEXT)"
        )
        con.commit()
        con.close()

    def seed(self, data_text=STORED, row_id="c1", provider="claude"):
        con = sqlite3.connect(self.db_path)
        con.execute(
            "INSERT INTO providerConnections VALUES (?,?,?,?,?,?)",
            (row_id, provider, "Fake", data_text, "2026-01-01T00:00:00.000Z", "2026-01-01T00:00:00.000Z"),
        )
        con.commit()
        con.close()

    def gateway_writes(self, data_text=WRITTEN_BY_GATEWAY, row_id="c1"):
        """Stands in for anything the gateway persists while the cycle is running."""
        con = sqlite3.connect(self.db_path)
        con.execute(
            "UPDATE providerConnections SET data = ?, updatedAt = ? WHERE id = ?",
            (data_text, "2026-06-01T00:00:00.000Z", row_id),
        )
        con.commit()
        con.close()

    def stored(self, row_id="c1"):
        con = sqlite3.connect(self.db_path)
        row = con.execute("SELECT data, updatedAt FROM providerConnections WHERE id = ?", (row_id,)).fetchone()
        con.close()
        return row


class TestTheRowIsWrittenOnlyWhileItIsTheOneThatWasRead(StoreCase):
    def test_a_row_the_gateway_changed_meanwhile_is_not_written(self):
        self.seed()
        snapshot = get_all_connections(self.db_path)[0]
        self.gateway_writes()

        written = update_connection_data(self.db_path, "c1", dict(snapshot.data, testStatus="active"))

        self.assertFalse(written)
        self.assertEqual(self.stored(), (WRITTEN_BY_GATEWAY, "2026-06-01T00:00:00.000Z"))

    def test_an_untouched_row_is_written(self):
        self.seed()
        snapshot = get_all_connections(self.db_path)[0]

        written = update_connection_data(self.db_path, "c1", dict(snapshot.data, testStatus="active"))

        self.assertTrue(written)
        self.assertEqual(json.loads(self.stored()[0])["testStatus"], "active")

    def test_the_second_write_of_the_same_cycle_still_works(self):
        self.seed()
        snapshot = get_all_connections(self.db_path)[0]

        first = dict(snapshot.data, testStatus="active")
        self.assertTrue(update_connection_data(self.db_path, "c1", first))
        second = dict(first, accessToken="access_fake_renewed")
        self.assertTrue(update_connection_data(self.db_path, "c1", second))

        self.assertEqual(json.loads(self.stored()[0]), second)

    def test_a_gateway_write_between_two_writes_of_the_cycle_is_respected(self):
        self.seed()
        snapshot = get_all_connections(self.db_path)[0]
        self.assertTrue(update_connection_data(self.db_path, "c1", dict(snapshot.data, testStatus="active")))
        self.gateway_writes()

        written = update_connection_data(self.db_path, "c1", dict(snapshot.data, accessToken="access_fake_renewed"))

        self.assertFalse(written)
        self.assertEqual(self.stored()[0], WRITTEN_BY_GATEWAY)

    def test_the_next_read_takes_the_new_text_as_the_snapshot(self):
        self.seed()
        stale = get_all_connections(self.db_path)[0]
        self.gateway_writes()
        self.assertFalse(update_connection_data(self.db_path, "c1", dict(stale.data, testStatus="active")))

        fresh = get_all_connections(self.db_path)[0]
        written = update_connection_data(self.db_path, "c1", dict(fresh.data, testStatus="active"))

        self.assertTrue(written)
        saved = json.loads(self.stored()[0])
        self.assertEqual(saved["accessToken"], "access_fake_refreshed_by_gateway")
        self.assertEqual(saved["testStatus"], "active")

    def test_a_row_the_gateway_removed_meanwhile_is_not_written(self):
        self.seed()
        snapshot = get_all_connections(self.db_path)[0]
        con = sqlite3.connect(self.db_path)
        con.execute("DELETE FROM providerConnections WHERE id = 'c1'")
        con.commit()
        con.close()

        self.assertFalse(update_connection_data(self.db_path, "c1", dict(snapshot.data, testStatus="active")))
        self.assertIsNone(self.stored())

    def test_a_read_in_another_thread_does_not_replace_the_snapshot_of_this_one(self):
        # The dashboard reads the connections in its own thread while a cycle runs.
        # If that read refreshed the snapshot of the cycle, the comparison would
        # pass against the new text and the gateway's write would be lost anyway.
        self.seed()
        snapshot = get_all_connections(self.db_path)[0]
        self.gateway_writes()
        panel = threading.Thread(target=get_all_connections, args=(self.db_path,))
        panel.start()
        panel.join()

        written = update_connection_data(self.db_path, "c1", dict(snapshot.data, testStatus="active"))

        self.assertFalse(written)
        self.assertEqual(self.stored()[0], WRITTEN_BY_GATEWAY)


class TestTheTextIsSerializedLikeTheGatewayDoes(StoreCase):
    def test_compact_separators_and_non_ascii_as_it_is(self):
        self.seed()
        get_all_connections(self.db_path)

        update_connection_data(self.db_path, "c1", {"label": "naïveté", "nested": {"a": 1, "b": [1, 2]}})

        self.assertEqual(self.stored()[0], '{"label":"naïveté","nested":{"a":1,"b":[1,2]}}')

    def test_what_did_not_change_keeps_the_bytes_the_gateway_wrote(self):
        self.seed()
        snapshot = get_all_connections(self.db_path)[0]

        update_connection_data(self.db_path, "c1", dict(snapshot.data, testStatus="active"))

        self.assertEqual(self.stored()[0], STORED[:-1] + ',"testStatus":"active"}')

    def test_text_cut_in_the_middle_of_an_emoji_does_not_stop_the_write(self):
        # JavaScript cuts strings by UTF-16 unit, so an error message shortened
        # by the gateway can end in half of a surrogate pair; JSON.stringify
        # stores that half as an escape. Written back as it is, it has no UTF-8
        # form and the write raised UnicodeEncodeError in every cycle.
        cut = '{"accessToken":"access_fake_old","lastError":"quota exceeded \\ud83d","label":"São Paulo"}'
        self.seed(cut)
        snapshot = get_all_connections(self.db_path)[0]

        first = update_connection_data(self.db_path, "c1", dict(snapshot.data, testStatus="active"))
        second = update_connection_data(self.db_path, "c1", dict(snapshot.data, testStatus="invalid"))

        self.assertTrue(first)
        self.assertTrue(second, "the text just written is the snapshot of the next write")
        self.assertEqual(json.loads(self.stored()[0]), dict(json.loads(cut), testStatus="invalid"))


class FakeProvider:
    """Handles every connection; `during` runs while the handler is 'on the network'."""

    def __init__(self, answer, during=None):
        self.answer = answer
        self.during = during
        self.calls = 0

    def can_handle(self, conn):
        return True

    def check_and_refresh(self, conn, margin_seconds=0):
        self.calls += 1
        if self.during:
            self.during()
        renewed, changes, notes = self.answer
        return renewed, (dict(conn.data, **changes) if changes is not None else None), notes


class TestTheCycleCountsOnlyWhatWasWritten(StoreCase):
    def run_cycle(self, provider):
        engine = SyncEngine(Settings(db_path=self.db_path, validate_credentials=False, enable_web=False))
        engine.providers = [provider]
        with self.assertLogs(get_logger(), level="INFO") as captured:
            summary = engine.sync_all()
        return summary, [line for line in captured.output if ROW_LEFT_FOR_NEXT_CYCLE in line]

    def test_a_token_the_gateway_refreshed_during_a_renewal_survives(self):
        self.seed()
        provider = FakeProvider(
            (True, {"accessToken": "access_fake_renewed_by_sync"}, ["renewed"]),
            during=self.gateway_writes,
        )

        summary, left_lines = self.run_cycle(provider)

        self.assertEqual(self.stored(), (WRITTEN_BY_GATEWAY, "2026-06-01T00:00:00.000Z"))
        self.assertEqual(summary["refreshed"], 0, "a renewal that was not written is not a renewal")
        self.assertTrue(summary["success"], "leaving the row for the next cycle is not a failure")
        self.assertEqual(len(left_lines), 1)
        self.assertTrue(left_lines[0].startswith("INFO:"), left_lines[0])
        self.assertIn(ROW_LEFT_FOR_NEXT_CYCLE, summary["details"][0]["actions"])

    def test_a_row_changed_before_its_normalization_is_left_alone(self):
        # A number is what the normalizer rewrites; the gateway replaces the row
        # between the read of the cycle and that write.
        self.seed('{"accessToken":"access_fake_old","refreshToken":"refresh_fake","expiresAt":1893456000000}')
        provider = FakeProvider((True, {"accessToken": "access_fake_renewed_by_sync"}, ["renewed"]))
        from nine_rtksync import daemon

        def normalize_while_the_gateway_writes(data):
            self.gateway_writes()
            return daemon_normalize(data)

        daemon_normalize = daemon.normalize_connection_data
        with unittest.mock.patch.object(daemon, "normalize_connection_data", normalize_while_the_gateway_writes):
            summary, left_lines = self.run_cycle(provider)

        self.assertEqual(self.stored()[0], WRITTEN_BY_GATEWAY)
        self.assertEqual(summary["normalized"], 0)
        self.assertEqual(summary["refreshed"], 0)
        self.assertEqual(provider.calls, 0, "the handler must not act on a snapshot that is no longer the row")
        self.assertTrue(summary["success"])
        self.assertEqual(len(left_lines), 1, "one line per row, not one per attempted write")

    def test_normalization_and_renewal_of_the_same_cycle_are_both_written(self):
        self.seed('{"accessToken":"access_fake_old","refreshToken":"refresh_fake","expiresAt":1893456000000}')
        provider = FakeProvider((True, {"accessToken": "access_fake_renewed_by_sync"}, ["renewed"]))

        summary, left_lines = self.run_cycle(provider)

        saved = json.loads(self.stored()[0])
        self.assertEqual(summary["normalized"], 1)
        self.assertEqual(summary["refreshed"], 1)
        self.assertEqual(left_lines, [])
        self.assertEqual(saved["expiresAt"], "2030-01-01T00:00:00.000Z")
        self.assertEqual(saved["accessToken"], "access_fake_renewed_by_sync")
        self.assertIn("lastRefreshAt", saved)

    def test_a_write_that_fails_goes_into_the_errors_of_the_cycle(self):
        self.seed('{"accessToken":"access_fake_old","refreshToken":"refresh_fake","expiresAt":1893456000000}')
        provider = FakeProvider((True, {"accessToken": "access_fake_renewed_by_sync"}, ["renewed"]))

        with unittest.mock.patch(
            "nine_rtksync.daemon.update_connection_data",
            side_effect=sqlite3.OperationalError("database is locked"),
        ):
            summary, _ = self.run_cycle(provider)

        self.assertFalse(summary["success"])
        self.assertEqual(len(summary["errors"]), 1)
        self.assertIn("database is locked", summary["errors"][0])
        self.assertEqual(summary["normalized"], 0, "what did not reach the database was not normalized")
        self.assertEqual(provider.calls, 0)


class TestOAuthRotation(StoreCase):
    def cycle(self, provider):
        settings = Settings(db_path=self.db_path, host_home=os.path.dirname(self.db_path),
                            validate_credentials=False, enable_web=False, combos_sync_enabled=False)
        engine = SyncEngine(settings)
        engine.providers = [provider]
        with unittest.mock.patch("nine_rtksync.daemon.log_msg"):
            return engine.sync_all()

    def test_a_cooldown_written_during_the_token_request_survives_the_rotation(self):
        requests = []
        changes = {
            "rateLimitedUntil": "2099-01-01T00:00:00Z", "backoffLevel": 4,
            "testStatus": "error", "lastError": "gateway cooldown", "metadata": {"kept": True},
        }
        store = self

        class Endpoint(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                requests.append(parse_qs(body)["refresh_token"])
                # An independent SQLite writer commits before the issuer rotates the token.
                current = json.loads(store.stored()[0])
                current.pop("label")
                store.gateway_writes(json.dumps({**current, **changes}))
                answer = json.dumps({"access_token": "access-new", "refresh_token": "refresh-new",
                                     "expires_in": 3600}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
            thread.start()
            try:
                self.seed(json.dumps({**json.loads(STORED), "expiresAt": "2020-01-01T00:00:00Z",
                                      "clientId": "fixture", "tokenUrl": f"http://127.0.0.1:{server.server_port}/token"}),
                          provider="fixture")
                summary = self.cycle(GenericOAuthProvider())
            finally:
                server.shutdown()
                thread.join()

        self.assertEqual(requests, [["refresh_fake"]])
        self.assertTrue(summary["success"])
        self.assertEqual(summary["refreshed"], 1)
        saved = json.loads(self.stored()[0])
        self.assertEqual(saved["accessToken"], "access-new")
        self.assertEqual(saved["refreshToken"], "refresh-new")
        self.assertGreater(saved["expiresAt"], saved["lastRefreshAt"])
        self.assertNotIn("label", saved)
        self.assertEqual({key: saved[key] for key in changes}, changes)

    def test_a_new_credential_or_a_different_account_blocks_the_merge(self):
        self.seed()
        for change in ({"refreshToken": "other"}, {"accessToken": "other"}, {"clientSecret": "other"},
                       {"clientId": "different"}, {"email": "other@example.invalid"}, {"isActive": False},
                       {"providerSpecificData": {"githubLogin": "other"}}):
            with self.subTest(change=change):
                self.gateway_writes(STORED)
                changed = json.dumps({**json.loads(STORED), **change})
                provider = FakeProvider((True, {"accessToken": "access-new", "refreshToken": "refresh-new"}, []),
                                        during=lambda: self.gateway_writes(changed))
                self.assertEqual(self.cycle(provider)["refreshed"], 0)
                self.assertEqual(self.stored()[0], changed)

    def test_columns_alone_can_disable_replace_or_move_an_account_to_the_vault(self):
        self.seed()
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("ALTER TABLE providerConnections ADD COLUMN isActive INTEGER DEFAULT 1")
            db.execute("ALTER TABLE providerConnections ADD COLUMN email TEXT")
            db.execute("ALTER TABLE providerConnections ADD COLUMN refreshCiphertext TEXT")

        def change_column():
            with closing(sqlite3.connect(self.db_path)) as db, db:
                db.execute(f"UPDATE providerConnections SET {column} = ?", (value,))

        for column, value in (("isActive", 0), ("email", "other@example.invalid"),
                              ("provider", "other"), ("refreshCiphertext", "sealed")):
            with self.subTest(column=column):
                with closing(sqlite3.connect(self.db_path)) as db, db:
                    db.execute("UPDATE providerConnections SET isActive=1, email=NULL, provider='claude', "
                               "refreshCiphertext=NULL, data=?", (STORED,))
                provider = FakeProvider((True, {"accessToken": "access-new", "refreshToken": "refresh-new"}, []),
                                        during=change_column)
                self.assertEqual(self.cycle(provider)["refreshed"], 0)
                self.assertEqual(self.stored()[0], STORED)


if __name__ == "__main__":
    unittest.main()
