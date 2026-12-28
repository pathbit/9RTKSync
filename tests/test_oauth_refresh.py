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

    def __init__(self, test_case, status=200, body=None):
        requests_seen = self.requests_seen = []
        own = json.dumps(body).encode("utf-8")
        foreign_db = json.dumps({"access_token": "token-de-outro-endereco", "expires_in": 3600}).encode("utf-8")

        class FakeProxyHandler(BaseHTTPRequestHandler):
            def respond(self):
                requests_seen.append(self.path)
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                code, data = (200, foreign_db) if self.path == "/outro" else (status, own)
                self.send_response(code)
                if 300 <= code < 400:
                    self.send_header("Location", "/outro")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = respond

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeProxyHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        test_case.addCleanup(server.server_close)
        test_case.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_address[1]}/token"


def connection(provider, **data):
    base = {"refreshToken": "ref-antigo", "accessToken": "acesso-antigo", "clientId": "id-fake",
            "clientSecret": "segredo-fake", "expiresAt": "2020-01-01T00:00:00.000Z"}
    return ConnectionRecord(id="1", provider=provider, name="Fake", created_at="", updated_at="",
                            data_raw=json.dumps({**base, **data}))


class Refreshes(unittest.TestCase):
    def refresh(self, endpoint):
        """(renovou, dados) de cada provedor contra o mesmo endpoint, com o padrão de validade dele."""
        with unittest.mock.patch.object(GoogleProvider, "OAUTH_TOKEN_URL", endpoint.url):
            yield 3599, GoogleProvider(credential_paths=[]).check_and_refresh(connection("antigravity"))[:2]
        yield 3600, GenericOAuthProvider().check_and_refresh(connection("outro", tokenUrl=endpoint.url))[:2]

    def test_a_redirect_is_not_followed_and_nothing_is_written(self):
        for status in (301, 302, 303, 307):
            endpoint = Endpoint(self, status=status, body={})
            for _, (renewed, data) in self.refresh(endpoint):
                with self.subTest(status=status):
                    self.assertFalse(renewed)
                    self.assertIsNone(data)
            self.assertNotIn("/outro", endpoint.requests_seen)

    def test_an_unusable_expires_in_does_not_lose_the_new_tokens(self):
        for value in ("abc", None, "", -5, 0, True, 1e30, [3600]):
            endpoint = Endpoint(self, body={"access_token": "acesso-novo", "refresh_token": "ref-novo",
                                             "expires_in": value})
            before_check = int(time.time() * 1000)
            for default, (renewed, data) in self.refresh(endpoint):
                with self.subTest(expires_in=value, default=default):
                    self.assertTrue(renewed)
                    self.assertEqual(data["accessToken"], "acesso-novo")
                    self.assertEqual(data["refreshToken"], "ref-novo")
                    self.assertAlmostEqual(to_epoch_ms(data["expiresAt"]), before_check + default * 1000, delta=5000)

    def test_expires_in_sent_as_text_is_used(self):
        endpoint = Endpoint(self, body={"access_token": "acesso-novo", "expires_in": "7200"})
        before_check = int(time.time() * 1000)
        for _, (renewed, data) in self.refresh(endpoint):
            self.assertTrue(renewed)
            self.assertAlmostEqual(to_epoch_ms(data["expiresAt"]), before_check + 7200000, delta=5000)

    def test_an_answer_without_a_usable_access_token_writes_nothing(self):
        for body in ({"expires_in": 3600}, {"access_token": None}, {"access_token": "   "},
                      {"access_token": 7}, ["access_token"]):
            endpoint = Endpoint(self, body=body)
            for _, (renewed, data) in self.refresh(endpoint):
                with self.subTest(body=body):
                    self.assertFalse(renewed)
                    self.assertIsNone(data)


if __name__ == "__main__":
    unittest.main()
