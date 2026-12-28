"""The arsenal combos under their old names, and the new ones next to them."""

import json
import os
import sqlite3
import tempfile
import unittest

from nine_rtksync.combos import get_default_combos, sync_combos
from nine_rtksync.gateway import upsert_connection

RENAMED = {"arsenal-supremo": "arsenal-supreme", "arsenal-rapido": "arsenal-fast"}
MODEL = '["groq/openai/gpt-oss-120b"]'


class TestArsenalNames(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db_path = os.path.join(folder.name, "data.sqlite")
        with self.connect() as conn:
            conn.execute("CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT NOT NULL,"
                         " name TEXT NOT NULL, data TEXT NOT NULL, createdAt TEXT NOT NULL,"
                         " updatedAt TEXT NOT NULL)")
            conn.execute("CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL,"
                         " kind TEXT NOT NULL, models TEXT NOT NULL, createdAt TEXT NOT NULL,"
                         " updatedAt TEXT NOT NULL)")
        upsert_connection(self.db_path, provider="groq", name="groq", data={"token": "x"})

    def connect(self):
        conn = sqlite3.connect(self.db_path)
        self.addCleanup(conn.close)
        return conn

    def store(self, combo_id, name, models):
        with self.connect() as conn:
            conn.execute("INSERT INTO combos VALUES (?, ?, 'llm', ?, 'then', 'then')",
                         (combo_id, name, models))

    def row(self, name):
        return self.connect().execute(
            "SELECT id, models FROM combos WHERE name = ?", (name,)).fetchone()

    def test_each_old_name_keeps_the_models_of_the_new_one(self):
        combos = {name: models for _, name, _, models in get_default_combos("all")}
        for old, new in RENAMED.items():
            self.assertEqual(combos[old], combos[new])

    def test_a_database_that_has_the_old_names_keeps_them_current(self):
        for old in RENAMED:
            self.store(old, old, '["groq/retired-model"]')
        sync_combos(self.db_path)
        for old, new in RENAMED.items():
            self.assertNotIn("retired-model", self.row(old)[1])
            self.assertEqual(json.loads(self.row(old)[1]), json.loads(self.row(new)[1]))

    def test_a_user_combo_spelled_like_a_new_name_is_left_alone(self):
        self.store("made-by-the-user", "arsenal-fast", '["groq/my-own-model"]')
        sync_combos(self.db_path)
        self.assertEqual(self.row("arsenal-fast"), ("made-by-the-user", '["groq/my-own-model"]'))
        self.assertEqual(self.row("arsenal-rapido")[1], MODEL)

    def test_a_user_combo_is_not_removed_when_no_provider_is_left(self):
        self.store("arsenal-supreme", "my supreme", '["groq/my-own-model"]')
        with self.connect() as conn:
            conn.execute("DELETE FROM providerConnections")
        sync_combos(self.db_path)
        self.assertEqual(self.row("my supreme"), ("arsenal-supreme", '["groq/my-own-model"]'))

    def test_the_new_row_of_this_project_is_updated_and_removed_like_the_others(self):
        self.store("arsenal-fast", "arsenal-fast", '["groq/retired-model"]')
        sync_combos(self.db_path)
        self.assertEqual(self.row("arsenal-fast")[1], MODEL)
        with self.connect() as conn:
            conn.execute("DELETE FROM providerConnections")
        sync_combos(self.db_path)
        self.assertIsNone(self.row("arsenal-fast"))


if __name__ == "__main__":
    unittest.main()
