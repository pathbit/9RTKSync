"""Com acesso federado em `https://`, o pedido feito ao host público conta como seguro.

É isso que põe `Secure` no cookie de sessão quando não há proxy reverso
anunciando HTTPS. Só para o pedido endereçado ao host da `base_url`: quem entra
pela porta publicada em HTTP puro (o caminho de volta quando o provedor de
identidade está fora) precisa de um cookie que o navegador devolva. A regra é a mesma linha de `web.py` nos três irmãos, mas a
configuração do acesso federado não tem o mesmo tipo em todos: aqui é um
dicionário (ou `None`, desligado), no LiteLlmRTKSync é um objeto. A linha lia só
o dicionário; com o objeto ela levantava, o `except` engolia e o cookie saía
sem `Secure`.
"""

import unittest
from types import SimpleNamespace

from nine_rtksync import web


def handler(configuration, host: str = ""):
    """Um manipulador sem requisição: só o cabeçalho Host (quando dado) e a configuração."""
    h = web.DashboardHandler.__new__(web.DashboardHandler)
    h.headers = {"Host": host} if host else {}
    h.settings = None
    h._sso_config_cache = configuration
    return h


class TestSecureConnectionViaSso(unittest.TestCase):
    def test_a_request_to_the_public_host_of_an_https_base_url_is_secure(self):
        config = {"base_url": "https://painel.exemplo"}
        for host in ("painel.exemplo", "painel.exemplo:443", "PAINEL.Exemplo"):
            with self.subTest(host=host):
                self.assertTrue(handler(config, host).is_secure_connection())

    def test_a_request_to_another_host_keeps_a_cookie_the_browser_sends_back(self):
        """A porta publicada em HTTP puro é o caminho de volta: `Secure` ali tiraria a sessão."""
        config = {"base_url": "https://painel.exemplo"}
        for host in ("192.0.2.10:9091", "localhost:9091", "outro.exemplo", "painel.exemplo.outro", ""):
            with self.subTest(host=host):
                self.assertFalse(handler(config, host).is_secure_connection())

    def test_the_published_port_under_the_public_name_is_not_the_public_address(self):
        """O mesmo nome com a porta publicada é HTTP puro: é o caminho de volta mais comum."""
        config = {"base_url": "https://painel.exemplo"}
        for host in ("painel.exemplo:9091", "PAINEL.exemplo:9091", "painel.exemplo:80", "painel.exemplo:porta"):
            with self.subTest(host=host):
                self.assertFalse(handler(config, host).is_secure_connection())

    def test_a_public_address_with_its_own_port_is_matched_with_that_port(self):
        config = {"base_url": "https://painel.exemplo:8443"}
        self.assertTrue(handler(config, "painel.exemplo:8443").is_secure_connection())
        for host in ("painel.exemplo", "painel.exemplo:443", "painel.exemplo:9091"):
            with self.subTest(host=host):
                self.assertFalse(handler(config, host).is_secure_connection())

    def test_a_plain_http_base_url_does_not(self):
        self.assertFalse(handler({"base_url": "http://painel.exemplo"}, "painel.exemplo").is_secure_connection())

    def test_without_single_sign_on_it_does_not(self):
        self.assertFalse(handler(None, "painel.exemplo").is_secure_connection())

    def test_a_configuration_that_is_an_object_counts_too(self):
        # O caso que a linha passou a cobrir. Neste irmão a configuração é um
        # dicionário, e os testes acima passavam também com a linha antiga.
        secure = SimpleNamespace(base_url="https://painel.exemplo")
        self.assertTrue(handler(secure, "painel.exemplo").is_secure_connection())
        self.assertFalse(handler(secure, "192.0.2.10:9091").is_secure_connection())
        insecure = SimpleNamespace(base_url="http://painel.exemplo")
        self.assertFalse(handler(insecure, "painel.exemplo").is_secure_connection())

    def test_a_reverse_proxy_header_still_counts(self):
        h = handler(None)
        h.headers = {"X-Forwarded-Proto": "https"}
        self.assertTrue(h.is_secure_connection())


if __name__ == "__main__":
    unittest.main()
