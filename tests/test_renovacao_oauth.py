"""A renovação OAuth não segue redirecionamento e não confia no formato da resposta."""

import json
import threading
import time
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from nine_rtksync.models import ConnectionRecord, to_epoch_ms
from nine_rtksync.providers.google import GoogleProvider
from nine_rtksync.providers.oauth import GenericOAuthProvider


class Endpoint:
    """Endpoint de token em loopback: `/token` responde o que o teste mandar, `/outro` um token."""

    def __init__(self, caso, status=200, corpo=None):
        pedidos = self.pedidos = []
        proprio = json.dumps(corpo).encode("utf-8")
        alheio = json.dumps({"access_token": "token-de-outro-endereco", "expires_in": 3600}).encode("utf-8")

        class Tratador(BaseHTTPRequestHandler):
            def responde(self):
                pedidos.append(self.path)
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                codigo, dados = (200, alheio) if self.path == "/outro" else (status, proprio)
                self.send_response(codigo)
                if 300 <= codigo < 400:
                    self.send_header("Location", "/outro")
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)

            do_GET = do_POST = responde

            def log_message(self, *_):
                pass

        servidor = ThreadingHTTPServer(("127.0.0.1", 0), Tratador)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        caso.addCleanup(servidor.server_close)
        caso.addCleanup(servidor.shutdown)
        self.url = f"http://127.0.0.1:{servidor.server_address[1]}/token"


def conexao(provider, **data):
    base = {"refreshToken": "ref-antigo", "accessToken": "acesso-antigo", "clientId": "id-fake",
            "clientSecret": "segredo-fake", "expiresAt": "2020-01-01T00:00:00.000Z"}
    return ConnectionRecord(id="1", provider=provider, name="Fake", created_at="", updated_at="",
                            data_raw=json.dumps({**base, **data}))


class Renovacoes(unittest.TestCase):
    def renova(self, endpoint):
        """(renovou, dados) de cada provedor contra o mesmo endpoint, com o padrão de validade dele."""
        with unittest.mock.patch.object(GoogleProvider, "OAUTH_TOKEN_URL", endpoint.url):
            yield 3599, GoogleProvider(credential_paths=[]).check_and_refresh(conexao("antigravity"))[:2]
        yield 3600, GenericOAuthProvider().check_and_refresh(conexao("outro", tokenUrl=endpoint.url))[:2]

    def test_a_redirect_is_not_followed_and_nothing_is_written(self):
        for status in (301, 302, 303, 307):
            endpoint = Endpoint(self, status=status, corpo={})
            for _, (renovou, dados) in self.renova(endpoint):
                with self.subTest(status=status):
                    self.assertFalse(renovou)
                    self.assertIsNone(dados)
            self.assertNotIn("/outro", endpoint.pedidos)

    def test_an_unusable_expires_in_does_not_lose_the_new_tokens(self):
        for valor in ("abc", None, "", -5, 0, True, 1e30, [3600]):
            endpoint = Endpoint(self, corpo={"access_token": "acesso-novo", "refresh_token": "ref-novo",
                                             "expires_in": valor})
            antes = int(time.time() * 1000)
            for padrao, (renovou, dados) in self.renova(endpoint):
                with self.subTest(expires_in=valor, padrao=padrao):
                    self.assertTrue(renovou)
                    self.assertEqual(dados["accessToken"], "acesso-novo")
                    self.assertEqual(dados["refreshToken"], "ref-novo")
                    self.assertAlmostEqual(to_epoch_ms(dados["expiresAt"]), antes + padrao * 1000, delta=5000)

    def test_expires_in_sent_as_text_is_used(self):
        endpoint = Endpoint(self, corpo={"access_token": "acesso-novo", "expires_in": "7200"})
        antes = int(time.time() * 1000)
        for _, (renovou, dados) in self.renova(endpoint):
            self.assertTrue(renovou)
            self.assertAlmostEqual(to_epoch_ms(dados["expiresAt"]), antes + 7200000, delta=5000)

    def test_an_answer_without_a_usable_access_token_writes_nothing(self):
        for corpo in ({"expires_in": 3600}, {"access_token": None}, {"access_token": "   "},
                      {"access_token": 7}, ["access_token"]):
            endpoint = Endpoint(self, corpo=corpo)
            for _, (renovou, dados) in self.renova(endpoint):
                with self.subTest(corpo=corpo):
                    self.assertFalse(renovou)
                    self.assertIsNone(dados)


if __name__ == "__main__":
    unittest.main()
