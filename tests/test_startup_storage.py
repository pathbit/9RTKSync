"""The dashboard storage needs to be born at startup, inside the data volume.

Before this, when the DB_PATH directory did not exist yet -- which is the state
of the first boot, because the one that creates this directory is the gateway --
the path resolution silently fell back to $HOME. The preferences database, where
the dashboard password lives, was written outside the volume: the password
vanished when the container was recreated and the dashboard went back to asking
for the recovery credential.
"""

import os
import tempfile
import unittest.mock

from nine_rtksync import cli
from nine_rtksync.auth import read_db_credentials, write_db_credentials
from nine_rtksync.config import Settings
from nine_rtksync.daemon import run_daemon


class TestStorageAtStartup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Path that does NOT exist yet, on purpose.
        self.data_dir = os.path.join(self.tmp.name, "app", "data", "db")
        self.db_path = os.path.join(self.data_dir, "data.sqlite")
        self.assertFalse(os.path.exists(self.data_dir))

    def settings(self):
        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DATA_DIR", None)
            return Settings(db_path=self.db_path, validate_credentials=False)

    def test_the_gateway_folder_is_neither_created_nor_bypassed(self):
        saml_settings = self.settings()
        path = saml_settings.get_auth_file_path()
        self.assertEqual(os.path.dirname(path), self.data_dir)
        self.assertEqual(saml_settings.ensure_recovery_hash(), ("", False))
        self.assertFalse(os.path.exists(self.data_dir), "the one that creates the database folder is the gateway")

    def test_the_recovery_credential_is_written_once_the_gateway_creates_the_folder(self):
        saml_settings = self.settings()
        saml_settings.ensure_recovery_hash()
        os.makedirs(self.data_dir)

        value, generated = saml_settings.ensure_recovery_hash()

        self.assertTrue(generated)
        with open(saml_settings.get_recovery_file_path(), encoding="utf-8") as file_path:
            self.assertEqual(file_path.read(), value)

    def test_an_explicit_data_dir_is_created(self):
        ours = os.path.join(self.tmp.name, "dashboard")
        with unittest.mock.patch.dict(os.environ, {"DATA_DIR": ours}):
            path = Settings(db_path=self.db_path, validate_credentials=False).get_auth_file_path()
        self.assertTrue(os.path.isdir(ours))
        self.assertEqual(os.path.dirname(path), ours)

    def test_the_preferences_database_lives_beside_the_gateway_database(self):
        prefs = self.settings().get_prefs_path()
        self.assertEqual(os.path.dirname(prefs), self.data_dir)
        self.assertNotEqual(
            os.path.dirname(prefs),
            os.path.expanduser("~"),
            "the dashboard password cannot be written outside the data volume",
        )

    def test_the_password_survives_a_second_resolution(self):
        """Simulates recreating the container: resolving again has to find the same password."""
        prefs = self.settings().get_prefs_path()
        self.assertTrue(write_db_credentials(prefs, "admin", "Sample1!"))

        # Second resolution, with the directory now existing.
        prefs_again = self.settings().get_prefs_path()
        self.assertEqual(prefs, prefs_again)
        self.assertIsNotNone(read_db_credentials(prefs_again))

    def test_a_path_that_cannot_be_created_does_not_crash(self):
        settings = Settings(db_path="/proc/cannot-create/data.sqlite", validate_credentials=False)
        path = settings.get_auth_file_path()
        # Does not raise.
        self.assertTrue(path.endswith(".dashboard_auth.json"))


class TestRecoveryAfterTheGateway(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data_dir = os.path.join(self.tmp.name, "data", "db")
        self.db_path = os.path.join(self.data_dir, "data.sqlite")
        env = unittest.mock.patch.dict(os.environ, {"LOG_DIR": os.path.join(self.tmp.name, "logs")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("DATA_DIR", None)

    def test_the_daemon_waits_for_the_folder_and_then_writes_the_credential(self):
        hooks = []
        argv = ["9rtksync", "--daemon", "--db-path", self.db_path]
        with unittest.mock.patch("sys.argv", argv), \
             unittest.mock.patch.object(cli, "run_daemon", lambda saml_settings, hook=None: hooks.append(hook)):
            cli.main()
        self.assertFalse(os.path.exists(self.data_dir))
        (hook,) = hooks
        self.assertFalse(hook())

        os.makedirs(self.data_dir)

        self.assertTrue(hook())
        self.assertTrue(os.path.isfile(os.path.join(self.data_dir, ".dashboard_recovery")))

    def test_the_loop_calls_the_hook_until_it_succeeds(self):
        responses, call_log, rounds = iter([False, False, True]), [], []

        def hook():
            call_log.append(1)
            return next(responses)

        def nap(_):
            rounds.append(1)
            if len(rounds) == 6:
                raise KeyboardInterrupt

        saml_settings = Settings(db_path=self.db_path, enable_web=False, cron_enabled=False)
        with unittest.mock.patch("nine_rtksync.daemon.time.sleep", nap), \
             unittest.mock.patch("nine_rtksync.daemon.signal.signal"), \
             unittest.mock.patch("builtins.print"), self.assertRaises(KeyboardInterrupt):
            run_daemon(saml_settings, hook)
        self.assertEqual(len(call_log), 3)


if __name__ == "__main__":
    unittest.main()
