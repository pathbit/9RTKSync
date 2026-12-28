"""The key that reads the model catalogue has to be a key that can be sent.

Measured on one of the gateway rewrites: keys created in the gateway's own dashboard
are stored only as a hash (a NUL byte followed by ``argon2id:``; another variant
stores ``sha256:...``). The synchronizer sent that text as the bearer, the
gateway answered 400 and the dashboard said the gateway had not answered.

Every secret in this file is fake.
"""

import io
import json
import os
import sqlite3
import tempfile
import unittest
import unittest.mock

from nine_rtksync.config import Settings
from nine_rtksync.gateway import load_dashboard_data, forget_catalog, get_active_api_key, read_catalog

GATEWAY = "http://gateway.invalid:20128"
HASH_ONLY = "\x00argon2id:" + "a" * 64
CATALOGUE = {"data": [{"id": "ag/fake-model", "owned_by": "ag"}]}


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class KeyStoreCase(unittest.TestCase):
    def setUp(self):
        self.db_path = os.path.join(tempfile.mkdtemp(), "data.sqlite")
        con = sqlite3.connect(self.db_path)
        con.executescript(
            """
            CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT,
                data TEXT, createdAt TEXT, updatedAt TEXT);
            CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT, kind TEXT, models TEXT,
                createdAt TEXT, updatedAt TEXT);
            CREATE TABLE apiKeys (id TEXT PRIMARY KEY, key, name TEXT, machineId TEXT,
                isActive INTEGER, createdAt TEXT);
            """
        )
        con.commit()
        con.close()
        # The catalogue is memorized per gateway address for two minutes.
        forget_catalog()
        self.addCleanup(forget_catalog)

    def issue(self, key, created_at, active=1):
        con = sqlite3.connect(self.db_path)
        con.execute(
            "INSERT INTO apiKeys VALUES (?,?,?,?,?,?)",
            (f"k-{created_at}", key, "fake", None, active, created_at),
        )
        con.commit()
        con.close()

    def read_catalogue(self, *args):
        """Reads the catalogue with the network replaced; returns the answer and the bearers sent."""
        sent = []

        def answer(request, timeout=None):
            sent.append(request.get_header("Authorization"))
            return Response(json.dumps(CATALOGUE).encode())

        with unittest.mock.patch("urllib.request.urlopen", side_effect=answer):
            result = read_catalog(GATEWAY, self.db_path, *args)
        return result, sent


class TestOnlyAKeyThatCanBeSentIsChosen(KeyStoreCase):
    def test_a_plain_key_is_returned_as_it_is(self):
        self.issue("sk-FAKE-0000000000000000", "2020-01-01T00:00:00Z")
        self.assertEqual(get_active_api_key(self.db_path), "sk-FAKE-0000000000000000")

    def test_the_oldest_key_that_can_be_sent_wins(self):
        self.issue(HASH_ONLY, "2020-01-01T00:00:00Z")
        self.issue("sk-FAKE-second-0000000000", "2021-01-01T00:00:00Z")
        self.issue("sk-FAKE-third-00000000000", "2022-01-01T00:00:00Z")
        self.assertEqual(get_active_api_key(self.db_path), "sk-FAKE-second-0000000000")

    def test_values_stored_only_as_a_hash_are_skipped(self):
        for stamp, value in enumerate((
            HASH_ONLY,
            "argon2id:" + "b" * 64,
            "sha256:sk-FAKE:1111:" + "0" * 64,
        )):
            self.issue(value, f"202{stamp}-01-01T00:00:00Z")
        self.assertEqual(get_active_api_key(self.db_path), "")

    def test_masked_values_are_skipped(self):
        for stamp, value in enumerate((
            "sk-FAKE-***1111",
            "sk-f670e...9c47",
            "sk-FAKE-\u2022\u2022\u2022\u20221111",
            "sk-FAKE\u20261111",
        )):
            self.issue(value, f"202{stamp}-01-01T00:00:00Z")
        self.assertEqual(get_active_api_key(self.db_path), "")

    def test_values_with_control_characters_are_skipped(self):
        for stamp, value in enumerate(("sk-FAKE\n0001", "sk-FAKE\t0002", "sk-FAKE\x7f0003", "\x00")):
            self.issue(value, f"202{stamp}-01-01T00:00:00Z")
        self.assertEqual(get_active_api_key(self.db_path), "")

    def test_values_that_are_not_text_are_skipped(self):
        self.issue(None, "2020-01-01T00:00:00Z")
        self.issue(b"sk-FAKE-bytes", "2021-01-01T00:00:00Z")
        self.issue("", "2022-01-01T00:00:00Z")
        self.assertEqual(get_active_api_key(self.db_path), "")

    def test_an_inactive_key_is_never_used(self):
        self.issue("sk-FAKE-inactive-00000000", "2020-01-01T00:00:00Z", active=0)
        self.issue(HASH_ONLY, "2021-01-01T00:00:00Z")
        self.assertEqual(get_active_api_key(self.db_path), "")


class TestAnExpiredKeyIsNotChosen(KeyStoreCase):
    """Measured on the gateway: an expired key stays active in the table and is refused."""

    def setUp(self):
        super().setUp()
        con = sqlite3.connect(self.db_path)
        con.execute("ALTER TABLE apiKeys ADD COLUMN expiresAt TEXT")
        con.commit()
        con.close()

    def issue_with_expiry(self, key, created_at, expires_at):
        con = sqlite3.connect(self.db_path)
        con.execute(
            "INSERT INTO apiKeys (id, key, name, machineId, isActive, createdAt, expiresAt)"
            " VALUES (?,?,?,?,?,?,?)",
            (f"k-{created_at}", key, "fake", None, 1, created_at, expires_at),
        )
        con.commit()
        con.close()

    def test_the_oldest_key_is_skipped_when_it_has_expired(self):
        self.issue_with_expiry("sk-FAKE-expired", "2020-01-01T00:00:00.000Z", "2021-01-01T00:00:00.000Z")
        self.issue_with_expiry("sk-FAKE-valid", "2022-01-01T00:00:00.000Z", None)
        self.assertEqual(get_active_api_key(self.db_path), "sk-FAKE-valid")

    def test_a_key_that_expires_in_the_future_is_used(self):
        self.issue_with_expiry("sk-FAKE-future", "2020-01-01T00:00:00.000Z", "2999-01-01T00:00:00.000Z")
        self.assertEqual(get_active_api_key(self.db_path), "sk-FAKE-future")

    def test_an_expiry_that_cannot_be_read_does_not_hide_the_key(self):
        self.issue_with_expiry("sk-FAKE-odd", "2020-01-01T00:00:00.000Z", "not a date")
        self.assertEqual(get_active_api_key(self.db_path), "sk-FAKE-odd")

    def test_only_expired_keys_is_no_key(self):
        self.issue_with_expiry("sk-FAKE-expired", "2020-01-01T00:00:00.000Z", "2021-01-01T00:00:00.000Z")
        self.assertEqual(get_active_api_key(self.db_path), "")


class TestNoKeyThatCanBeSentIsNotAGatewayThatDidNotAnswer(KeyStoreCase):
    def test_only_hashes_is_reported_as_no_key_and_nothing_is_sent(self):
        self.issue(HASH_ONLY, "2020-01-01T00:00:00Z")

        result, sent = self.read_catalogue()

        self.assertEqual(result, ("no_key", []))
        self.assertEqual(sent, [], "a hash must never leave as a bearer")

    def test_the_panel_says_no_key(self):
        self.issue(HASH_ONLY, "2020-01-01T00:00:00Z")
        with unittest.mock.patch("urllib.request.urlopen", side_effect=AssertionError("nothing to send")):
            panel = load_dashboard_data(Settings(db_path=self.db_path, router_url=GATEWAY))
        self.assertEqual(panel["model_states"]["catalog"], "no_key")

    def test_a_plain_key_in_the_database_is_still_used(self):
        self.issue(HASH_ONLY, "2020-01-01T00:00:00Z")
        self.issue("sk-FAKE-from-db-00000000", "2021-01-01T00:00:00Z")

        (state, models), sent = self.read_catalogue()

        self.assertEqual(state, "ok")
        self.assertEqual([m["id"] for m in models], ["ag/fake-model"])
        self.assertEqual(sent, ["Bearer sk-FAKE-from-db-00000000"])


class TestRouterApiKeyIsUsedInsteadOfTheDatabase(KeyStoreCase):
    def setUp(self):
        super().setUp()
        self._env = dict(os.environ)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)

    def from_env(self, value):
        os.environ.pop("ROUTER_API_KEY", None)
        if value is not None:
            os.environ["ROUTER_API_KEY"] = value
        return Settings.from_env(env_file=os.path.join(os.path.dirname(self.db_path), "no-such.env"))

    def test_it_wins_over_a_usable_key_in_the_database(self):
        self.issue("sk-FAKE-from-db-00000000", "2020-01-01T00:00:00Z")

        (state, _), sent = self.read_catalogue("sk-FAKE-from-env-0000000")

        self.assertEqual(state, "ok")
        self.assertEqual(sent, ["Bearer sk-FAKE-from-env-0000000"])

    def test_it_reads_the_catalogue_of_a_gateway_that_stores_only_hashes(self):
        self.issue(HASH_ONLY, "2020-01-01T00:00:00Z")

        (state, models), sent = self.read_catalogue("sk-FAKE-from-env-0000000")

        self.assertEqual(state, "ok")
        self.assertEqual(len(models), 1)
        self.assertEqual(sent, ["Bearer sk-FAKE-from-env-0000000"])

    def test_the_panel_hands_the_setting_to_the_catalogue_read(self):
        self.issue(HASH_ONLY, "2020-01-01T00:00:00Z")
        sent = []

        def answer(request, timeout=None):
            sent.append(request.get_header("Authorization"))
            return Response(json.dumps(CATALOGUE).encode())

        settings = Settings(db_path=self.db_path, router_url=GATEWAY, router_api_key="sk-FAKE-from-env-0000000")
        with unittest.mock.patch("urllib.request.urlopen", side_effect=answer):
            panel = load_dashboard_data(settings)

        self.assertEqual(panel["model_states"]["catalog"], "ok")
        self.assertEqual(sent, ["Bearer sk-FAKE-from-env-0000000"])

    def test_the_setting_comes_from_the_environment(self):
        self.assertEqual(self.from_env(None).router_api_key, "")
        self.assertEqual(self.from_env("").router_api_key, "")
        self.assertEqual(self.from_env("  sk-FAKE-from-env-0000000  ").router_api_key, "sk-FAKE-from-env-0000000")

    def test_the_key_stays_out_of_the_text_form_of_the_settings(self):
        settings = Settings(db_path=self.db_path, router_api_key="sk-FAKE-from-env-0000000")
        self.assertNotIn("sk-FAKE-from-env-0000000", repr(settings))


if __name__ == "__main__":
    unittest.main()
