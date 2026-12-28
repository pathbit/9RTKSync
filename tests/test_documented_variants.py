"""The gateway variants page has to exist, be linked and agree with the code.

Someone who arrives with a fork or a rewrite of the gateway has one question:
does it work, and what do I set? The answer lives in
`docs/wiki/Gateway-Variants.md` and its translations. If the page disappears,
drops out of the index, loses the row of a measured variant, stops naming one of
the two settings it explains, or stops naming a gateway or a kind of storage
that the synchronizer refuses by name, nothing else breaks -- and the reader is
left without it.
"""

import os
import re
import sqlite3
import tempfile
import unittest

from nine_rtksync import gateway
from nine_rtksync.identity import GATEWAY_NAME, PRODUCT_NAME

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIKI = os.path.join(ROOT, "docs", "wiki")
PAGE = "Gateway-Variants.md"
# The Portuguese page is required. Any other translation is checked once it exists.
REQUIRED_TRANSLATION = "Gateway-Variants-pt-BR.md"

# One table row per measured variant. The marker identifies the variant in the
# first column and is written the same way in every language.
VARIANTS = {
    "the original": "decolua/",
    "mibp fork": "9router-mibp-version",
    "VansRouter fork": "VansRouter",
    "10router fork": "10router",
    "vibecoder fork": "vibecoder11200/",
    "fork with encrypted credentials (npm)": "9router-pro",
    "Go rewrite (9RouterX)": "9routerx",
    "Go rewrite (9router-go)": "9router-go",
    "Rust rewrite": "9router-rs",
    "fork with JSON state": "n9router",
}

# The two settings the page explains and the reference has to list.
SETTINGS = ("ROUTER_API_KEY", "COMBOS_SYNC_ENABLED")


def read(name: str) -> str:
    with open(os.path.join(WIKI, name), encoding="utf-8") as f:
        return f.read()


def pages() -> dict:
    """The English page and every translation of it, by file name."""
    stem = PAGE[: -len(".md")]
    names = sorted(n for n in os.listdir(WIKI) if n.startswith(stem + "-") and n.endswith(".md"))
    assert REQUIRED_TRANSLATION in names, f"missing docs/wiki/{REQUIRED_TRANSLATION}"
    return {name: read(name) for name in [PAGE, *names]}


def first_columns(text: str) -> list:
    """The first cell of every table row, header rulers excluded."""
    return [
        line.split("|")[1]
        for line in text.splitlines()
        if line.startswith("|") and not line.startswith("| :---")
    ]


def refusal_for_json_state() -> str:
    """The message for a gateway with no SQLite file and its state in JSON."""
    with tempfile.TemporaryDirectory() as folder:
        with open(os.path.join(folder, gateway.JSON_STATE_FILE), "w", encoding="utf-8") as f:
            f.write("{}")
        # Without the temporary path: only the text the code writes matters.
        return gateway.find_json_state(os.path.join(folder, "data.sqlite")).replace(folder, "")


def refusal_for_foreign_database() -> str:
    """The message for a SQLite file that is not this gateway's database."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "data.sqlite")
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE other (id TEXT)")
        connection.commit()
        connection.close()
        usable, reason = gateway.db_is_usable(path)
        assert not usable, "a database without the connections table was accepted"
        return reason.replace(path, "")


def refusals_as_the_page_quotes_them() -> list:
    """The refusals the code writes, with paths and numbers replaced by the page's placeholders."""
    with tempfile.TemporaryDirectory() as folder:
        database = os.path.join(folder, "data.sqlite")
        with open(os.path.join(folder, gateway.JSON_STATE_FILE), "w", encoding="utf-8") as f:
            f.write("{}")
        json_state = gateway.find_json_state(database).replace(database, "<DB_PATH>").replace(folder, "<folder>")
        directory = gateway.db_is_usable(folder)[1].replace(folder, "<DB_PATH>")

        connection = sqlite3.connect(database)
        connection.execute("CREATE TABLE other (id TEXT)")
        connection.commit()
        no_table = gateway.db_is_usable(database)[1].replace(database, "<DB_PATH>")
        connection.execute("CREATE TABLE providerConnections (id TEXT)")
        connection.commit()
        connection.close()
        no_column = gateway.db_is_usable(database)[1].replace(database, "<DB_PATH>")
        no_column = no_column.split("has no column ")[0] + "has no column <names>"

        no_access = gateway.db_permission_error(database, sqlite3.OperationalError("readonly database"))
        no_access = no_access.replace(database, "<DB_PATH>", 1).replace(database, "<path>")
        no_access = no_access.replace("(readonly database)", "(<cause>)")
        no_access = re.sub(r"\d+:\d+", "<uid>:<gid>", no_access)
    return [json_state, no_table, no_column, directory, no_access]


class TestDocumentedVariants(unittest.TestCase):
    def test_the_page_exists_and_the_indexes_link_to_it(self):
        self.assertTrue(os.path.isfile(os.path.join(WIKI, PAGE)), f"missing docs/wiki/{PAGE}")
        for index in ("_Sidebar.md", "Home.md"):
            self.assertIn(f"({PAGE})", read(index), f"{index} does not link {PAGE}")
        for name in pages():
            self.assertIn(f"({name})", read("_Sidebar.md") + read(PAGE), f"nothing links {name}")

    def test_every_measured_variant_has_a_table_row_in_every_language(self):
        for name, text in pages().items():
            columns = first_columns(text)
            for variant, marker in VARIANTS.items():
                self.assertTrue(
                    any(marker in cell for cell in columns),
                    f"{name} has no table row for the variant: {variant}",
                )

    def test_the_two_settings_are_on_the_page_and_in_the_reference(self):
        reference = read("Configuration.md")
        for setting in SETTINGS:
            self.assertIn(f"`{setting}`", reference, f"Configuration.md does not list {setting}")
            for name, text in pages().items():
                self.assertIn(setting, text, f"{name} does not name the setting: {setting}")

    def test_every_gateway_and_store_the_refusals_name_is_on_the_page(self):
        json_state = refusal_for_json_state()
        foreign = refusal_for_foreign_database()
        self.assertTrue(json_state, "the code no longer refuses JSON state")

        # Everything the refusals name, read from the messages themselves: the
        # gateways, the product, the state file, the accepted storage, the
        # sentence saying the file belongs to someone else and the cure for a
        # permission problem.
        named = set(re.findall(r"\bn?9[Rr]outer[\w-]*", json_state + " " + foreign))
        named.update({GATEWAY_NAME, PRODUCT_NAME, gateway.JSON_STATE_FILE})
        named.update(re.findall(r"\bSQLite store\b|\bJSON file\b", json_state))
        named.add(foreign.split(":", 1)[0].strip())
        named.add(gateway.PERMISSION_FIX)
        self.assertGreaterEqual(len(named), 7, f"the refusals name too little: {sorted(named)}")

        for name, text in pages().items():
            for word in sorted(named):
                self.assertIn(word, text, f"{name} does not quote what the refusal names: {word}")

    def test_the_refusals_are_quoted_exactly_as_the_code_writes_them(self):
        # The page quotes the refusals in full, so an operator can find theirs
        # with a search. A message that changes in the code and not in the page
        # leaves the search empty.
        refusals = refusals_as_the_page_quotes_them()
        for refusal in refusals:
            self.assertTrue(refusal, "the code no longer gives one of the refusals")
        for name, text in pages().items():
            for refusal in refusals:
                self.assertIn(refusal, text, f"{name} does not quote the refusal as the code writes it")

    def test_the_key_shapes_the_catalogue_never_sends_are_on_the_page(self):
        for name, text in pages().items():
            for marker in gateway.HASH_MARKERS:
                self.assertIn(f"`{marker}`", text, f"{name} does not name the hash: {marker}")
            for field in gateway.ENVELOPE_KEYS:
                self.assertIn(f"`{field}`", text, f"{name} does not name the envelope field: {field}")


if __name__ == "__main__":
    unittest.main()
