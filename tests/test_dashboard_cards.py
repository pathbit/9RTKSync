"""Os seis cartões existem, sempre, e na mesma ordem dos painéis irmãos.

A regra do dono é uma só: "as telas têm cards diferentes entre LiteLlmRTKSync,
OmniRTKSync e etc, tem que ter todos os cards iguais". O que pode mudar é o
CONTEÚDO; a existência e a ordem, não.

Isto já quebrou uma vez em silêncio: este painel listava conexões e combos e não
tinha "chaves virtuais" nem "modelos cadastrados", enquanto o LiteLlmRTKSync
tinha os dois e nenhum dos outros. Ninguém viu no diff — cada repositório,
sozinho, parecia coerente. Quem descobriu foi quem abriu as três telas lado a
lado.

Quando o gateway não tem o dado, o cartão continua na tela com o estado vazio
explicando por quê. É por isso que a guarda confere o cartão VAZIO também: a
tentação, ao portar, é esconder o que não tem dado.
"""

import unittest

from nine_rtksync.gateway import build_registered_models, fetch_gateway_models
from nine_rtksync.i18n import LANGUAGES, translate
from nine_rtksync.models import ConnectionRecord, VirtualKeyRecord
from nine_rtksync import render

# A ordem acordada para os três painéis. A chave é o título traduzido de cada
# cartão, porque é isso que o operador vê.
CARD_ORDER = (
    "gateway.title",       # 1. Conexão com o gateway
    "cron.title",          # 2. Agendador
    "connections.title",   # 3. Conexões monitoradas
    "keys.title",          # 4. Chaves virtuais
    "models.title",        # 5. Modelos cadastrados
    "combos.title",        # 6. Combos de resiliência
)


def card_header(key, lang):
    """O título como ele aparece no CABEÇALHO do cartão, e não em qualquer lugar.

    Procurar só pelo texto traduzido acusa o lugar errado: "Chaves de API" é
    também o rótulo de um cartão de métrica lá no topo, que vem antes de todos
    os seis e faria a ordem parecer trocada. O que identifica o cabeçalho é o
    ícone imediatamente antes do texto.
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
        """Estado vazio honesto é melhor que assimetria — e o vazio diz por quê."""
        html = page("pt")
        self.assertIn(translate("keys.title", "pt"), html)
        self.assertIn(translate("keys.empty", "pt"), html)
        self.assertIn(translate("models.title", "pt"), html)
        self.assertIn(translate("models.empty", "pt"), html)

    def test_empty_catalog_says_which_of_three_reasons_applies(self):
        """"Nenhum modelo" e "não deu para perguntar" não podem desenhar igual."""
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
        """Chave virtual não se renova: o único carimbo que ela tem é o de emissão."""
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
        """Ele já tem cartão próprio: contá-lo aqui faria a contagem mentir."""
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
        # Sem conexão dona, não se inventa veredito nenhum.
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
        """Paginar substituiu o corte fixo em 150 linhas.

        Truncar em silêncio mentia sobre o tamanho do catálogo, e truncar
        avisando ("mostrando 150 de 550") deixava as outras 400 linhas
        inalcançáveis. Dez por página mostra menos e não esconde nada.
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
    """O material do token não pode chegar à página por nenhum dos cartões novos."""

    def test_virtual_key_token_is_never_rendered(self):
        secret = "sk-SEGREDO-QUE-NAO-PODE-VAZAR"
        # Mesmo que alguém passe a linha inteira do banco, incluindo a coluna
        # `key` que get_all_api_keys não lê, nada dela chega ao HTML.
        key = VirtualKeyRecord.from_row(
            {"id": "uuid-1", "name": "ponte", "key": secret, "isActive": True}
        )
        html = render.render_keys_table([key], "pt")
        self.assertNotIn(secret, html)


if __name__ == "__main__":
    unittest.main()
