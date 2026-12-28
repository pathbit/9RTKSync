"""A login found on the host belongs to one account and is applied to that one only."""

import base64
import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
import unittest.mock

from nine_rtksync.config import Settings
from nine_rtksync.daemon import SyncEngine
from nine_rtksync.discovery import HostDiscoveryEngine
from nine_rtksync.models import ConnectionRecord
from nine_rtksync.providers.api_keys import ApiKeyProvider
from nine_rtksync.providers.google import GoogleProvider
from nine_rtksync.providers.oauth import GenericOAuthProvider

HOST_EMAIL = "owner@example.invalid"


def id_token(email):
    claims = base64.urlsafe_b64encode(json.dumps({"email": email}).encode()).decode().rstrip("=")
    return f"header.{claims}.signature"


class HostHome(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.home, ".gemini"))
        self.write(".gemini/oauth_creds.json", access_token="ya29.host", refresh_token="1//host",
                   id_token=id_token(HOST_EMAIL), client_id="host-id", client_secret="host-secret")
        self.engine = HostDiscoveryEngine(host_home=self.home)

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def write(self, relative, **fields):
        path = os.path.join(self.home, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(fields, handle)

    @staticmethod
    def account(provider, email=None, **data):
        if email:
            data["email"] = email
        return ConnectionRecord(id="c", provider=provider, name="fake", data=data)


class GoogleAccounts(HostHome):
    def cycle(self, conn):
        provider = GoogleProvider(discovery=self.engine)
        with unittest.mock.patch.object(GoogleProvider, "refresh_oauth_token",
                                        return_value=(False, None, "no network in this test")):
            return provider.check_and_refresh(conn)

    def test_another_account_keeps_its_tokens(self):
        conn = self.account("gemini-cli", "someone.else@example.invalid",
                            accessToken="ya29.theirs", refreshToken="1//theirs",
                            expiresAt="2030-01-01T00:00:00.000Z")
        renewed, data, notes = self.cycle(conn)
        self.assertFalse(renewed)
        self.assertIsNone(data)
        self.assertTrue([n for n in notes if "not this account" in n], notes)

    def test_the_account_of_the_login_is_updated_after_a_new_sign_in(self):
        conn = self.account("gemini-cli", HOST_EMAIL.upper(), accessToken="ya29.old",
                            refreshToken="1//old", expiresAt="2030-01-01T00:00:00.000Z")
        renewed, data, _ = self.cycle(conn)
        self.assertTrue(renewed)
        self.assertEqual(data["refreshToken"], "1//host")
        self.assertEqual(data["accessToken"], "ya29.host")

    def test_an_antigravity_account_does_not_take_the_gemini_cli_login(self):
        conn = self.account("antigravity", HOST_EMAIL, accessToken="ya29.ag",
                            refreshToken="1//ag", expiresAt="2030-01-01T00:00:00.000Z")
        renewed, data, _ = self.cycle(conn)
        self.assertFalse(renewed)
        self.assertIsNone(data)

    def test_a_row_without_a_refresh_token_of_another_account_borrows_nothing(self):
        conn = self.account("gemini-cli", "someone.else@example.invalid", accessToken="ya29.theirs",
                            expiresAt="2020-01-01T00:00:00.000Z")
        provider = GoogleProvider(discovery=self.engine)
        with unittest.mock.patch.object(GoogleProvider, "refresh_oauth_token") as sent:
            _, data, _ = provider.check_and_refresh(conn)
        sent.assert_not_called()
        self.assertIsNone(data)

    def test_another_account_renews_with_its_own_refresh_token_and_the_same_app(self):
        conn = self.account("gemini-cli", "someone.else@example.invalid",
                            accessToken="ya29.theirs", refreshToken="1//theirs",
                            expiresAt="2020-01-01T00:00:00.000Z")
        provider = GoogleProvider(discovery=self.engine)
        with unittest.mock.patch.dict(os.environ, {}, clear=True), \
                unittest.mock.patch.object(provider, "refresh_oauth_token",
                                           return_value=(True, {"access_token": "renewed"}, "OK")) as sent:
            renewed, data, _ = provider.check_and_refresh(conn)
        sent.assert_called_once_with("1//theirs", "host-id", "host-secret")
        self.assertTrue(renewed)
        self.assertEqual(data["refreshToken"], "1//theirs")
        self.assertEqual(data["accessToken"], "renewed")

    def test_a_different_client_id_never_inherits_the_host_secret(self):
        conn = self.account("gemini-cli", clientId="other-client")
        provider = GoogleProvider(discovery=self.engine)
        host = provider.read_local_credential(conn.provider)
        with unittest.mock.patch.dict(os.environ, {}, clear=True), \
                unittest.mock.patch("os.path.exists", return_value=False):
            self.assertEqual(provider.discover_client_secrets(conn, host), ("other-client", ""))

    def test_each_gateway_client_has_its_own_variables(self):
        conn = self.account("antigravity", accessToken="a", refreshToken="r")
        env = {"ANTIGRAVITY_CLIENT_ID": "ag-id", "ANTIGRAVITY_CLIENT_SECRET": "ag-secret",
               "GOOGLE_CLIENT_ID": "g-id", "GOOGLE_CLIENT_SECRET": "g-secret"}
        with unittest.mock.patch.dict(os.environ, env):
            self.assertEqual(GoogleProvider().discover_client_secrets(conn), ("ag-id", "ag-secret"))
            gemini = self.account("gemini-cli", accessToken="a", refreshToken="r")
            self.assertEqual(GoogleProvider().discover_client_secrets(gemini), ("g-id", "g-secret"))

    def test_each_gateway_client_is_read_from_its_own_registry_file(self):
        registry = "/app/open-sse/providers/registry/"
        files = {registry + "antigravity.js": 'clientId: "ag-file", clientSecret: "ag-file-secret"',
                 registry + "gemini-cli.js": 'clientId: "gc-file", clientSecret: "gc-file-secret"'}
        with unittest.mock.patch.dict(os.environ, {}, clear=True), \
                unittest.mock.patch("os.path.exists", side_effect=files.__contains__), \
                unittest.mock.patch("builtins.open",
                                    side_effect=lambda path, *a, **k: io.StringIO(files[path])):
            for provider, expected in (("antigravity", ("ag-file", "ag-file-secret")),
                                       ("gemini-cli", ("gc-file", "gc-file-secret"))):
                conn = ConnectionRecord.from_row({"provider": provider, "data": "{}"})
                self.assertEqual(GoogleProvider().discover_client_secrets(conn), expected)


class OtherOAuthAccounts(HostHome):
    def test_a_github_account_takes_only_its_own_token(self):
        self.write(".config/github-copilot/hosts.json",
                   **{"github.com": {"oauth_token": "gho_host", "user": "octo-owner"}})
        provider = GenericOAuthProvider(discovery=self.engine)

        other = self.account("github", accessToken="gho_theirs",
                             providerSpecificData={"githubLogin": "somebody"})
        self.assertIsNone(provider.check_and_refresh(other)[1])

        own = self.account("github", accessToken="gho_old",
                           providerSpecificData={"githubLogin": "Octo-Owner"})
        self.assertEqual(provider.check_and_refresh(own)[1]["accessToken"], "gho_host")

    def test_an_api_key_found_on_the_host_is_never_written(self):
        self.write(".claude/settings.json", env={"ANTHROPIC_API_KEY": "sk-ant-host"})
        conn = self.account("anthropic", apiKey="sk-ant-theirs")
        renewed, data, _ = ApiKeyProvider(discovery=self.engine).check_and_refresh(conn)
        self.assertFalse(renewed)
        self.assertIsNone(data)


class AWholeCycle(HostHome):
    def test_two_accounts_and_one_login(self):
        db_path = os.path.join(self.home, "data.sqlite")
        con = sqlite3.connect(db_path)
        con.executescript(
            "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT, "
            "email TEXT, isActive INTEGER, data TEXT, createdAt TEXT, updatedAt TEXT);"
            "CREATE TABLE providerNodes (id TEXT PRIMARY KEY, name TEXT);"
            "CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT UNIQUE, kind TEXT, models TEXT, "
            "createdAt TEXT, updatedAt TEXT);"
        )
        rows = (("mine", HOST_EMAIL, 1), ("theirs", "b@example.invalid", 1), ("off", HOST_EMAIL, 0))
        for row_id, email, active in rows:
            data = {"accessToken": f"ya29.{row_id}", "refreshToken": f"1//{row_id}",
                    "expiresAt": "2030-01-01T00:00:00.000Z"}
            con.execute("INSERT INTO providerConnections VALUES (?,?,?,?,?,?,?,?)",
                        (row_id, "gemini-cli", row_id, email, active, json.dumps(data),
                         "2026-01-01T00:00:00.000Z", "2026-01-01T00:00:00.000Z"))
        con.commit()

        engine = SyncEngine(Settings(db_path=db_path, host_home=self.home, enable_web=False,
                                     validate_credentials=False, combos_sync_enabled=False))
        summary = engine.sync_all()

        stored = dict(con.execute("SELECT id, data FROM providerConnections"))
        con.close()
        refresh_tokens = {row_id: json.loads(data)["refreshToken"] for row_id, data in stored.items()}
        self.assertEqual(refresh_tokens, {"mine": "1//host", "theirs": "1//theirs", "off": "1//off"})
        self.assertEqual(summary["refreshed"], 1)


if __name__ == "__main__":
    unittest.main()
