"""O caminho feliz do SSO não prova nada. Estes testes exercitam o caminho ruim.

Um fluxo federado é uma sequência de conferências, e cada conferência que falta
é uma porta. Testar só a entrada bem-sucedida mede se a porta abre — não mede se
ela fecha, que é a única coisa que importa aqui.

O que cada bloco cobre:

- `EnderecoPublicoDoPainel`  o endereço de retorno nasce da configuração, e não
  do cabeçalho `Host`, que quem chama escolhe;
- `ListaDePermissao`         lista vazia nunca significa "todo mundo";
- `Descoberta`               o emissor do documento tem de ser o configurado;
- `CargaDoIdToken`           `iss`, `aud`, `azp`, `exp`, `iat` e `nonce`, um a um;
- `CookieDeEstado`           assinatura trocada, prazo vencido e a troca entre o
  cookie de estado e o de sessão;
- `VoltaDoProvedor`          o fluxo inteiro contra um provedor falso, com uma
  falha diferente por teste;
- `PainelDeVerdade`          um painel de pé e um provedor de identidade de pé,
  com `code` reapresentado, `state` trocado e cabeçalho `Host` hostil;
- `PendentesDoSaml`          o conjunto que dá sentido ao `InResponseTo` e o
  cache que impede a mesma asserção de valer duas vezes;
- `EnderecosDoSaml`          tudo o que o IdP recebe sai de `sso.base_url`, e
  nunca do cabeçalho `Host`.
"""

import base64
import http.client
import json
import os
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.parse
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from nine_rtksync import protection, session, sso
from nine_rtksync.config import Settings
from nine_rtksync.web import start_web_server

CLIENT_ID = "cliente-do-painel"
CLIENT_SECRET = "segredo-de-teste-que-nunca-sai-daqui"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def build_id_token(payload: dict) -> str:
    """Um JWT com assinatura de enfeite.

    A assinatura NÃO é verificada aqui nem em produção: o token chega pelo canal
    direto com o `token_endpoint`, sobre TLS e com o cliente autenticado, que é o
    caso dispensado pela OIDC Core 3.1.3.7. Por isso o teste pode montar o token
    à mão sem mentir sobre o que o código faz.
    """
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode("utf-8"))
    body = _b64url(json.dumps(payload).encode("utf-8"))
    return f"{header}.{body}.assinatura-de-enfeite"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def allowed(email: str, domains=(), emails=()) -> bool:
    """A lista de autorizados do núcleo, no formato curto que estes testes usam."""
    return sso.email_allowed(
        email, sso.SSOConfig(domains=tuple(domains), emails=tuple(emails))
    )


# --------------------------------------------------------------------------
# Configuração e listas
# --------------------------------------------------------------------------


class DashboardPublicUrl(unittest.TestCase):
    """Derivar o endereço de retorno do `Host` é a definição de redirecionamento aberto."""

    def test_accepts_https_origin_without_path(self):
        self.assertTrue(sso.valid_base_url("https://painel.exemplo.com"))
        self.assertTrue(sso.valid_base_url("https://painel.exemplo.com/"))
        self.assertTrue(sso.valid_base_url("https://painel.exemplo.com:8443"))

    def test_refuses_path_query_and_fragment(self):
        """Um caminho aqui vira um endereço de retorno que o provedor não reconhece."""
        for garbage in (
            "https://painel.exemplo.com/sub",
            "https://painel.exemplo.com/?x=1",
            "https://painel.exemplo.com/#a",
        ):
            self.assertFalse(sso.valid_base_url(garbage), garbage)

    def test_http_so_no_loopback(self):
        self.assertTrue(sso.valid_base_url("http://127.0.0.1:9091"))
        self.assertTrue(sso.valid_base_url("http://localhost:9091"))
        self.assertFalse(sso.valid_base_url("http://painel.exemplo.com"))

    def test_refuses_odd_scheme(self):
        self.assertFalse(sso.valid_base_url("javascript:alert(1)"))
        self.assertFalse(sso.valid_base_url(""))

    def test_callback_url_comes_from_configuration(self):
        config = {"base_url": "https://painel.exemplo.com"}
        self.assertEqual(
            sso.redirect_uri(config), "https://painel.exemplo.com/sso/oidc/callback"
        )


class Allowlist(unittest.TestCase):
    def test_empty_list_lets_no_one_in(self):
        """Sem filtro, "entrar com o provedor X" significa que toda conta X entra."""
        self.assertFalse(allowed("qualquer@gmail.com", [], []))

    def test_authorized_domain(self):
        self.assertTrue(allowed("chefe@empresa.com", ["empresa.com"], []))
        self.assertFalse(allowed("chefe@outra.com", ["empresa.com"], []))

    def test_exact_email(self):
        self.assertTrue(allowed("chefe@empresa.com", [], ["chefe@empresa.com"]))
        self.assertFalse(allowed("outro@empresa.com", [], ["chefe@empresa.com"]))

    def test_a_lookalike_domain_fails(self):
        """`empresa.com.br` não é `empresa.com`, e `naoempresa.com` também não."""
        self.assertFalse(allowed("a@empresa.com.br", ["empresa.com"], []))
        self.assertFalse(allowed("a@naoempresa.com", ["empresa.com"], []))

    def test_without_at_sign_is_not_an_email(self):
        self.assertFalse(allowed("empresa.com", ["empresa.com"], []))

    def test_config_refuses_to_enable_without_allowlist(self):
        fields = {
            "base_url": "https://painel.exemplo.com",
            "issuer": "https://accounts.exemplo.com",
            "client_id": CLIENT_ID,
            "allowed_domains": "",
            "allowed_emails": "",
        }
        self.assertIn("sso.need_allowlist", sso.config_problems(fields, True))

    def test_config_refuses_to_enable_without_secret(self):
        fields = {
            "base_url": "https://painel.exemplo.com",
            "issuer": "https://accounts.exemplo.com",
            "client_id": CLIENT_ID,
            "allowed_domains": "empresa.com",
            "allowed_emails": "",
        }
        self.assertEqual(sso.config_problems(fields, True), ())
        self.assertIn("sso.need_secret", sso.config_problems(fields, False))


class Discovery(unittest.TestCase):
    """O provedor de mentira entra no lugar da ÚNICA saída de rede do módulo.

    Trocar `sso._pedir` -- e não passar um transporte por argumento -- é o que
    exercita o mesmo caminho que roda em produção: quem chama a descoberta no
    painel não escolhe transporte nenhum.
    """

    def setUp(self):
        sso.clear_discovery_cache()
        self.real_request = sso._http_request
        self.call_log = []

    def tearDown(self):
        sso._http_request = self.real_request
        sso.clear_discovery_cache()

    def _discovery_document(self, **swap):
        base = {
            "issuer": "https://accounts.exemplo.com",
            "authorization_endpoint": "https://accounts.exemplo.com/auth",
            "token_endpoint": "https://accounts.exemplo.com/token",
            "userinfo_endpoint": "https://accounts.exemplo.com/userinfo",
        }
        base.update(swap)
        return base

    def _reply_once(self, response):
        """Instala o provedor falso. `resposta` pode ser um documento ou um erro."""
        def fake(url, data=None, headers=None, timeout=None):
            self.call_log.append(url)
            if isinstance(response, Exception):
                raise response
            return response

        sso._http_request = fake

    def test_issuer_other_than_configured_is_refused(self):
        """É a defesa contra a confusão entre provedores: um só emissor legítimo."""
        self._reply_once(self._discovery_document(issuer="https://outro.exemplo.com"))
        self.assertIsNone(sso.try_discover("https://accounts.exemplo.com"))

    def test_http_endpoint_is_refused(self):
        self._reply_once(self._discovery_document(token_endpoint="http://accounts.exemplo.com/token"))
        self.assertIsNone(sso.try_discover("https://accounts.exemplo.com"))

    def test_good_document_passes_and_is_cached(self):
        doc = self._discovery_document()
        self._reply_once(doc)
        self.assertEqual(sso.try_discover("https://accounts.exemplo.com"), doc)
        self.assertEqual(sso.try_discover("https://accounts.exemplo.com"), doc)
        self.assertEqual(len(self.call_log), 1, "a descoberta tem de ser memorizada")

    def test_failure_is_cached_too(self):
        """Sem isto, um provedor fora do ar faria cada tela de login esperar 5s."""
        self._reply_once(OSError("provedor fora do ar"))
        self.assertIsNone(sso.try_discover("https://accounts.exemplo.com"))
        self.assertIsNone(sso.try_discover("https://accounts.exemplo.com"))
        self.assertEqual(len(self.call_log), 1)


class PkceChallenge(unittest.TestCase):
    def test_s256_matches_the_spec_example(self):
        """Vetor do apêndice B da RFC 7636: se o cálculo mudar, o provedor recusa."""
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        self.assertEqual(
            sso.challenge_for(verifier), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
        )

    def test_challenge_has_no_padding(self):
        self.assertNotIn("=", sso.challenge_for(sso.new_verifier()))


# --------------------------------------------------------------------------
# A carga do id_token, campo a campo
# --------------------------------------------------------------------------


class IdTokenPayload(unittest.TestCase):
    ISSUER = "https://accounts.exemplo.com"
    NONCE = "nonce-desta-ida"

    def payload(self, **swap):
        now = 1_700_000_000
        base = {
            "iss": self.ISSUER,
            "aud": CLIENT_ID,
            "exp": now + 600,
            "iat": now,
            "nonce": self.NONCE,
            "sub": "conta-123",
        }
        base.update(swap)
        return base

    def check_call(self, payload, now=1_700_000_000):
        """Devolve o motivo da recusa, ou "" quando a carga passa inteira."""
        config = sso.SSOConfig(issuer=self.ISSUER, client_id=CLIENT_ID)
        try:
            sso.verify_id_token(payload, config, self.NONCE, now=now)
        except sso.SSOFailure as error:
            return error.detail
        return ""

    def test_good_payload_passes(self):
        self.assertEqual(self.check_call(self.payload()), "")

    def test_different_issuer(self):
        self.assertIn("iss", self.check_call(self.payload(iss="https://impostor.exemplo.com")))

    def test_audience_of_another_client(self):
        """Um token legítimo emitido para OUTRO serviço não vale aqui."""
        self.assertIn("aud", self.check_call(self.payload(aud="outro-cliente")))

    def test_audience_list_including_our_client_passes(self):
        payload = self.payload(aud=[CLIENT_ID, "outro"], azp=CLIENT_ID)
        self.assertEqual(self.check_call(payload), "")

    def test_many_audiences_without_our_azp_are_refused(self):
        payload = self.payload(aud=[CLIENT_ID, "outro"], azp="outro")
        self.assertIn("azp", self.check_call(payload))

    def test_expired_token(self):
        self.assertIn("expirado", self.check_call(self.payload(), now=1_700_000_601))

    def test_issued_outside_clock_skew(self):
        """Relógio do container fora de hora tem de dizer isso, e não 'senha errada'."""
        problem = self.check_call(self.payload(iat=1_700_000_000 - 3600))
        self.assertIn("relógio", problem)

    def test_nonce_differs_from_cookie(self):
        self.assertIn("nonce", self.check_call(self.payload(nonce="nonce-de-outra-ida")))

    def test_without_exp_fails(self):
        payload = self.payload()
        del payload["exp"]
        self.assertIn("exp", self.check_call(payload))

    def test_unreadable_payload(self):
        """Corpo que não é um JWT não vira `None` silencioso: vira recusa."""
        for garbage in ("isto-nao-e-um-jwt", "a.b.c"):
            with self.assertRaises(sso.SSOFailure):
                sso.decode_payload(garbage)


# --------------------------------------------------------------------------
# O cookie de ida e volta
# --------------------------------------------------------------------------


class StateCookie(unittest.TestCase):
    def test_what_was_stored_comes_back_whole(self):
        value = session.issue_sso_state("st", "no", "ve")
        self.assertEqual(
            session.read_sso_state(value),
            {"state": "st", "nonce": "no", "verifier": "ve"},
        )

    def test_tampered_signature_fails(self):
        value = session.issue_sso_state("st", "no", "ve")
        body, _, _signature = value.rpartition(".")
        self.assertIsNone(session.read_sso_state(f"{body}.{'0' * 64}"))

    def test_tampered_payload_fails(self):
        other = base64.urlsafe_b64encode(b"outro|no|ve|99999999999").decode("ascii")
        value = session.issue_sso_state("st", "no", "ve")
        self.assertIsNone(session.read_sso_state(f"{other}.{value.rsplit('.', 1)[1]}"))

    def test_expired_deadline_fails(self):
        now = time.time()
        value = session.issue_sso_state("st", "no", "ve", now=now)
        self.assertIsNone(
            session.read_sso_state(
                value, now=now + session.STATE_TTL_SECONDS + 1
            )
        )

    def test_one_cookie_cannot_stand_in_for_another(self):
        """Sem separar os domínios da assinatura, um estado forjado viraria sessão."""
        state = session.issue_sso_state("st", "no", "ve")
        self.assertIsNone(session.session_user(state))
        valid_session = session.issue_session("admin")
        self.assertIsNone(session.read_sso_state(valid_session))

    def test_state_cookie_is_not_strict(self):
        """`Strict` não é enviado na volta do provedor: o login falharia em silêncio."""
        header = session.set_state_cookie_header("x")
        self.assertIn("SameSite=Lax", header)
        self.assertIn("Path=/sso/", header)
        self.assertIn("HttpOnly", header)

    def test_clearing_repeats_the_path(self):
        """Sem o mesmo `Path`, o navegador guarda o cookie que julgamos consumido."""
        self.assertIn("Path=/sso/", session.clear_state_cookie_header())
        self.assertIn("Max-Age=0", session.clear_state_cookie_header())


# --------------------------------------------------------------------------
# O fluxo inteiro contra um provedor falso
# --------------------------------------------------------------------------


class ProviderReturn(unittest.TestCase):
    ISSUER = "https://accounts.exemplo.com"

    def setUp(self):
        sso.clear_discovery_cache()
        # O `state` vale uma vez só por processo, e todos os testes desta classe
        # usam o mesmo: sem zerar, o segundo já chegaria como reapresentação.
        sso.forget_flow_state()
        self.real_request = sso._http_request
        self.now = 1_700_000_000
        self.config = {
            "base_url": "https://painel.exemplo.com",
            "issuer": self.ISSUER,
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "scopes": "openid email profile",
            "allowed_domains": "empresa.com",
            "allowed_emails": "",
        }
        self.state = {"state": "st", "nonce": "no", "verifier": "ve"}
        self.params = {"state": "st", "code": "codigo-de-autorizacao"}
        self.payload = {
            "iss": self.ISSUER,
            "aud": CLIENT_ID,
            "exp": self.now + 600,
            "iat": self.now,
            "nonce": "no",
            "sub": "conta-123",
        }
        self.profile = {
            "sub": "conta-123",
            "email": "chefe@empresa.com",
            "email_verified": True,
        }
        self.requests_seen = []
        sso._http_request = self.transport

    def tearDown(self):
        sso._http_request = self.real_request
        sso.clear_discovery_cache()

    def transport(self, url, data=None, headers=None, timeout=None):
        # O corpo chega urlencodado em bytes, como o `token_endpoint` recebe.
        fields = urllib.parse.parse_qs((data or b"").decode("utf-8"))
        self.requests_seen.append({
            "url": url,
            "data": {key: value[0] for key, value in fields.items()},
            "headers": headers,
        })
        if url.endswith("/.well-known/openid-configuration"):
            return {
                "issuer": self.ISSUER,
                "authorization_endpoint": f"{self.ISSUER}/auth",
                "token_endpoint": f"{self.ISSUER}/token",
                "userinfo_endpoint": f"{self.ISSUER}/userinfo",
            }
        if url.endswith("/token"):
            return {
                "id_token": build_id_token(self.payload),
                "access_token": "token-de-acesso",
            }
        if url.endswith("/userinfo"):
            return self.profile
        raise AssertionError(f"pedido inesperado: {url}")

    def finish(self, **swap):
        args_list = {
            "config": self.config,
            "state": self.state,
            "params": self.params,
            "now": self.now,
        }
        args_list.update(swap)
        return sso.finish_login(**args_list)

    def test_happy_path(self):
        email, reason = self.finish()
        self.assertEqual(reason, "")
        self.assertEqual(email, "chefe@empresa.com")

    def test_without_state_cookie_is_refused(self):
        """Aceitar sem cookie é aceitar um pedido de login forjado por terceiro."""
        email, reason = self.finish(state=None)
        self.assertEqual(email, "")
        self.assertIn("cookie de estado", reason)

    def test_swapped_state_is_refused(self):
        email, reason = self.finish(
            params={"state": "state-do-atacante", "code": "c"}
        )
        self.assertEqual(email, "")
        self.assertIn("state", reason)

    def test_provider_error_is_refused(self):
        email, reason = self.finish(
            params={"state": "st", "error": "access_denied"}
        )
        self.assertEqual(email, "")

    def test_empty_code_is_refused(self):
        email, _ = self.finish(params={"state": "st", "code": ""})
        self.assertEqual(email, "")

    def test_callback_url_sent_to_provider_comes_from_config(self):
        """O `Host` da requisição nunca entra nesta conta -- quem chama o escolhe."""
        self.finish()
        swap = [p for p in self.requests_seen if p["url"].endswith("/token")][0]
        self.assertEqual(
            swap["data"]["redirect_uri"], "https://painel.exemplo.com/sso/oidc/callback"
        )
        self.assertEqual(swap["data"]["code_verifier"], "ve")
        self.assertEqual(swap["data"]["grant_type"], "authorization_code")

    def test_expired_id_token_is_refused(self):
        self.payload["exp"] = self.now - 1
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("expirado", reason)

    def test_wrong_audience_is_refused(self):
        self.payload["aud"] = "outro-cliente"
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("aud", reason)

    def test_nonce_from_another_attempt_is_refused(self):
        self.payload["nonce"] = "nonce-de-outra-ida"
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("nonce", reason)

    def test_different_userinfo_sub_is_refused(self):
        """Ancorar o `sub` é o que liga o perfil lido ao token recebido."""
        self.profile["sub"] = "outra-conta"
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("sub", reason)

    def test_unverified_email_is_refused(self):
        self.profile["email_verified"] = False
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("verificado", reason)

    def test_email_outside_allowlist_is_refused(self):
        self.profile["email"] = "estranho@gmail.com"
        email, reason = self.finish()
        self.assertEqual(email, "")
        self.assertIn("lista de permissão", reason)

    def test_token_response_without_access_token_is_refused(self):
        def transport(url, data=None, headers=None, timeout=None):
            if url.endswith("/token"):
                return {"id_token": build_id_token(self.payload)}
            return self.transport(url, data, headers, timeout)

        sso._http_request = transport
        email, reason = self.finish()
        self.assertEqual(email, "")

    def test_client_authenticates_on_exchange(self):
        self.finish()
        swap = [p for p in self.requests_seen if p["url"].endswith("/token")][0]
        self.assertTrue(swap["headers"]["Authorization"].startswith("Basic "))

    def test_refusal_does_not_tell_where_the_attacker_stopped(self):
        """Detalhe vai para o log; a tela recebe sempre a mesma frase.

        Este teste mede o contrato: `conclui_login` devolve o motivo SEPARADO do
        e-mail, justamente para que quem responde na tela use uma frase só.
        """
        for swap in ({"state": None}, {"params": {"state": "x", "code": "c"}}):
            email, reason = self.finish(**swap)
            self.assertEqual(email, "")
            self.assertTrue(reason)


# --------------------------------------------------------------------------
# Um painel de pé, com um provedor de identidade de pé
# --------------------------------------------------------------------------


class FakeProviderServer(BaseHTTPRequestHandler):
    """Provedor de identidade mínimo, em loopback, para o painel conversar de verdade."""

    issuer_url = ""
    nonce = ""
    spent_codes = set()
    received_redirect_uris = []

    def log_message(self, *a):
        pass

    def _json(self, body, status=200):
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/.well-known/openid-configuration"):
            base = type(self).issuer_url
            self._json({
                "issuer": base,
                "authorization_endpoint": f"{base}/auth",
                "token_endpoint": f"{base}/token",
                "userinfo_endpoint": f"{base}/userinfo",
            })
            return
        if self.path.startswith("/userinfo"):
            self._json({
                "sub": "conta-123",
                "email": "chefe@empresa.com",
                "email_verified": True,
            })
            return
        self.send_error(404)

    def do_POST(self):
        if not self.path.startswith("/token"):
            self.send_error(404)
            return
        size = int(self.headers.get("Content-Length", 0))
        fields = urllib.parse.parse_qs(self.rfile.read(size).decode("utf-8"))
        code = (fields.get("code") or [""])[0]
        type(self).received_redirect_uris.append((fields.get("redirect_uri") or [""])[0])
        # O provedor invalida o código na primeira troca. É a defesa de quem
        # emite; a nossa é o cookie de uso único, testada logo abaixo.
        if code in type(self).spent_codes:
            self._json({"error": "invalid_grant"}, status=400)
            return
        type(self).spent_codes.add(code)
        now = int(time.time())
        self._json({
            "access_token": "token-de-acesso",
            "id_token": build_id_token({
                "iss": type(self).issuer_url,
                "aud": CLIENT_ID,
                "exp": now + 600,
                "iat": now,
                "nonce": type(self).nonce,
                "sub": "conta-123",
            }),
        })


class RealDashboard(unittest.TestCase):
    """Painel e provedor de identidade de pé, conversando por HTTP no loopback."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmp.name, "data.sqlite")
        with sqlite3.connect(cls.db_path) as conn:
            conn.execute(
                "CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, "
                "name TEXT, data TEXT, created_at TEXT, updated_at TEXT)"
            )
            conn.execute(
                "CREATE TABLE combos (id TEXT PRIMARY KEY, name TEXT, kind TEXT, "
                "models TEXT, created_at TEXT, updated_at TEXT)"
            )

        cls.idp_port = free_port()
        FakeProviderServer.issuer_url = f"http://127.0.0.1:{cls.idp_port}"
        cls.idp = ThreadingHTTPServer(("127.0.0.1", cls.idp_port), FakeProviderServer)
        cls.idp.daemon_threads = True
        threading.Thread(target=cls.idp.serve_forever, daemon=True).start()

        cls.port = free_port()
        # DATA_DIR vence o diretório do banco em `get_auth_file_path`: se a
        # variável estiver definida no ambiente de quem roda a suíte, o painel
        # gravaria a configuração em outro lugar e o teste mediria a coisa errada.
        cls._previous_data_dir = os.environ.pop("DATA_DIR", None)
        cls.settings = Settings(
            db_path=cls.db_path,
            web_host="127.0.0.1",
            web_port=cls.port,
            dashboard_user="admin",
            dashboard_password="SenhaLocal1!",
        )
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.prefs = cls.settings.get_prefs_path()
        cls.base_dir = os.path.dirname(cls.settings.get_auth_file_path())

        cls.server = start_web_server(
            host="127.0.0.1",
            port=cls.port,
            db_path=cls.db_path,
            settings=cls.settings,
        )

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.idp.shutdown()
        cls.idp.server_close()
        cls.tmp.cleanup()
        if cls._previous_data_dir is not None:
            os.environ["DATA_DIR"] = cls._previous_data_dir

    def setUp(self):
        # O teto por endereço é global ao processo, e cada teste faz várias
        # tentativas: sem zerar, o oitavo teste responderia 429 e mediria isso.
        protection.clear_after_success("127.0.0.1")
        protection.clear_after_success(protection.sso_key("127.0.0.1"))
        sso.clear_discovery_cache()
        FakeProviderServer.spent_codes = set()
        FakeProviderServer.received_redirect_uris = []
        os.environ.pop("SSO_DISABLED", None)
        os.environ.pop("OIDC_CLIENT_SECRET", None)

    # -- utilidades ------------------------------------------------------

    def enable_sso(self):
        sso.save_config(self.prefs, {
            "enabled": "oidc",
            "base_url": self.base_url,
            "issuer": FakeProviderServer.issuer_url,
            "client_id": CLIENT_ID,
            "scopes": "openid email profile",
            "allowed_domains": "empresa.com",
            "allowed_emails": "",
        })
        sso.write_secret(self.base_dir, CLIENT_SECRET)

    def disable_sso(self):
        sso.save_config(self.prefs, {"enabled": ""})

    def request_page(self, path, *, headers=None, method="GET", body=None):
        """Devolve (status, cabeçalhos, corpo).

        Os cabeçalhos saem como a mensagem HTTP crua, e não como dicionário: a
        resposta do callback traz DOIS `Set-Cookie` -- a sessão e o descarte do
        cookie de ida -- e um dicionário guardaria só o último, que é como um
        teste passa a medir a coisa errada.
        """
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.headers, response.read().decode("utf-8")
        finally:
            connection.close()

    @staticmethod
    def cookies(headers):
        return headers.get_all("Set-Cookie") or []

    def session_cookie(self, headers):
        """O cookie de sessão emitido na resposta, ou "" quando não houve nenhum."""
        for raw in self.cookies(headers):
            if raw.startswith(session.SESSION_COOKIE_NAME + "="):
                return raw.split(";")[0]
        return ""

    def start_flow(self):
        """Faz a ida e devolve (cookie_de_estado, state)."""
        status, headers, _ = self.request_page("/sso/oidc/start")
        self.assertEqual(status, 302, "a ida ao provedor tem de ser um 302")
        cookie = self.cookies(headers)[0].split(";")[0]
        query = urllib.parse.parse_qs(
            urllib.parse.urlsplit(headers["Location"]).query
        )
        FakeProviderServer.nonce = query["nonce"][0]
        return cookie, query["state"][0]

    # -- sem configuração, nada muda -------------------------------------

    def test_without_config_the_routes_do_not_exist(self):
        """"Sem configuração, nada muda" tem de valer também para as rotas novas."""
        self.disable_sso()
        for path in ("/sso/oidc/start", "/sso/oidc/callback?code=x&state=y"):
            status, _, _ = self.request_page(path)
            self.assertEqual(status, 404, path)

    def test_without_config_login_page_is_unchanged(self):
        self.disable_sso()
        status, _, body = self.request_page("/login", headers={"Accept": "text/html"})
        self.assertEqual(status, 200)
        self.assertNotIn("/sso/oidc/start", body)
        self.assertIn('name="password"', body, "o formulário local não pode sair da tela")

    def test_with_config_button_shows_next_to_form(self):
        self.enable_sso()
        status, _, body = self.request_page("/login", headers={"Accept": "text/html"})
        self.assertEqual(status, 200)
        self.assertIn('href="/sso/oidc/start"', body)
        self.assertIn('name="password"', body, "o formulário local nunca sai da tela")
        self.assertNotIn(
            "<form", body.split('href="/sso/oidc/start"')[1][:200],
            "o botão do SSO é um link: `form-action 'self'` bloquearia um formulário",
        )

    def test_kill_switch_beats_the_database(self):
        """É o que devolve o painel quando o provedor cai e ninguém entra."""
        self.enable_sso()
        os.environ["SSO_DISABLED"] = "1"
        try:
            status, _, _ = self.request_page("/sso/oidc/start")
            self.assertEqual(status, 404)
            _, _, body = self.request_page("/login", headers={"Accept": "text/html"})
            self.assertNotIn("/sso/oidc/start", body)
            self.assertIn('name="password"', body)
        finally:
            os.environ.pop("SSO_DISABLED", None)

    # -- a ida -----------------------------------------------------------

    def test_outbound_request_uses_pkce_s256_and_configured_callback(self):
        self.enable_sso()
        status, headers, _ = self.request_page("/sso/oidc/start")
        self.assertEqual(status, 302)
        query = urllib.parse.parse_qs(
            urllib.parse.urlsplit(headers["Location"]).query
        )
        self.assertEqual(query["code_challenge_method"], ["S256"])
        state_cookie = session.state_from_header(headers["Set-Cookie"])
        state = session.read_sso_state(state_cookie)
        self.assertIsNotNone(state)
        self.assertEqual(query["code_challenge"], [sso.challenge_for(state["verifier"])])
        self.assertEqual(
            query["redirect_uri"], [f"{self.base_url}/sso/oidc/callback"]
        )
        self.assertEqual(query["client_id"], [CLIENT_ID])
        self.assertIn("state", query)
        self.assertIn("nonce", query)
        self.assertIn("SameSite=Lax", headers["Set-Cookie"])

    def test_outbound_cookie_has_no_plaintext_verifier(self):
        """O verificador viaja assinado; em claro, o cookie viraria o próprio PKCE."""
        self.enable_sso()
        _, headers, _ = self.request_page("/sso/oidc/start")
        query = urllib.parse.parse_qs(
            urllib.parse.urlsplit(headers["Location"]).query
        )
        self.assertNotIn(query["code_challenge"][0], headers["Set-Cookie"])

    # -- a volta ---------------------------------------------------------

    def test_good_return_issues_the_same_session_as_the_form(self):
        self.enable_sso()
        cookie, state = self.start_flow()
        status, headers, body = self.request_page(
            f"/sso/oidc/callback?code=codigo-1&state={state}",
            headers={"Cookie": cookie},
        )
        self.assertEqual(status, 200, "a volta responde 200, nunca 302")
        self.assertIn('http-equiv="refresh"', body)
        self.assertIn('content="0;url=/"', body)

        issued_at = self.session_cookie(headers)
        self.assertTrue(issued_at, "o callback tem de emitir o cookie de sessão")
        value = issued_at.split("=", 1)[1]
        # A MESMA sessão do formulário local, com o prefixo que diz por onde ela
        # entrou -- não uma segunda espécie de sessão.
        self.assertEqual(session.session_user(value), "sso:chefe@empresa.com")
        self.assertIn("HttpOnly", " ".join(self.cookies(headers)))

    def test_issued_session_opens_the_dashboard(self):
        self.enable_sso()
        cookie, state = self.start_flow()
        _, headers, _ = self.request_page(
            f"/sso/oidc/callback?code=codigo-2&state={state}",
            headers={"Cookie": cookie},
        )
        session_value = self.session_cookie(headers)
        self.assertTrue(session_value)
        status, _, body = self.request_page(
            "/", headers={"Cookie": session_value, "Accept": "text/html"}
        )
        self.assertEqual(status, 200)
        self.assertIn("9RTKSync", body)

    def test_swapped_state_on_return_is_refused(self):
        """É o pedido de login forjado: a vítima entraria na conta do atacante."""
        self.enable_sso()
        cookie, _ = self.start_flow()
        status, _, body = self.request_page(
            "/sso/oidc/callback?code=codigo-3&state=state-do-atacante",
            headers={"Cookie": cookie, "Accept": "text/html"},
        )
        self.assertEqual(status, 200)
        self.assertIn('name="password"', body, "a recusa volta para o formulário local")
        self.assertNotIn(session.SESSION_COOKIE_NAME + "=ey", body)

    def test_return_without_outbound_cookie_is_refused(self):
        self.enable_sso()
        _, state = self.start_flow()
        status, headers, _ = self.request_page(
            f"/sso/oidc/callback?code=codigo-4&state={state}",
            headers={"Accept": "text/html"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.session_cookie(headers), "")

    def test_replayed_code_creates_no_second_session(self):
        """O código fica na barra de endereços e no histórico: reapresentá-lo é barato."""
        self.enable_sso()
        cookie, state = self.start_flow()
        target = f"/sso/oidc/callback?code=codigo-repetido&state={state}"
        status, _, _ = self.request_page(target, headers={"Cookie": cookie})
        self.assertEqual(status, 200)

        # Segunda volta, mesmo code e mesmo cookie: o provedor já gastou o
        # código, e a resposta é a recusa genérica.
        status, headers, body = self.request_page(
            target, headers={"Cookie": cookie, "Accept": "text/html"}
        )
        self.assertEqual(status, 200)
        self.assertIn('name="password"', body)
        self.assertEqual(self.session_cookie(headers), "")

    def test_refusal_clears_the_outbound_cookie(self):
        """Uso único: uma segunda volta não pode encontrar com que comparar."""
        self.enable_sso()
        cookie, _ = self.start_flow()
        _, headers, _ = self.request_page(
            "/sso/oidc/callback?code=c&state=errado",
            headers={"Cookie": cookie, "Accept": "text/html"},
        )
        self.assertIn(
            session.STATE_COOKIE_NAME + "=;", " ".join(self.cookies(headers))
        )

    def test_hostile_host_header_does_not_change_callback_url(self):
        """`Host` é escolhido por quem chama: derivar a URL dali é o redirecionamento aberto."""
        self.enable_sso()
        cookie, state = self.start_flow()
        self.request_page(
            f"/sso/oidc/callback?code=codigo-5&state={state}",
            headers={"Cookie": cookie, "Host": "painel-do-atacante"},
        )
        self.assertEqual(
            FakeProviderServer.received_redirect_uris,
            [f"{self.base_url}/sso/oidc/callback"],
        )

    def test_landing_target_is_always_the_root(self):
        """Nenhum parâmetro da volta vira destino, ou isso vira redirecionamento aberto."""
        self.enable_sso()
        cookie, state = self.start_flow()
        _, _, body = self.request_page(
            f"/sso/oidc/callback?code=codigo-6&state={state}&next=https://exemplo.com",
            headers={"Cookie": cookie},
        )
        self.assertIn('content="0;url=/"', body)
        self.assertNotIn("exemplo.com", body)

    # -- quem pode mexer na configuração ---------------------------------

    def test_saving_config_requires_the_local_password(self):
        """Sessão sozinha não basta: um cookie roubado apontaria o painel a um IdP hostil."""
        self.enable_sso()
        cookie = f"{session.SESSION_COOKIE_NAME}={session.issue_session('admin')}"
        body = urllib.parse.urlencode({
            "enabled": "oidc",
            "base_url": self.base_url,
            "issuer": FakeProviderServer.issuer_url,
            "client_id": "cliente-do-atacante",
            "allowed_domains": "atacante.com",
            "current_password": "senha-errada",
        })
        status, headers, _ = self.request_page(
            "/actions/sso",
            method="POST",
            body=body,
            headers={
                "Cookie": cookie,
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": str(len(body)),
                "Origin": f"http://127.0.0.1:{self.port}",
            },
        )
        self.assertEqual(status, 303)
        self.assertIn("tone=danger", headers["Location"])
        # E a configuração continua a que estava.
        self.assertEqual(sso.read_config(self.prefs)["client_id"], CLIENT_ID)

    def test_saving_without_session_fails(self):
        body = urllib.parse.urlencode({"enabled": "", "current_password": "SenhaLocal1!"})
        status, _, _ = self.request_page(
            "/actions/sso",
            method="POST",
            body=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": str(len(body)),
                "Accept": "text/html",
            },
        )
        self.assertEqual(status, 302, "sem sessão, a ação manda para o formulário")

    def test_stored_secret_never_returns_to_the_screen(self):
        """Um GET de configuração jamais devolve o valor: só que existe um."""
        self.enable_sso()
        cookie = f"{session.SESSION_COOKIE_NAME}={session.issue_session('admin')}"
        status, _, body = self.request_page(
            "/", headers={"Cookie": cookie, "Accept": "text/html"}
        )
        self.assertEqual(status, 200)
        self.assertNotIn(CLIENT_SECRET, body)
        self.assertIn("modalSSO", body)

    def test_secret_file_is_0600(self):
        self.enable_sso()
        mode = os.stat(sso.secret_path(self.base_dir)).st_mode & 0o777
        self.assertEqual(mode, 0o600, "o segredo do cliente é legível só pelo dono")

    def test_environment_beats_the_file(self):
        self.enable_sso()
        os.environ["OIDC_CLIENT_SECRET"] = "segredo-do-ambiente"
        try:
            self.assertEqual(sso.read_secret(self.base_dir), "segredo-do-ambiente")
            self.assertTrue(sso.secret_is_from_env())
        finally:
            os.environ.pop("OIDC_CLIENT_SECRET", None)

    def test_blank_secret_field_keeps_the_stored_value(self):
        """Reabrir a tela para corrigir a lista não pode desligar o SSO em silêncio."""
        self.enable_sso()
        cookie = f"{session.SESSION_COOKIE_NAME}={session.issue_session('admin')}"
        body = urllib.parse.urlencode({
            "enabled": "oidc",
            "base_url": self.base_url,
            "issuer": FakeProviderServer.issuer_url,
            "client_id": CLIENT_ID,
            "scopes": "openid email profile",
            "allowed_domains": "empresa.com,filial.com",
            "allowed_emails": "",
            "client_secret": "",
            "current_password": "SenhaLocal1!",
        })
        status, headers, _ = self.request_page(
            "/actions/sso",
            method="POST",
            body=body,
            headers={
                "Cookie": cookie,
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": str(len(body)),
                "Origin": f"http://127.0.0.1:{self.port}",
            },
        )
        self.assertEqual(status, 303)
        self.assertIn("tone=success", headers["Location"])
        self.assertEqual(sso.read_secret(self.base_dir), CLIENT_SECRET)
        self.assertEqual(
            sso.read_config(self.prefs)["allowed_domains"], "empresa.com,filial.com"
        )

    def test_enabling_without_allowlist_is_refused(self):
        self.enable_sso()
        cookie = f"{session.SESSION_COOKIE_NAME}={session.issue_session('admin')}"
        body = urllib.parse.urlencode({
            "enabled": "oidc",
            "base_url": self.base_url,
            "issuer": FakeProviderServer.issuer_url,
            "client_id": CLIENT_ID,
            "allowed_domains": "",
            "allowed_emails": "",
            "current_password": "SenhaLocal1!",
        })
        _, headers, _ = self.request_page(
            "/actions/sso",
            method="POST",
            body=body,
            headers={
                "Cookie": cookie,
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": str(len(body)),
                "Origin": f"http://127.0.0.1:{self.port}",
            },
        )
        self.assertIn("tone=danger", headers["Location"])
        self.assertEqual(
            sso.read_config(self.prefs)["allowed_domains"], "empresa.com",
            "a configuração anterior continua de pé",
        )


# --------------------------------------------------------------------------
# SAML2: o que é NOSSO no protocolo
# --------------------------------------------------------------------------
#
# A validação da asserção (assinatura XML, `Audience`, `NotOnOrAfter`, defesa
# contra XML Signature Wrapping) é da `python3-saml`, que NÃO está instalada
# nesta imagem -- por isso o teste que dependeria dela pula em vez de
# reprovar. O que é nosso, e está testado aqui: o conjunto de pendentes que
# dá sentido ao `InResponseTo`, o cache de repetição da asserção, a
# AuthnRequest montada a partir de `sso.base_url` e o dicionário de
# configuração que tira da biblioteca o direito de montar o endereço do ACS
# a partir do cabeçalho `Host`.


class SamlPending(unittest.TestCase):
    """O conjunto de pendentes é o que dá sentido ao `InResponseTo`."""

    def setUp(self):
        sso.forget_flow_state()

    def test_registered_entry_is_consumed_only_once(self):
        sso.register_pending("_abc")
        self.assertTrue(sso.consume_pending("_abc"))
        self.assertFalse(sso.consume_pending("_abc"))

    def test_unregistered_id_fails(self):
        self.assertFalse(sso.consume_pending("_inventado"))

    def test_stale_pending_entry_fails(self):
        sso.register_pending("_velho", now=1000)
        self.assertFalse(
            sso.consume_pending("_velho", now=1000 + sso.PENDING_TTL + 1)
        )

    def test_set_is_capped_and_drops_the_oldest(self):
        """A rota é pública: sem teto, ela vira consumo de memória ilimitado."""
        for number in range(sso.PENDING_LIMIT + 10):
            sso.register_pending(f"_{number}", now=1000 + number)
        self.assertLessEqual(len(sso._pending), sso.PENDING_LIMIT)
        self.assertFalse(sso.consume_pending("_0", now=1000))

    def test_same_assertion_is_not_valid_twice(self):
        self.assertFalse(sso.assertion_already_used("id-da-assercao"))
        self.assertTrue(sso.assertion_already_used("id-da-assercao"))

    def test_response_without_in_response_to_is_refused(self):
        """Fluxo iniciado pelo IdP é o vetor clássico de CSRF de login."""
        xml = b'<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol"/>'
        with self.assertRaises(sso.SSOFailure):
            sso.in_response_to(base64.b64encode(xml).decode())

    def test_in_response_to_is_read_from_the_response(self):
        xml = b'<samlp:Response InResponseTo="_pendente-1"/>'
        self.assertEqual(sso.in_response_to(base64.b64encode(xml).decode()), "_pendente-1")


class SamlUrls(unittest.TestCase):
    """Tudo sai de `sso.base_url`, e nada do cabeçalho `Host`."""

    def setUp(self):
        self.config = sso.SSOConfig(
            provider="saml", base_url="https://painel.exemplo.com",
            idp_entity_id="https://idp.exemplo.com/metadata",
            idp_sso_url="https://idp.exemplo.com/sso",
            idp_cert="MIIC-de-mentira", domains=("empresa.com",),
        )

    def test_authn_request_points_to_configured_acs(self):
        xml = sso.build_authn_request(self.config, "_id", now=1_700_000_000)
        self.assertIn('AssertionConsumerServiceURL="https://painel.exemplo.com/sso/saml/acs"', xml)
        self.assertIn('Destination="https://idp.exemplo.com/sso"', xml)
        self.assertIn("<saml:Issuer>https://painel.exemplo.com/sso/saml/metadata</saml:Issuer>", xml)

    def test_outbound_binding_is_redirect(self):
        """HTTP-POST binding bateria na CSP `form-action 'self'` e seria bloqueado."""
        xml = sso.build_authn_request(self.config, "_id", now=1_700_000_000)
        target = sso.saml_redirect_url(self.config, xml)
        self.assertTrue(target.startswith("https://idp.exemplo.com/sso?SAMLRequest="))
        param = urllib.parse.parse_qs(urllib.parse.urlsplit(target).query)["SAMLRequest"][0]
        recovered = zlib.decompress(base64.b64decode(param), -zlib.MAX_WBITS).decode("utf-8")
        self.assertEqual(recovered, xml)

    def test_library_gets_destination_from_config_not_request(self):
        """O default da `python3-saml` monta a URL do ACS a partir do `http_host`."""
        saml_settings = sso.library_settings(self.config)
        self.assertTrue(saml_settings["strict"])
        self.assertTrue(saml_settings["security"]["wantAssertionsSigned"])
        self.assertTrue(saml_settings["security"]["wantMessagesSigned"])
        self.assertTrue(saml_settings["security"]["rejectUnsolicitedResponsesWithInResponseTo"])
        self.assertEqual(
            saml_settings["sp"]["assertionConsumerService"]["url"],
            "https://painel.exemplo.com/sso/saml/acs",
        )
        data = sso.request_data(self.config, {"SAMLResponse": "x"})
        self.assertEqual(data["http_host"], "painel.exemplo.com")
        self.assertEqual(data["https"], "on")

    def test_port_travels_inside_host_not_in_its_own_field(self):
        """O campo separado, vazio, montava "https://host:/sso/saml/acs".

        Com dois-pontos e sem número — e a biblioteca recusava a própria
        asserção correta dizendo que o destino não batia. Encontrado na bancada,
        com asserção assinada de verdade; preso aqui para que o defeito não
        volte numa máquina onde a biblioteca nem está instalada.
        """
        with_port = sso.SSOConfig(base_url="http://127.0.0.1:9093")
        data = sso.request_data(with_port, {})
        self.assertEqual(data["http_host"], "127.0.0.1:9093")
        self.assertEqual(data["https"], "off")
        self.assertNotIn("server_port", data)

    def test_without_library_dashboard_refuses_instead_of_crashing(self):
        if sso.saml_available():
            self.skipTest("a biblioteca está instalada nesta máquina")
        with self.assertRaises(sso.SSOFailure):
            sso.process_saml_response(self.config, "qualquer-coisa", "_id")

class SamlInModuleWithoutRoutes(unittest.TestCase):
    """O SAML2 já está escrito aqui; falta a rota que o expõe.

    A biblioteca que confere a assinatura XML não está nesta imagem, e a aba da
    tela continua dizendo isso. O que mudou é que o módulo não finge mais: o
    fluxo inteiro existe e é o MESMO texto dos irmãos.
    """

    def test_library_detection_does_not_blow_up(self):
        """`saml_disponivel` decide qual das duas frases a aba exibe, e nada mais.

        Ela NÃO é uma asserção sobre o ambiente: instalar `python3-saml` é
        exatamente o primeiro passo da próxima fase, e um teste que ficasse
        vermelho nesse momento reprovaria a suíte por um motivo que o código não
        causou.
        """
        self.assertIsInstance(sso.saml_available(), bool)

    def test_saml_tab_says_why_it_is_disabled(self):
        from nine_rtksync.render import render_sso_modal

        modal = render_sso_modal({"saml_available": sso.saml_available()}, "pt")
        self.assertIn("SAML 2.0", modal)
        # Campos desenhados e traduzidos, mas travados: nada de aceitar uma
        # configuração que o painel não sabe usar.
        self.assertIn("sso_saml_idp_cert", modal)
        self.assertIn("disabled", modal)

    def test_the_three_saml_routes_exist(self):
        """O que era estado intermediário virou o estado final.

        Este teste já afirmou o contrário -- que NÃO havia rota de SAML aqui --
        e estava certo enquanto o `web.py` não tinha as portas: rota que existe
        e sempre recusa é pior que rota que não existe. As três portas existem
        agora nos três painéis, então a afirmação se inverte.

        A TELA ainda não oferece o provedor neste painel: `ler_configuracao`
        não lê os campos do IdP, e a camada que a tela usa é a que ainda não
        convergiu com a do LiteLlmRTKSync. O núcleo e as rotas, sim.
        """
        source = (
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            + "/src/nine_rtksync/web.py"
        )
        with open(source, encoding="utf-8") as f:
            text = f.read()
        for route in ("/sso/saml/start", "/sso/saml/acs", "/sso/saml/metadata"):
            self.assertIn(
                route, text,
                f"{route} sumiu: o módulo tem a federação inteira e o painel "
                f"ficaria de novo com código sem porta",
            )


class NewSsoFeatures(unittest.TestCase):
    """Testa conexão OIDC/SAML, modo simultâneo (both), salvaguarda anti-lockout e desativação de senha."""

    def test_fields_of_both_protocols_stay_outside_tabs(self):
        from nine_rtksync.render import render_sso_modal

        modal = render_sso_modal({"saml_available": True}, "pt")
        before_tabs, _, tabs = modal.partition('<ul class="nav nav-tabs')
        for field_name in ("base_url", "allowed_domains", "allowed_emails"):
            selector = f'name="{field_name}"'
            self.assertIn(selector, before_tabs)
            self.assertNotIn(selector, tabs)

    def test_oidc_connection_test_without_issuer(self):
        ok, msg = sso.check_oidc_connection("")
        self.assertFalse(ok)
        self.assertIn("emissor", msg.lower())

    def test_oidc_connection_test_invalid_scheme(self):
        ok, msg = sso.check_oidc_connection("ftp://exemplo.com")
        self.assertFalse(ok)

    def test_saml_connection_test_missing_fields(self):
        ok, msg = sso.check_saml_connection("", "", "")
        self.assertFalse(ok)

    def test_saml_connection_test_short_certificate_refused(self):
        ok, msg = sso.check_saml_connection("https://idp.com", "http://127.0.0.1:5000/sso", "curto", "http://127.0.0.1:8080")
        self.assertFalse(ok)
        self.assertIn("truncado", msg.lower())

    def test_saml_connection_test_success(self):
        cert = base64.b64encode(b"A" * 64).decode()
        ok, msg = sso.check_saml_connection("https://idp.com", "http://127.0.0.1:5000/sso", cert, "http://127.0.0.1:8080")
        if not sso.saml_available():
            self.assertFalse(ok)
            self.assertIn("instalada", msg.lower())
        else:
            self.assertTrue(ok)
            self.assertIn("validados com sucesso", msg.lower())

    def test_anti_lockout_prevents_disabling_every_method(self):
        cfg = sso.SSOConfig(provider="", oidc_enabled=False, saml_enabled=False, password_enabled=False)
        self.assertTrue(cfg.password_is_on())

    def test_provider_both_enables_both_and_shows_buttons(self):
        cert = base64.b64encode(b"A" * 64).decode()
        cfg = sso.SSOConfig(
            provider="both", oidc_enabled=True, saml_enabled=True, password_enabled=True,
            base_url="http://127.0.0.1:8080", issuer="http://127.0.0.1:5000", client_id="c",
            idp_entity_id="idp", idp_sso_url="http://127.0.0.1:5000/sso", idp_cert=cert,
            domains=("empresa.com",), has_secret=True,
        )
        self.assertTrue(cfg.oidc_is_on())
        if sso.saml_available():
            self.assertTrue(cfg.saml_is_on())
        else:
            self.assertFalse(cfg.saml_is_on())
        self.assertTrue(cfg.password_is_on())


if __name__ == "__main__":
    unittest.main()
