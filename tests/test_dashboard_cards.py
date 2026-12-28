"""The six cards exist, always, and in the same order as the sibling dashboards.

The owner's rule is a single one: "the screens have different cards between
LiteLlmRTKSync, OmniRTKSync and so on, they all have to have the same cards".
What may change is the CONTENT; the existence and the order may not.

This has broken once in silence: this dashboard listed connections and combos and
had no "virtual keys" or "registered models", while LiteLlmRTKSync had both and
none of the others. Nobody saw it in the diff — each repository, on its own,
looked coherent. The one who found it was whoever opened the three screens side
by side.

When the gateway does not have the data, the card stays on the screen with the
empty state explaining why. That is why the guard checks the EMPTY card too: the
temptation, when porting, is to hide what has no data.
"""

import unittest

from nine_rtksync.gateway import build_registered_models, fetch_gateway_models
from nine_rtksync.i18n import LANGUAGES, translate
from nine_rtksync.models import ConnectionRecord, VirtualKeyRecord
from nine_rtksync import render

# The agreed order for the three dashboards. The key is the translated title of
# each card, because that is what the operator sees.
CARD_ORDER = (
    "gateway.title",       # 1. Gateway connection
    "cron.title",          # 2. Scheduler
    "connections.title",   # 3. Monitored connections
    "keys.title",          # 4. Virtual keys
    "models.title",        # 5. Registered models
    "combos.title",        # 6. Resilience combos
)


def card_header(key, lang):
    """The title as it appears in the card HEADER, not just anywhere.

    Searching only for the translated text blames the wrong place: "API keys" is also
    the label of a metric card up at the top, which comes before all six and would
    make the order look swapped. What identifies the header is the icon right before
    the text.
    """
    return f'aria-hidden="true"></i>{translate(key, lang)}'


def page(lang="pt", **extra):
    base = dict(
        connections=[],
        combos=[],
        cron={"active": False},
        gateway={"url": "http://9rtk-router:20128", "online": True, "latencyMs": 3},
        db_path="/app/data/db/data.sqlite",
        router_url="http://9rtk-router:20128",
        current_user="admin",
        is_default_password=False,
        refresh_margin=900,
        lang=lang,
    )
    base.update(extra)
    return render.render_dashboard(**base)


class TheSixCards(unittest.TestCase):
    def test_all_six_show_in_every_language(self):
        for language in LANGUAGES:
            html = page(language)
            for key in CARD_ORDER:
                with self.subTest(language=language, card=key):
                    self.assertIn(card_header(key, language), html)

    def test_page_order_matches_the_agreed_order(self):
        html = page("pt")
        positions = [html.find(card_header(c, "pt")) for c in CARD_ORDER]
        self.assertNotIn(-1, positions, "algum cartão não foi desenhado")
        self.assertEqual(
            positions,
            sorted(positions),
            "a ordem dos cartões saiu trocada: "
            + ", ".join(f"{c}@{p}" for c, p in zip(CARD_ORDER, positions)),
        )

    def test_without_data_the_card_is_empty_instead_of_vanishing(self):
        """An honest empty state is better than asymmetry — and the empty state says why."""
        html = page("pt")
        self.assertIn(translate("keys.title", "pt"), html)
        self.assertIn(translate("keys.empty", "pt"), html)
        self.assertIn(translate("models.title", "pt"), html)
        self.assertIn(translate("models.empty", "pt"), html)

    def test_empty_catalog_says_which_of_three_reasons_applies(self):
        """"No models" and "could not ask" must not be drawn the same way."""
        without_key = page("pt", models_state="no_key")
        self.assertIn(translate("models.no_key", "pt"), without_key)

        silent = page("pt", models_state="unreachable")
        self.assertIn(translate("models.unreachable", "pt"), silent)


class VirtualKeys(unittest.TestCase):
    def key(self, **fields):
        base = {"id": "uuid-1", "name": "litellm-bridge", "machineId": "f19dff0d",
                "isActive": True, "createdAt": "2026-09-13T20:21:07.765Z"}
        base.update(fields)
        return VirtualKeyRecord.from_row(base)

    def test_the_table_has_the_same_seven_columns_as_siblings(self):
        html = render.render_keys_table([self.key()], "pt")
        self.assertEqual(html.count("<th "), 7)

    def test_a_disabled_key_shows_as_refused(self):
        html = render.render_keys_table([self.key(isActive=False)], "pt")
        self.assertIn(translate("health.invalid", "pt"), html)
        self.assertIn(translate("keys.disabled", "pt"), html)

    def test_issue_date_fills_the_last_renewal_column(self):
        """A virtual key is not renewed: the only timestamp it has is the issue one."""
        html = render.render_keys_table([self.key()], "pt")
        self.assertIn("13/09 20:21", html)


class RegisteredModels(unittest.TestCase):
    CATALOG = {"data": [
        {"id": "arsenal-supremo", "owned_by": "combo"},
        {"id": "groq/llama-3.3-70b", "owned_by": "groq"},
        {"id": "gemini/gemini-3.8-flash", "owned_by": "gemini"},
    ]}

    def read(self, payload=None, status=200):
        import io
        import json

        class FakeHttpResponse(io.BytesIO):
            def __enter__(self_):
                return self_

            def __exit__(self_, *a):
                return False

        body = json.dumps(payload if payload is not None else self.CATALOG).encode()
        return fetch_gateway_models("http://gw:20128", "chave", opener=lambda *a, **k: FakeHttpResponse(body))

    def test_combos_are_not_listed_in_the_model_catalog(self):
        """It already has its own card: counting it here would make the count lie."""
        state, entries = self.read()
        self.assertEqual(state, "ok")
        self.assertEqual([e["id"] for e in entries],
                         ["gemini/gemini-3.8-flash", "groq/llama-3.3-70b"])

    def test_without_an_active_key_the_state_says_so_instead_of_empty(self):
        state, entries = fetch_gateway_models("http://gw:20128", "")
        self.assertEqual((state, entries), ("no_key", []))

    def test_a_silent_gateway_does_not_break_the_page(self):
        def refusal(*a, **k):
            raise OSError("connection refused")

        state, entries = fetch_gateway_models("http://gw:20128", "chave", opener=refusal)
        self.assertEqual((state, entries), ("unreachable", []))

    def test_a_model_inherits_status_from_its_connection(self):
        connection = ConnectionRecord(
            id="c1", provider="groq", name="Groq Cloud PathBit",
            created_at="", updated_at="",
            data_raw='{"apiKey": "x", "credentialState": "invalid"}',
        )
        _, entries = self.read()
        models = build_registered_models(entries, [connection])
        by_id = {m.id: m for m in models}
        self.assertEqual(by_id["groq/llama-3.3-70b"].health_status, "invalid")
        self.assertEqual(by_id["groq/llama-3.3-70b"].connection_name, "Groq Cloud PathBit")
        # With no owning connection, no verdict is made up.
        self.assertEqual(by_id["gemini/gemini-3.8-flash"].health_status, "not_checked")

    def test_the_table_has_the_same_seven_columns_as_siblings(self):
        _, entries = self.read()
        html = render.render_models_table(build_registered_models(entries, []), "pt")
        self.assertEqual(html.count("<th "), 7)

    def catalog(self, how_many):
        return build_registered_models(
            [{"id": f"p/m{n}", "provider": "p"} for n in range(how_many)], []
        )

    def test_a_large_catalog_is_paginated_by_ten(self):
        """Pagination replaced the fixed cut at 150 rows.

        Truncating in silence lied about the size of the catalog, and truncating with a
        notice ("showing 150 of 550") left the other 400 rows unreachable. Ten per page
        shows less and hides nothing.
        """
        html = render.render_models_table(self.catalog(25), "pt")
        self.assertEqual(html.count('<div class="modal fade"'), 10,
                         "a primeira página desenha dez linhas, e só")
        self.assertIn("page_models=2", html, "a barra leva à página seguinte")

    def test_last_catalog_page_holds_the_rest(self):
        html = render.render_models_table(self.catalog(25), "pt",
                                          query={"page_models": ["3"]})
        self.assertEqual(html.count('<div class="modal fade"'), 5)


class NoSecretOnScreen(unittest.TestCase):
    """Token material must not reach the page through any of the new cards."""

    def test_virtual_key_token_is_never_rendered(self):
        secret = "sk-SEGREDO-QUE-NAO-PODE-VAZAR"
        # Even if someone passes the whole database row, including the `key` column that
        # get_all_api_keys does not read, none of it reaches the HTML.
        key = VirtualKeyRecord.from_row(
            {"id": "uuid-1", "name": "ponte", "key": secret, "isActive": True}
        )
        html = render.render_keys_table([key], "pt")
        self.assertNotIn(secret, html)


if __name__ == "__main__":
    unittest.main()
