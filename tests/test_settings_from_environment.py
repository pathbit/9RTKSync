"""What looks like switching a feature off has to switch it off.

MEASURED: ``CREDENTIAL_CHECK_ENABLED``, ``CRON_ENABLED`` and
``ENABLE_WEB_DASHBOARD`` were compared, case and all, with ``0``, ``false`` and
``no``. ``False``, ``OFF`` or ``No`` left the feature on, and for the first one
that means the keys kept going out to the providers. ``SYNC_INTERVAL=5m`` ended
in a traceback.

Every secret in this file is fake.
"""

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

from nine_rtksync.config import Settings
from nine_rtksync.daemon import SyncEngine
from nine_rtksync.logs import get_logger

SWITCHES = {
    "CRON_ENABLED": "cron_enabled",
    "CREDENTIAL_CHECK_ENABLED": "validate_credentials",
    "ENABLE_WEB_DASHBOARD": "enable_web",
    "COMBOS_SYNC_ENABLED": "combos_sync_enabled",
}
NUMBERS = {
    "SYNC_INTERVAL": "sync_interval",
    "CRON_INTERVAL": "cron_interval",
    "REFRESH_MARGIN": "refresh_margin",
    "WEB_PORT": "web_port",
    "CREDENTIAL_CHECK_TIMEOUT": "validation_timeout",
}
NO_ENV_FILE = os.path.join(tempfile.gettempdir(), "no-such-file.env")


def settings_with(**environment):
    """Settings read from the environment, with only these variables changed."""
    with patch.dict(os.environ, {"DB_PATH": "/fake/data.sqlite", "HOST_HOME": "/fake/host/home"}):
        for name in list(SWITCHES) + list(NUMBERS):
            os.environ.pop(name, None)
        os.environ.update(environment)
        return Settings.from_env(env_file=NO_ENV_FILE)


class TestSwitches(unittest.TestCase):
    def test_every_way_of_writing_off_switches_the_feature_off(self):
        for name, field in SWITCHES.items():
            for value in ("0", "false", "no", "off", "False", "FALSE", "No", "NO", "Off", "OFF", " 0", "0 "):
                with self.subTest(name=name, value=value):
                    self.assertIs(getattr(settings_with(**{name: value}), field), False)

    def test_every_way_of_writing_on_switches_the_feature_on(self):
        for name, field in SWITCHES.items():
            for value in ("1", "true", "yes", "on", "True", "TRUE", "Yes", "ON", " 1 "):
                with self.subTest(name=name, value=value):
                    self.assertIs(getattr(settings_with(**{name: value}), field), True)

    def test_absent_or_empty_is_the_default_which_is_on(self):
        for name, field in SWITCHES.items():
            with self.subTest(name=name):
                self.assertIs(getattr(settings_with(), field), True)
                self.assertIs(getattr(settings_with(**{name: ""}), field), True)
                self.assertIs(getattr(settings_with(**{name: "   "}), field), True)

    def test_only_the_four_words_switch_a_feature_on(self):
        for name, field in SWITCHES.items():
            with self.subTest(name=name):
                self.assertIs(getattr(settings_with(**{name: "maybe"}), field), False)


class TestTheCredentialCheckReallyIsOff(unittest.TestCase):
    def test_no_key_leaves_when_it_is_switched_off_with_a_capital_letter(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        db_path = os.path.join(folder, "data.sqlite")
        con = sqlite3.connect(db_path)
        con.executescript(
            """
            CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, name TEXT,
                data TEXT, createdAt TEXT, updatedAt TEXT);
            CREATE TABLE providerNodes (id TEXT PRIMARY KEY, name TEXT);
            CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT UNIQUE, kind TEXT, models TEXT,
                createdAt TEXT, updatedAt TEXT);
            """
        )
        con.execute(
            "INSERT INTO providerConnections VALUES (?,?,?,?,?,?)",
            ("row-groq", "groq", "Fake groq", json.dumps({"apiKey": "gsk_FAKE_0000000000000000"}), "", ""),
        )
        con.commit()
        con.close()

        for value, expected in (("False", 0), ("OFF", 0), ("1", 1)):
            with self.subTest(value=value):
                settings = settings_with(CREDENTIAL_CHECK_ENABLED=value, COMBOS_SYNC_ENABLED="0")
                settings.db_path = db_path
                settings.host_home = folder
                engine = SyncEngine(settings)
                requests = []

                def record(request, *args, **kwargs):
                    requests.append(request.full_url)
                    raise OSError("no network in this test")

                with patch("urllib.request.OpenerDirector.open", side_effect=record), \
                        self.assertLogs(get_logger(), level="INFO"):
                    engine.sync_all()

                self.assertEqual(len(requests), expected, requests)


class TestNumbers(unittest.TestCase):
    def test_a_value_that_is_not_a_number_says_which_variable_and_why(self):
        with self.assertRaises(ValueError) as raised:
            settings_with(SYNC_INTERVAL="5m")

        self.assertEqual(
            str(raised.exception),
            "Invalid value for SYNC_INTERVAL: '5m' is not a whole number (example: SYNC_INTERVAL=300)",
        )

    def test_every_numeric_variable_is_named_in_its_own_message(self):
        for name in NUMBERS:
            with self.subTest(name=name):
                with self.assertRaises(ValueError) as raised:
                    settings_with(**{name: "soon"})
                self.assertIn(f"Invalid value for {name}: 'soon'", str(raised.exception))

    def test_a_fraction_is_not_a_whole_number_but_is_a_timeout(self):
        with self.assertRaises(ValueError) as raised:
            settings_with(WEB_PORT="90.5")
        self.assertIn("is not a whole number", str(raised.exception))
        self.assertEqual(settings_with(CREDENTIAL_CHECK_TIMEOUT="2.5").validation_timeout, 2.5)

    def test_valid_values_are_read_as_before(self):
        settings = settings_with(
            SYNC_INTERVAL="120", CRON_INTERVAL=" 45 ", REFRESH_MARGIN="600", WEB_PORT="9191",
            CREDENTIAL_CHECK_TIMEOUT="3",
        )
        self.assertEqual(
            (settings.sync_interval, settings.cron_interval, settings.refresh_margin, settings.web_port,
             settings.validation_timeout),
            (120, 45, 600, 9191, 3.0),
        )

    def test_absent_or_empty_is_the_default(self):
        for environment in ({}, {name: "" for name in NUMBERS}, {name: "  " for name in NUMBERS}):
            with self.subTest(environment=environment):
                settings = settings_with(**environment)
                self.assertEqual(
                    (settings.sync_interval, settings.cron_interval, settings.refresh_margin,
                     settings.web_port, settings.validation_timeout),
                    (300, 300, 900, 9090, 8.0),
                )

    def test_the_scheduler_inherits_the_sync_interval_when_it_has_none(self):
        self.assertEqual(settings_with(SYNC_INTERVAL="77").cron_interval, 77)
        self.assertEqual(settings_with(SYNC_INTERVAL="77", CRON_INTERVAL="33").cron_interval, 33)


class TestTheCommandLineSaysItWithoutATraceback(unittest.TestCase):
    def test_an_invalid_number_exits_with_one_clear_line(self):
        source = Path(__file__).resolve().parents[1] / "src"
        with tempfile.TemporaryDirectory() as workspace:
            environment = {
                "PYTHONPATH": str(source),
                "HOST_HOME": workspace,
                "DATA_DIR": workspace,
                "LOG_DIR": os.path.join(workspace, "logs"),
                "LOG_TO_STDOUT": "0",
                "SYNC_INTERVAL": "5m",
            }
            if os.name == "nt":
                environment["SystemRoot"] = os.environ["SystemRoot"]
            result = subprocess.run(
                [sys.executable, "-m", "nine_rtksync", "--once",
                 "--db-path", os.path.join(workspace, "not-yet.sqlite")],
                cwd=workspace,
                env=environment,
                capture_output=True,
                text=True,
                timeout=30,
            )

        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(
            result.stderr.strip(),
            "[ERROR] Invalid value for SYNC_INTERVAL: '5m' is not a whole number (example: SYNC_INTERVAL=300)",
        )
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
