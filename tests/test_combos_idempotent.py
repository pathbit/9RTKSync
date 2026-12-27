"""Combo management writes only what changed, and can be switched off.

Measured on the gateway: every cycle rewrote ``updatedAt`` of the five managed
combos although nothing had changed. And there was no way to tell the
synchronizer to leave the combos of the gateway alone.
"""

import json
import os
import sqlite3
import tempfile
import unittest
import unittest.mock

from nine_rtksync.combos import available_combo_prefixes, sync_combos
from nine_rtksync.config import Settings
from nine_rtksync.daemon import SyncEngine

SENTINEL = "2020-01-01T00:00:00.000Z"


class ComboStoreCase(unittest.TestCase):
    def setUp(self):
        self.db_path = os.path.join(tempfile.mkdtemp(), "data.sqlite")
        con = sqlite3.connect(self.db_path)
        con.executescript(
            """
            CREATE TABLE providerConnections (
                id TEXT PRIMARY KEY, provider TEXT NOT NULL, name TEXT NOT NULL,
                data TEXT NOT NULL, createdAt TEXT NOT NULL, updatedAt TEXT NOT NULL
            );
            CREATE TABLE providerNodes (id TEXT PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE combos (
                id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, kind TEXT NOT NULL,
                models TEXT NOT NULL, createdAt TEXT NOT NULL, updatedAt TEXT NOT NULL
            );
            """
        )
        con.commit()
        con.close()

    def execute(self, sql, params=()):
        con = sqlite3.connect(self.db_path)
        try:
            rows = con.execute(sql, params).fetchall()
            con.commit()
            return rows
        finally:
            con.close()

    def connect(self, provider):
        self.execute(
            "INSERT INTO providerConnections VALUES (?,?,?,?,?,?)",
            (f"id-{provider}", provider, provider, '{"apiKey":"sk-FAKE-0000"}', SENTINEL, SENTINEL),
        )

    def combos(self):
        return self.execute("SELECT id, name, kind, models, createdAt, updatedAt FROM combos ORDER BY id")

    def stamp_every_combo(self):
        """Marks updatedAt so that any later write to the row is visible."""
        self.execute("UPDATE combos SET updatedAt = ?", (SENTINEL,))


class TestAnUnchangedComboIsNotTouched(ComboStoreCase):
    def setUp(self):
        super().setUp()
        self.connect("antigravity")
        self.first_pass = sync_combos(self.db_path, module="all")
        self.stamp_every_combo()

    def test_the_first_pass_reports_what_it_inserted(self):
        self.assertEqual(self.first_pass, len(self.combos()))
        self.assertGreater(self.first_pass, 0)

    def test_the_second_pass_writes_nothing(self):
        before = self.combos()

        changed = sync_combos(self.db_path, module="all")

        self.assertEqual(changed, 0)
        self.assertEqual(self.combos(), before)
        self.assertTrue(all(row[5] == SENTINEL for row in self.combos()))

    def test_the_spacing_of_the_stored_json_does_not_matter(self):
        # The gateway stores compact JSON; the wanted list is the same list.
        for combo_id, _, _, models, _, _ in self.combos():
            compact = json.dumps(json.loads(models), separators=(",", ":"))
            self.execute("UPDATE combos SET models = ? WHERE id = ?", (compact, combo_id))
        before = self.combos()

        changed = sync_combos(self.db_path, module="all")

        self.assertEqual(changed, 0)
        self.assertEqual(self.combos(), before)

    def test_a_combo_with_other_models_is_updated_and_only_that_one(self):
        self.execute("UPDATE combos SET models = ? WHERE id = ?", ('["ag/some-other-model"]', "claudegravity-thinking"))

        changed = sync_combos(self.db_path, module="all")

        self.assertEqual(changed, 1)
        stamps = {row[0]: row[5] for row in self.combos()}
        self.assertNotEqual(stamps.pop("claudegravity-thinking"), SENTINEL)
        self.assertEqual(set(stamps.values()), {SENTINEL})
        models = self.execute("SELECT models FROM combos WHERE id = 'claudegravity-thinking'")[0][0]
        self.assertIn("ag/claude-opus-4-6-thinking", json.loads(models))

    def test_a_combo_with_another_kind_is_updated(self):
        self.execute("UPDATE combos SET kind = 'other' WHERE id = 'claudegravity-thinking'")

        changed = sync_combos(self.db_path, module="all")

        self.assertEqual(changed, 1)
        self.assertEqual(self.execute("SELECT kind FROM combos WHERE id = 'claudegravity-thinking'"), [("llm",)])

    def test_stored_models_that_are_not_json_are_rewritten(self):
        self.execute("UPDATE combos SET models = 'not json' WHERE id = 'claudegravity-thinking'")

        changed = sync_combos(self.db_path, module="all")

        self.assertEqual(changed, 1)
        models = self.execute("SELECT models FROM combos WHERE id = 'claudegravity-thinking'")[0][0]
        self.assertIsInstance(json.loads(models), list)


class TestComboManagementCanBeSwitchedOff(ComboStoreCase):
    def setUp(self):
        super().setUp()
        self._env = dict(os.environ)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)

    def cycle(self, **settings):
        engine = SyncEngine(Settings(db_path=self.db_path, validate_credentials=False, enable_web=False, **settings))
        engine.providers = []
        return engine.sync_all()

    def from_env(self, value):
        os.environ.pop("COMBOS_SYNC_ENABLED", None)
        if value is not None:
            os.environ["COMBOS_SYNC_ENABLED"] = value
        return Settings.from_env(env_file=os.path.join(os.path.dirname(self.db_path), "no-such.env"))

    def test_it_is_on_by_default(self):
        self.assertTrue(Settings(db_path=self.db_path).combos_sync_enabled)
        self.assertTrue(self.from_env(None).combos_sync_enabled)
        # An empty value is the same as no value.
        self.assertTrue(self.from_env("").combos_sync_enabled)

    def test_the_environment_switches_it(self):
        for value in ("0", "false", "False", "OFF", "no"):
            with self.subTest(value=value):
                self.assertFalse(self.from_env(value).combos_sync_enabled)
        for value in ("1", "true", "ON", "yes"):
            with self.subTest(value=value):
                self.assertTrue(self.from_env(value).combos_sync_enabled)

    def test_switched_off_the_cycle_does_not_create_combos(self):
        self.connect("antigravity")

        summary = self.cycle(combos_sync_enabled=False)

        self.assertEqual(self.combos(), [])
        self.assertEqual(summary["combos_synced"], 0)
        self.assertTrue(summary["success"])

    def test_switched_off_the_cycle_neither_updates_nor_removes_combos(self):
        # One managed combo the operator edited, and one that the cycle would
        # remove because no connection serves its only model.
        self.connect("antigravity")
        self.execute(
            "INSERT INTO combos VALUES (?,?,?,?,?,?)",
            ("claudegravity-thinking", "claudegravity-thinking", "llm", '["ag/edited-by-the-operator"]', SENTINEL, SENTINEL),
        )
        self.execute(
            "INSERT INTO combos VALUES (?,?,?,?,?,?)",
            ("arsenal-offline", "arsenal-offline", "llm", '["openai-compatible-chat-ollama-local/fake-model"]', SENTINEL, SENTINEL),
        )
        before = self.combos()

        self.cycle(combos_sync_enabled=False)

        self.assertEqual(self.combos(), before)

    def test_switched_off_the_cycle_does_not_even_call_the_combo_manager(self):
        self.connect("antigravity")
        with unittest.mock.patch("nine_rtksync.daemon.sync_combos") as manager:
            self.cycle(combos_sync_enabled=False)
        manager.assert_not_called()

    def test_switched_on_the_cycle_manages_the_combos(self):
        self.connect("antigravity")

        summary = self.cycle()

        self.assertGreater(len(self.combos()), 0)
        self.assertEqual(summary["combos_synced"], len(self.combos()))
        # And the cycle right after it has nothing left to write.
        self.assertEqual(self.cycle()["combos_synced"], 0)


class TestTheGeminiCliIsNotTheAntigravityPrefix(ComboStoreCase):
    """In the gateway's provider registry the Gemini CLI is ``gc``; only Antigravity is ``ag``."""

    def test_a_gemini_cli_connection_is_the_gc_prefix(self):
        self.connect("gemini-cli")
        self.assertEqual(available_combo_prefixes(self.db_path), {"gc"})

    def test_a_gemini_cli_connection_alone_does_not_keep_the_ag_models(self):
        self.connect("gemini-cli")

        sync_combos(self.db_path, module="all")

        self.assertEqual(self.combos(), [], "no Antigravity account, so nobody serves ag/...")

    def test_an_antigravity_connection_is_still_the_ag_prefix(self):
        self.connect("antigravity")
        self.assertEqual(available_combo_prefixes(self.db_path), {"ag"})


if __name__ == "__main__":
    unittest.main()
