"""A HOST_HOME that was given counts as it is: if the folder does not exist, nothing of the host is read.

Before, discovery silently fell back to `/root/host`, `/host` or the home folder
of the process: with a volume that was not mounted, or that the container user
cannot traverse, it read another folder instead of the one the operator named.
"""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from nine_rtksync.config import Settings
from nine_rtksync.daemon import SyncEngine
from nine_rtksync.discovery import HostDiscoveryEngine
from nine_rtksync.providers.google import GoogleProvider

FIXED_PATH = "/root/.gemini/jetski-standalone-oauth-token"


def write_json(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file_path:
        json.dump(content, file_path)


class MissingHostHome(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # The home folder of the process, with a credential: it is the one that cannot be read.
        self.process_home = os.path.join(self.tmp.name, "casa-do-processo")
        write_json(os.path.join(self.process_home, ".codex", "auth.json"),
                   {"tokens": {"access_token": "fake-access-da-casa"}})
        self.missing_path = os.path.join(self.tmp.name, "host-que-nao-foi-montado")
        self.db = os.path.join(self.tmp.name, "data.sqlite")
        env = patch.dict(os.environ, {"HOME": self.process_home, "HOST_HOME": self.missing_path})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("ANTIGRAVITY_TOKEN_PATH", None)

    def test_the_process_home_is_not_used_instead(self):
        for origin, engine in (("argumento", lambda: HostDiscoveryEngine(host_home=self.missing_path)),
                              ("ambiente", HostDiscoveryEngine)):
            with self.subTest(origin=origin):
                discovery = engine()
                self.assertEqual(discovery.host_home, self.missing_path)
                self.assertEqual(set(discovery.discover_all().values()), {None})

    def test_an_existing_host_home_is_read(self):
        discovery = HostDiscoveryEngine(host_home=self.process_home)
        self.assertEqual(discovery.discover_codex_openai()["accessToken"], "fake-access-da-casa")

    def test_the_fixed_container_path_is_left_out(self):
        saml_settings = Settings.from_env(env_file="")
        self.assertEqual(saml_settings.host_home, self.missing_path)
        self.assertNotIn(FIXED_PATH, saml_settings.credential_paths)

    def test_a_credential_file_named_explicitly_is_still_read(self):
        pointed_path = os.path.join(self.tmp.name, "indicado.json")
        write_json(pointed_path, {"access_token": "fake-indicado", "refresh_token": "fake-indicado-r"})
        with patch.dict(os.environ, {"ANTIGRAVITY_TOKEN_PATH": pointed_path}):
            saml_settings = Settings.from_env(env_file="")
        provider = GoogleProvider(
            credential_paths=saml_settings.credential_paths,
            discovery=HostDiscoveryEngine(host_home=saml_settings.host_home, extra_paths=saml_settings.credential_paths),
        )
        self.assertEqual(provider.read_local_credential()["access_token"], "fake-indicado")

    def test_the_engine_says_why(self):
        with patch("nine_rtksync.daemon.log_msg") as record:
            SyncEngine(Settings(db_path=self.db, host_home=self.missing_path, enable_web=False))
        warnings_seen = [c.args[1] for c in record.call_args_list if c.args[0] == "WARNING"]
        self.assertEqual(len(warnings_seen), 1, warnings_seen)
        self.assertIn(self.missing_path, warnings_seen[0])


if __name__ == "__main__":
    unittest.main()
