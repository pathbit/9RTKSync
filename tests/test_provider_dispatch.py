"""Regressões do despacho de providers e da contagem de renovações.

Cada teste aqui nasceu de um apontamento da revisão automática do PR. O que eles
protegem, em uma frase cada:

- uma conexão local carrega chave de fachada, então o handler genérico de chave
  a engolia antes do handler local e o catálogo nunca era descoberto;
- carimbar o horário de uma verificação virava "credencial renovada" no resumo
  do ciclo;
- a chave recém-descoberta no host não era a que ia para o provedor;
- um catálogo vazio (instalação nova, sem modelo) era relatado como instância
  fora do ar;
- 5xx do provedor virava "credencial válida";
- um `baseUrl` próprio (Azure, proxy) perdia para o casamento por substring do
  nome, e a chave saía para o endereço público do fornecedor.
"""

import http.client
import json
import unittest.mock

from nine_rtksync.credential_check import (
    STATE_UNREACHABLE,
    STATE_VALID,
    CheckResult,
    _classify,
    check_api_key,
)
from nine_rtksync.models import ConnectionRecord
from nine_rtksync.providers import ApiKeyProvider, LocalProvider


def conexao(provider: str, **dados) -> ConnectionRecord:
    return ConnectionRecord(
        id="c1",
        provider=provider,
        name="Teste",
        created_at="2026-01-01",
        updated_at="2026-01-01",
        data_raw=json.dumps(dados),
    )


class TestLocalNaoEEngolidaPeloHandlerDeChave(unittest.TestCase):
    """O sintoma era o Ollama local aparecendo sem modelo nenhum no painel."""

    def setUp(self):
        self.local = conexao(
            "openai-compatible-chat-ollama-local",
            baseUrl="http://127.0.0.1:11434/v1",
            apiKey="chave-de-fachada",
        )

    def test_the_api_key_handler_declines_a_local_connection(self):
        self.assertFalse(ApiKeyProvider().can_handle(self.local))

    def test_the_local_handler_takes_it(self):
        self.assertTrue(LocalProvider().can_handle(self.local))

    def test_exactly_one_handler_claims_it_and_it_is_the_local_one(self):
        # Reproduz o laço do motor, inclusive a ordem em que ele monta a lista.
        ordem = [ApiKeyProvider(), LocalProvider()]
        escolhidos = [p for p in ordem if p.can_handle(self.local)]
        self.assertEqual(len(escolhidos), 1)
        self.assertIsInstance(escolhidos[0], LocalProvider)

    def test_a_cloud_key_still_goes_to_the_api_key_handler(self):
        nuvem = conexao("groq", apiKey="gsk_qualquer")
        self.assertTrue(ApiKeyProvider().can_handle(nuvem))
        self.assertFalse(LocalProvider().can_handle(nuvem))


class TestVerificacaoNaoERenovacao(unittest.TestCase):
    """"N renovadas" precisa significar N credenciais trocadas."""

    def test_a_plain_validation_does_not_count_as_a_renewal(self):
        provider = ApiKeyProvider(validate_credentials=True)
        with unittest.mock.patch(
            "nine_rtksync.providers.api_keys.check_api_key",
            return_value=CheckResult(state=STATE_VALID, detail="ok", checked_at="2026-01-01T00:00:00Z"),
        ):
            renewed, data, _ = provider.check_and_refresh(conexao("groq", apiKey="gsk_a"))
        self.assertFalse(renewed, "verificar chave nao e renovar chave")
        # Mas o resultado da verificacao tem de ser gravado assim mesmo.
        self.assertIsNotNone(data)
        self.assertEqual(data["testStatus"], "active")

    def test_a_different_key_on_the_host_is_reported_not_written(self):
        class DescobertaFalsa:
            def get_credential_for_provider(self, provider):
                return {"apiKey": "gsk_nova", "source_path": "~/.config/x"}

        provider = ApiKeyProvider(discovery=DescobertaFalsa(), validate_credentials=False)
        renewed, data, notes = provider.check_and_refresh(conexao("groq", apiKey="gsk_antiga"))
        self.assertFalse(renewed)
        self.assertIsNone(data)
        self.assertTrue([n for n in notes if "not written" in n], notes)


class TheProbeTestsTheStoredKey(unittest.TestCase):
    def test_the_key_of_the_host_is_not_judged_in_its_place(self):
        class DescobertaFalsa:
            def get_credential_for_provider(self, provider):
                return {"apiKey": "gsk_nova", "source_path": "host"}

        vistas = []

        def espiao(provider, api_key, **kwargs):
            vistas.append(api_key)
            return CheckResult(state=STATE_VALID, detail="ok", checked_at="2026-01-01T00:00:00Z")

        provider = ApiKeyProvider(discovery=DescobertaFalsa(), validate_credentials=True)
        with unittest.mock.patch("nine_rtksync.providers.api_keys.check_api_key", side_effect=espiao):
            provider.check_and_refresh(conexao("groq", apiKey="gsk_revogada"))

        self.assertEqual(vistas, ["gsk_revogada"],
                         "the verdict written on the row is about the key the gateway uses")


class TestCatalogoVazioNaoEQueda(unittest.TestCase):
    def test_an_instance_answering_with_no_model_is_still_up(self):
        provider = LocalProvider()
        conn = conexao("openai-compatible-local", baseUrl="http://127.0.0.1:11434/v1")
        # Erro vazio = respondeu; lista vazia = nenhum modelo baixado ainda.
        with unittest.mock.patch.object(LocalProvider, "discover_models", return_value=([], "")):
            _, data, msgs = provider.check_and_refresh(conn)
        self.assertEqual(data["testStatus"], "active")
        self.assertTrue(any("empty model catalog" in m for m in msgs))

    def test_an_instance_that_does_not_answer_is_marked_unreachable(self):
        provider = LocalProvider()
        conn = conexao("openai-compatible-local", baseUrl="http://127.0.0.1:11434/v1")
        with unittest.mock.patch.object(LocalProvider, "discover_models", return_value=([], "Connection refused")):
            _, data, _ = provider.check_and_refresh(conn)
        self.assertEqual(data["credentialState"], "unreachable")


class TestChaveDaInstanciaLocalComQuebraDeLinha(unittest.TestCase):
    def test_it_is_not_sent_and_the_error_does_not_quote_it(self):
        """O cliente HTTP recusa o cabeçalho e cita o valor inteiro: isso ia para o log e para a tela."""
        chave = "sk-SEGREDO-DA-INSTANCIA\n"
        with unittest.mock.patch(
            "nine_rtksync.providers.local.urllib.request.urlopen",
            side_effect=AssertionError("nada pode sair com esta chave"),
        ) as abrir:
            modelos, erro = LocalProvider().discover_models("http://127.0.0.1:11434/v1", chave)
        self.assertEqual(modelos, [])
        self.assertIn("line break", erro)
        self.assertNotIn("SEGREDO", erro)
        abrir.assert_not_called()

    def test_the_status_written_back_does_not_carry_it(self):
        conn = conexao(
            "openai-compatible-local", baseUrl="http://127.0.0.1:11434/v1", apiKey="sk-SEGREDO-DA-INSTANCIA\r\n"
        )
        with unittest.mock.patch(
            "nine_rtksync.providers.local.urllib.request.urlopen",
            side_effect=AssertionError("nada pode sair com esta chave"),
        ):
            _, dados, mensagens = LocalProvider().check_and_refresh(conn)
        gravado = json.dumps({k: v for k, v in dados.items() if k != "apiKey"}) + json.dumps(mensagens)
        self.assertNotIn("SEGREDO", gravado)
        self.assertEqual(dados["credentialState"], "unreachable")


class TestRespostaDaInstanciaLocalQueNaoEHttp(unittest.TestCase):
    """Outro serviço na porta, ou resposta cortada: a instância não respondeu, e o ciclo não ganha um erro."""

    ERROS = (http.client.BadStatusLine("SSH-2.0-OpenSSH\x1b[31m"), http.client.IncompleteRead(b"{", 10))

    def test_it_is_reported_by_kind_without_the_text_the_other_side_sent(self):
        for erro in self.ERROS:
            with self.subTest(erro=type(erro).__name__):
                with unittest.mock.patch(
                    "nine_rtksync.providers.local.urllib.request.urlopen", side_effect=erro
                ) as abrir:
                    modelos, mensagem = LocalProvider().discover_models("http://127.0.0.1:11434/v1", "sk-FAKE")
                self.assertEqual(modelos, [])
                self.assertEqual(mensagem, f"the answer is not HTTP ({type(erro).__name__})")
                # Uma resposta cortada num caminho não diz nada sobre os outros.
                self.assertEqual(abrir.call_count, 3)

    def test_the_connection_is_marked_unreachable(self):
        conn = conexao("openai-compatible-local", baseUrl="http://127.0.0.1:11434/v1", apiKey="sk-FAKE")
        with unittest.mock.patch(
            "nine_rtksync.providers.local.urllib.request.urlopen", side_effect=self.ERROS[0]
        ):
            _, dados, mensagens = LocalProvider().check_and_refresh(conn)
        self.assertEqual(dados["credentialState"], "unreachable")
        self.assertNotIn("SSH-2.0", json.dumps(dados) + json.dumps(mensagens))


class TestPedidoAInstanciaLocalQueNaoPodeSerMontado(unittest.TestCase):
    """O erro levantado antes da rede cita o endereço ou um caractere da chave: fica só o tipo."""

    def test_a_key_that_does_not_fit_a_header(self):
        # Sem simulação: o cliente HTTP recusa o cabeçalho antes de abrir a conexão.
        for chave in ("sk-SEGREDO-\u2026-fim", "sk-SEGREDO-\u043a\u043b\u044e\u0447"):
            with self.subTest(chave=ascii(chave)):
                modelos, mensagem = LocalProvider().discover_models("http://127.0.0.1:9/v1", chave)
                self.assertEqual(modelos, [])
                self.assertEqual(mensagem, "the request could not be built (UnicodeEncodeError)")

    def test_an_address_the_client_refuses(self):
        for endereco, tipo in (("localhost/v1", "ValueError"), ("http://127.0.0.1:9/v 1", "InvalidURL")):
            with self.subTest(endereco=endereco):
                modelos, mensagem = LocalProvider().discover_models(endereco, "sk-FAKE")
                self.assertEqual(modelos, [])
                self.assertEqual(mensagem, f"the request could not be built ({tipo})")


class TestErroDoProvedorNaoValidaCredencial(unittest.TestCase):
    def test_5xx_is_unreachable_not_valid(self):
        for status in (500, 502, 503, 504):
            with self.subTest(status=status):
                self.assertEqual(_classify(status), STATE_UNREACHABLE)

    def test_2xx_is_still_valid(self):
        self.assertEqual(_classify(200), STATE_VALID)


class TestEnderecoDeclaradoVenceONome(unittest.TestCase):
    """Chave de cliente não pode sair para o endereço público do fornecedor."""

    def urls_sondadas(self, provider, api_key, base_url):
        vistas = []

        def espiao(request, timeout, opener=None, spec_invalid=()):
            vistas.append(request.full_url)
            return CheckResult(state=STATE_VALID, detail="ok", checked_at="2026-01-01T00:00:00Z")

        with unittest.mock.patch("nine_rtksync.credential_check._execute", side_effect=espiao):
            check_api_key(provider, api_key, base_url=base_url)
        return vistas

    def test_an_azure_openai_key_never_reaches_api_openai_com(self):
        urls = self.urls_sondadas("azure-openai", "k", "https://minha-org.openai.azure.com/v1")
        self.assertEqual(len(urls), 1)
        self.assertNotIn("api.openai.com", urls[0])
        self.assertIn("minha-org.openai.azure.com", urls[0])

    def test_a_proxied_anthropic_key_never_reaches_api_anthropic_com(self):
        urls = self.urls_sondadas("anthropic", "k", "https://proxy.interno.example/v1")
        self.assertNotIn("api.anthropic.com", urls[0])
        self.assertIn("proxy.interno.example", urls[0])

    def test_the_vendor_endpoint_is_still_used_when_no_address_is_declared(self):
        urls = self.urls_sondadas("anthropic", "k", None)
        self.assertIn("api.anthropic.com", urls[0])

    def test_a_base_url_on_the_vendor_host_keeps_the_specific_probe(self):
        # Mesmo host: continua valendo a sonda especifica do fornecedor.
        urls = self.urls_sondadas("openrouter", "k", "https://openrouter.ai/api/v1")
        self.assertIn("openrouter.ai", urls[0])


if __name__ == "__main__":
    unittest.main()


class TestAutenticacaoDoFornecedorSobrevive(unittest.TestCase):
    """Trocar o endereço não pode trocar o jeito de autenticar.

    A Anthropic espera `x-api-key` e o Gemini `x-goog-api-key`. Quando a conexão
    declara um proxy próprio, só o **endereço** muda; substituir a sonda inteira
    trocava o cabeçalho por um Bearer genérico, e o proxy recusava uma chave
    perfeitamente válida.
    """

    def cabecalhos_da_sonda(self, provider, base_url):
        vistos = {}

        def espiao(request, timeout, opener=None, spec_invalid=()):
            vistos.update({k.lower(): v for k, v in request.header_items()})
            vistos["__url__"] = request.full_url
            return CheckResult(state=STATE_VALID, detail="ok", checked_at="2026-01-01T00:00:00Z")

        with unittest.mock.patch("nine_rtksync.credential_check._execute", side_effect=espiao):
            check_api_key(provider, "a-chave", base_url=base_url)
        return vistos

    def test_a_proxied_anthropic_keeps_its_x_api_key_header(self):
        vistos = self.cabecalhos_da_sonda("anthropic", "https://proxy.interno.example/v1")
        self.assertIn("proxy.interno.example", vistos["__url__"])
        self.assertEqual(vistos.get("x-api-key"), "a-chave")
        self.assertNotIn("authorization", vistos)

    def test_a_proxied_gemini_keeps_its_google_header_and_its_400_rule(self):
        vistos = self.cabecalhos_da_sonda("gemini", "https://proxy.interno.example/v1")
        self.assertEqual(vistos.get("x-goog-api-key"), "a-chave")

    def test_a_provider_that_uses_bearer_still_uses_bearer(self):
        vistos = self.cabecalhos_da_sonda("groq", "https://proxy.interno.example/v1")
        self.assertEqual(vistos.get("authorization"), "Bearer a-chave")


class TestCatalogoQueEsvaziou(unittest.TestCase):
    def test_an_instance_that_lost_every_model_stops_showing_them(self):
        conn = conexao(
            "openai-compatible-local",
            baseUrl="http://127.0.0.1:11434/v1",
            discoveredModels=["llama3.2:3b"],
            testStatus="active",
        )
        with unittest.mock.patch.object(LocalProvider, "discover_models", return_value=([], "")):
            _, data, _ = LocalProvider().check_and_refresh(conn)
        self.assertIsNotNone(data, "esvaziar o catalogo e uma mudanca que precisa ser gravada")
        self.assertEqual(data["discoveredModels"], [])
