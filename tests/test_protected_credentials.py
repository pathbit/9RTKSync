"""A credential the gateway encrypted at rest is monitored, never used.

Some gateway variants do not keep the credential in clear in the store: one
writes an AES-GCM envelope (``v``, ``iv``, ``tag``, ``data``) as JSON text
inside the field, another writes text that starts with ``enc:``. What is stored
is not the credential. Sending it to a provider is sending something that
cannot authenticate to a third party, and copying a host credential over it
breaks what the gateway expects to find there.

Every secret in this file is fake.
"""

import json
import os
import sqlite3
import tempfile
import unittest
import unittest.mock

from nine_rtksync.config import Settings
from nine_rtksync.daemon import ENCRYPTED_BY_GATEWAY, SyncEngine
from nine_rtksync.gateway import (
    credential_is_protected,
    empty_envelope,
    get_active_api_key,
    get_all_connections,
)
from nine_rtksync.logs import get_logger
from nine_rtksync.providers import ApiKeyProvider, GenericOAuthProvider, GoogleProvider, LocalProvider
from nine_rtksync.render import render_refresh_reason

ENVELOPE = {"v": 1, "iv": "ZmFrZS1pdi0wMDAw", "tag": "ZmFrZS10YWctMDAwMA==", "data": "ZmFrZS1jaXBoZXJ0ZXh0"}
# The variant that uses the envelope stores it as JSON text inside the field.
ENVELOPE_TEXT = json.dumps(ENVELOPE, separators=(",", ":"))
ENC_TEXT = "enc:v1:00112233445566778899aabbccddeeff:00:00112233445566778899aabbccddeeff"
# What that variant stores for a connection with no key: an envelope that encrypts nothing.
EMPTY_ENVELOPE_TEXT = json.dumps({**ENVELOPE, "data": ""}, separators=(",", ":"))


class TestThePredicate(unittest.TestCase):
    def test_the_two_known_forms_are_protected(self):
        for value in (ENVELOPE, ENVELOPE_TEXT, "  " + ENVELOPE_TEXT, json.dumps(ENVELOPE), ENC_TEXT, "enc:v2:anything"):
            with self.subTest(value=value):
                self.assertTrue(credential_is_protected(value))

    def test_a_credential_in_clear_is_not(self):
        for value in (
            "gsk_FAKE_0000000000000000",
            "ya29.FAKE-access-token",
            "eyJhbGciOiJub25lIn0.eyJzdWIiOiJmYWtlIn0.",
            "",
            None,
            0,
            1798222088190,
            True,
            [],
            {},
            {"v": 1, "iv": "x", "data": "y"},          # no tag: not the envelope
            '{"access_token":"fake"}',                 # JSON text, but not the envelope
            "{not json at all",
        ):
            with self.subTest(value=value):
                self.assertFalse(credential_is_protected(value))


class FakeDiscovery:
    """A host that HAS credentials for every provider: the temptation to promote them."""

    host_home = "/fake/host/home"

    def discover_google(self, provider=""):
        return {
            "source_path": "/fake/host/home/.gemini/oauth_creds.json",
            "accessToken": "host_access_fake",
            "refreshToken": "host_refresh_fake",
            "clientId": "host_client_id_fake",
            "clientSecret": "host_client_secret_fake",
            "email": "fake@example.invalid",
            "expiry": None,
        }

    def get_credential_for_provider(self, provider):
        return {
            "source_path": "/fake/host/home/credentials.json",
            "accessToken": "host_access_fake",
            "refreshToken": "host_refresh_fake",
            "apiKey": "host_api_key_fake",
        }


class CycleCase(unittest.TestCase):
    def setUp(self):
        self.db_path = os.path.join(tempfile.mkdtemp(), "data.sqlite")
        con = sqlite3.connect(self.db_path)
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

    def seed(self, row_id, provider, **data):
        con = sqlite3.connect(self.db_path)
        con.execute(
            "INSERT INTO providerConnections VALUES (?,?,?,?,?,?)",
            (row_id, provider, f"Fake {row_id}", json.dumps(data, separators=(",", ":")),
             "2026-01-01T00:00:00.000Z", "2026-01-01T00:00:00.000Z"),
        )
        con.commit()
        con.close()

    def stored(self, row_id):
        con = sqlite3.connect(self.db_path)
        row = con.execute("SELECT data FROM providerConnections WHERE id = ?", (row_id,)).fetchone()
        con.close()
        return json.loads(row[0])

    def run_cycle(self, providers=None):
        """One cycle with the real handlers and the network replaced by a recorder."""
        engine = SyncEngine(Settings(db_path=self.db_path, validate_credentials=True, enable_web=False))
        discovery = FakeDiscovery()
        engine.providers = providers if providers is not None else [
            GoogleProvider(credential_paths=[], discovery=discovery),
            GenericOAuthProvider(discovery=discovery),
            ApiKeyProvider(discovery=discovery, validate_credentials=True),
            LocalProvider(),
        ]
        requests = []

        def record(request, *args, **kwargs):
            requests.append(request)
            raise OSError("no network in this test")

        # OpenerDirector.open: urlopen and the renewal both go through it.
        with unittest.mock.patch("urllib.request.OpenerDirector.open", side_effect=record), \
                self.assertLogs(get_logger(), level="INFO") as captured:
            summary = engine.sync_all()
        warnings = [line for line in captured.output if line.startswith("WARNING:") and "encrypted at rest" in line]
        return summary, requests, warnings


class TestAProtectedConnectionIsNotHandedToAnyHandler(CycleCase):
    def seed_protected_rows(self):
        # OAuth account of the envelope variant: token fields are JSON text.
        self.seed("p-claude", "claude", accessToken=ENVELOPE_TEXT, refreshToken=ENVELOPE_TEXT,
                  clientId="client_id_fake", expiresAt="2020-01-01T00:00:00.000Z")
        # Google account whose renewal would otherwise be attempted (expired).
        self.seed("p-ag", "antigravity", accessToken=ENVELOPE_TEXT, refreshToken=ENVELOPE_TEXT,
                  clientId="client_id_fake", clientSecret=ENVELOPE_TEXT, expiresAt="2020-01-01T00:00:00.000Z")
        # API key of the variant that writes enc: text.
        self.seed("p-groq", "groq", apiKey=ENC_TEXT)
        # Local instance with a protected key.
        self.seed("p-local", "openai-compatible-chat-ollama-local", apiKey=ENVELOPE_TEXT,
                  providerSpecificData={"baseUrl": "http://127.0.0.1:11434/v1"})

    def test_nothing_is_sent_and_nothing_is_written(self):
        self.seed_protected_rows()
        before = {row: self.stored(row) for row in ("p-claude", "p-ag", "p-groq", "p-local")}

        summary, requests, _ = self.run_cycle()

        self.assertEqual(requests, [], "a protected value must never leave in an HTTP request")
        for row, data in before.items():
            self.assertEqual(self.stored(row), data, f"{row} was written")
        self.assertEqual(summary["refreshed"], 0)
        self.assertTrue(summary["success"])

    def test_no_host_credential_is_copied_over_it(self):
        self.seed_protected_rows()

        self.run_cycle()

        self.assertEqual(self.stored("p-claude")["accessToken"], ENVELOPE_TEXT)
        self.assertEqual(self.stored("p-ag")["accessToken"], ENVELOPE_TEXT)
        self.assertEqual(self.stored("p-ag")["refreshToken"], ENVELOPE_TEXT)
        self.assertEqual(self.stored("p-groq")["apiKey"], ENC_TEXT)

    def test_no_status_is_written(self):
        self.seed_protected_rows()

        self.run_cycle()

        for row in ("p-claude", "p-ag", "p-groq", "p-local"):
            data = self.stored(row)
            for field in ("testStatus", "lastTested", "lastRefreshAt", "lastError", "credentialState"):
                self.assertNotIn(field, data, f"{row} got {field}")

    def test_the_handlers_are_not_even_asked(self):
        self.seed_protected_rows()

        class Spy:
            asked = []

            def can_handle(self, conn):
                self.asked.append(conn.id)
                return True

            def check_and_refresh(self, conn, margin_seconds=0):
                raise AssertionError("a protected connection reached a handler")

        self.run_cycle(providers=[Spy()])

        self.assertEqual(Spy.asked, [])

    def test_one_warning_per_cycle_says_how_many(self):
        self.seed_protected_rows()

        summary, _, warnings = self.run_cycle()

        self.assertEqual(len(warnings), 1)
        self.assertIn("4 connection(s)", warnings[0])
        for detail in summary["details"]:
            self.assertEqual(detail["actions"], [ENCRYPTED_BY_GATEWAY])

    def test_no_warning_when_nothing_is_protected(self):
        self.seed("plain-claude", "claude", accessToken="access_fake", expiresAt="2099-01-01T00:00:00.000Z")

        _, _, warnings = self.run_cycle(providers=[])

        self.assertEqual(warnings, [])

    def test_the_envelope_as_an_object_is_protected_too(self):
        self.seed("p-object", "groq", apiKey=ENVELOPE)

        _, requests, warnings = self.run_cycle()

        self.assertEqual(requests, [])
        self.assertEqual(self.stored("p-object")["apiKey"], ENVELOPE)
        self.assertEqual(len(warnings), 1)

    def test_a_protected_client_secret_alone_keeps_the_account_away_from_the_handlers(self):
        # The Google handler sends clientSecret to the token endpoint.
        self.seed("p-secret", "antigravity", accessToken="access_fake", refreshToken="refresh_fake",
                  clientId="client_id_fake", clientSecret=ENC_TEXT, expiresAt="2020-01-01T00:00:00.000Z")

        _, requests, warnings = self.run_cycle()

        self.assertEqual(requests, [])
        self.assertEqual(len(warnings), 1)


class TestItsPlainFieldsAreStillNormalized(CycleCase):
    def test_expiry_and_expired_locks_are_normalized(self):
        self.seed(
            "p-claude", "claude", accessToken=ENVELOPE_TEXT, refreshToken=ENVELOPE_TEXT,
            expiresAt=1893456000000, rateLimitedUntil="2020-01-01T00:00:00.000Z", backoffLevel=2,
            **{"modelLock_fake-model": "2020-01-01T00:00:00.000Z"},
        )

        summary, requests, warnings = self.run_cycle()

        data = self.stored("p-claude")
        self.assertEqual(summary["normalized"], 1)
        self.assertEqual(data["expiresAt"], "2030-01-01T00:00:00.000Z")
        self.assertNotIn("rateLimitedUntil", data)
        self.assertNotIn("modelLock_fake-model", data)
        # The protected values come back exactly as the gateway wrote them.
        self.assertEqual(data["accessToken"], ENVELOPE_TEXT)
        self.assertEqual(data["refreshToken"], ENVELOPE_TEXT)
        self.assertEqual(requests, [])
        self.assertEqual(len(warnings), 1)


class TestAConnectionInClearIsHandledAsBefore(CycleCase):
    def test_it_reaches_its_handler(self):
        self.seed("p-groq", "groq", apiKey=ENC_TEXT)
        self.seed("plain-groq", "groq", apiKey="gsk_FAKE_0000000000000000")

        class Spy:
            handled = []

            def can_handle(self, conn):
                return True

            def check_and_refresh(self, conn, margin_seconds=0):
                self.handled.append(conn.id)
                return False, None, ["seen"]

        summary, _, warnings = self.run_cycle(providers=[Spy()])

        self.assertEqual(Spy.handled, ["plain-groq"])
        self.assertIn("1 connection(s)", warnings[0])
        self.assertEqual(summary["total_connections"], 2)


class TestARowWhoseSecretsAreInTheGatewayVault(CycleCase):
    """The Go rewrites, with their vault on, move the secrets out of ``data``.

    They go, encrypted, into the columns ``secretCiphertext``, ``tokenCiphertext``
    and ``refreshCiphertext``, and the gateway ignores what is put in ``data``.
    The Google handler acts by provider name: with a credential on the host it
    wrote the host's access and refresh tokens, in clear, into such a row.
    """

    def move_to_vault(self, *row_ids):
        con = sqlite3.connect(self.db_path)
        for column in ("secretWrappedDEK", "secretCiphertext", "tokenWrappedDEK", "tokenCiphertext",
                       "refreshWrappedDEK", "refreshCiphertext"):
            con.execute(f"ALTER TABLE providerConnections ADD COLUMN {column} TEXT DEFAULT ''")
        for row_id in row_ids:
            con.execute(
                "UPDATE providerConnections SET tokenCiphertext = 'FAKE-CIPHERTEXT-TOKEN',"
                " refreshCiphertext = 'FAKE-CIPHERTEXT-REFRESH' WHERE id = ?",
                (row_id,),
            )
        con.commit()
        con.close()

    def test_no_host_credential_is_written_in_clear_beside_the_vault(self):
        self.seed("v-ag", "antigravity", email="fake@example.invalid", expiresAt="2030-01-01T00:00:00.000Z")
        self.seed("v-local", "openai-compatible-chat-ollama-local",
                  providerSpecificData={"baseUrl": "http://127.0.0.1:11434/v1"})
        self.move_to_vault("v-ag", "v-local")
        before = {row: self.stored(row) for row in ("v-ag", "v-local")}

        summary, requests, warnings = self.run_cycle()

        self.assertEqual(requests, [])
        for row, data in before.items():
            self.assertEqual(self.stored(row), data, f"{row} was written")
        self.assertEqual(summary["refreshed"], 0)
        self.assertEqual(len(warnings), 1)
        self.assertIn("2 connection(s)", warnings[0])
        for detail in summary["details"]:
            self.assertEqual(detail["actions"], [ENCRYPTED_BY_GATEWAY])

    def test_the_panel_names_the_kind_of_credential_and_says_it_is_encrypted(self):
        self.seed("v-ag", "antigravity", email="fake@example.invalid", expiresAt="2030-01-01T00:00:00.000Z")
        self.seed("v-key", "groq", testStatus="active")
        self.move_to_vault("v-ag")
        con = sqlite3.connect(self.db_path)
        con.execute("UPDATE providerConnections SET secretCiphertext = 'FAKE-CIPHERTEXT' WHERE id = 'v-key'")
        con.commit()
        con.close()

        rows = {c.id: c for c in get_all_connections(self.db_path)}

        self.assertEqual((rows["v-ag"].is_oauth, rows["v-ag"].has_api_key), (True, False))
        self.assertEqual((rows["v-key"].is_oauth, rows["v-key"].has_api_key), (False, True))
        # The expiry of the OAuth row is read; the key row keeps the gateway's own stamp.
        self.assertEqual([rows[r].health_status for r in ("v-ag", "v-key")], ["active", "active"])
        for row in rows.values():
            self.assertIn("encrypted by the gateway", render_refresh_reason(row, 900, "en"))

    def test_a_field_encrypted_in_place_is_not_announced_as_renewable(self):
        self.seed("p", "claude", accessToken=ENC_TEXT, refreshToken=ENC_TEXT,
                  expiresAt="2020-01-01T00:00:00.000Z")
        self.seed("k", "groq", apiKey="gsk_FAKE_0000000000000000")

        rows = {c.id: c for c in get_all_connections(self.db_path)}

        self.assertIn("encrypted by the gateway", render_refresh_reason(rows["p"], 900, "en"))
        self.assertNotIn("encrypted", render_refresh_reason(rows["k"], 900, "en"))

    def test_a_row_with_nothing_in_the_vault_is_handled_as_before(self):
        # Same schema, vault columns empty: the gateway runs without its vault,
        # or this account has no secret stored yet.
        self.seed("v-ag", "antigravity", email="fake@example.invalid", expiresAt="2030-01-01T00:00:00.000Z")
        self.seed("plain-ag", "antigravity", email="fake@example.invalid", expiresAt="2030-01-01T00:00:00.000Z")
        self.move_to_vault("v-ag")

        summary, _, warnings = self.run_cycle()

        self.assertNotIn("accessToken", self.stored("v-ag"))
        self.assertEqual(self.stored("plain-ag")["accessToken"], "host_access_fake")
        self.assertEqual(summary["refreshed"], 1)
        self.assertIn("1 connection(s)", warnings[0])


class TestAProtectedGatewayKeyIsNotABearer(unittest.TestCase):
    def test_the_catalogue_key_is_skipped_when_it_is_protected(self):
        db_path = os.path.join(tempfile.mkdtemp(), "data.sqlite")
        con = sqlite3.connect(db_path)
        con.execute("CREATE TABLE apiKeys (id TEXT PRIMARY KEY, key, name TEXT, machineId TEXT, isActive INTEGER, createdAt TEXT)")
        con.execute("INSERT INTO apiKeys VALUES ('k1', ?, 'fake', NULL, 1, '2020-01-01T00:00:00Z')", (ENC_TEXT,))
        con.execute("INSERT INTO apiKeys VALUES ('k2', ?, 'fake', NULL, 1, '2021-01-01T00:00:00Z')", (ENVELOPE_TEXT,))
        con.execute("INSERT INTO apiKeys VALUES ('k3', 'sk-FAKE-plain-0000000000', 'fake', NULL, 1, '2022-01-01T00:00:00Z')")
        con.commit()
        con.close()

        self.assertEqual(get_active_api_key(db_path), "sk-FAKE-plain-0000000000")


class TestAKeylessLocalInstanceIsStillProbed(CycleCase):
    def seed_local(self, row_id="p-keyless", provider="ollama-local", url="http://127.0.0.1:11434"):
        self.seed(row_id, provider, apiKey=EMPTY_ENVELOPE_TEXT,
                  providerSpecificData={"baseUrl": url})

    def test_only_an_envelope_with_no_data_is_empty(self):
        self.assertTrue(empty_envelope(EMPTY_ENVELOPE_TEXT))
        for value in (ENVELOPE, ENVELOPE_TEXT, ENC_TEXT, "", None, "sk-FAKE-plain-0000000000"):
            with self.subTest(value=value):
                self.assertFalse(empty_envelope(value))

    def test_it_is_probed_without_a_key_and_the_field_is_kept(self):
        self.seed_local()

        _, requests, warnings = self.run_cycle()

        self.assertEqual([r.get_full_url() for r in requests], ["http://127.0.0.1:11434/api/tags"])
        self.assertIsNone(requests[0].get_header("Authorization"))
        self.assertEqual(warnings, [])
        stored = self.stored("p-keyless")
        self.assertEqual(stored["apiKey"], EMPTY_ENVELOPE_TEXT)
        self.assertEqual(stored["testStatus"], "unreachable")
        [connection] = get_all_connections(self.db_path)
        self.assertEqual(connection.encrypted_credential, "")

    def test_a_hosted_account_with_an_empty_envelope_is_left_alone(self):
        self.seed("p-hosted", "groq", apiKey=EMPTY_ENVELOPE_TEXT)

        _, requests, _ = self.run_cycle()

        self.assertEqual(requests, [])
        self.assertEqual(self.stored("p-hosted"), {"apiKey": EMPTY_ENVELOPE_TEXT})


if __name__ == "__main__":
    unittest.main()
