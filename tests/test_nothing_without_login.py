"""Nada do painel responde sem login, exceto o que precisa ser público.

O painel lê o banco do gateway e mostra a saúde das credenciais. Uma rota que
escape da exigência de sessão entrega isso a quem chegar — e o jeito de uma rota
escapar não é alguém decidir abri-la, é alguém acrescentar uma rota nova e
esquecer de protegê-la. Por isso esta guarda enumera o despacho do servidor e
cobra o inverso: toda rota é fechada, menos as quatro que têm motivo declarado.

As públicas, e por quê:

- `/healthz`     o healthcheck do Docker roda sem credencial nenhuma;
- `/login`       exigir sessão para exibir o formulário que cria a sessão é um
                 círculo fechado;
- `/robots.txt`  um rastreador não tem como autenticar, e a regra só serve se
                 ele conseguir lê-la;
- `/credenciais-atualizadas`  é servida no instante seguinte à troca de senha,
                 quando o navegador ainda guarda a anterior; exigir a nova ali
                 daria um 401 cru logo depois de a troca ter dado certo.
- `/sso/oidc/iniciar` e `/sso/oidc/callback`  a ida ao provedor de identidade e a
                 volta dele acontecem sem sessão -- é a sessão que elas existem
                 para criar. Exigir sessão aqui seria o mesmo círculo fechado do
                 `/login`, com uma diferença: a volta é uma navegação vinda de
                 OUTRO site, e nem o cookie de sessão seria enviado nela.

                 O que substitui a sessão nessas duas, e está coberto por
                 `tests/test_sso.py`: as duas passam pelo mesmo teto de
                 tentativas por endereço do login (`protecao.registra_tentativa`);
                 as duas respondem 404 enquanto o SSO não estiver configurado E
                 ligado, pelo mesmo caminho de qualquer rota inexistente; e o
                 callback só emite sessão depois de conferir, nesta ordem, o
                 cookie de estado assinado, o `state`, o `code`, a troca no
                 emissor, `iss`/`aud`/`exp`/`iat`/`nonce` do id_token, o `sub` do
                 userinfo, o `email_verified` e a lista de permissão.
"""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SERVER_SOURCE = ROOT / "src" / "nine_rtksync" / "web.py"

PUBLIC_ROUTES = {
    "/healthz",
    "/login",
    "/robots.txt",
    "/credentials-updated",
    "/sso/oidc/start",
    "/sso/oidc/callback",
    # As duas do SAML2 sao publicas pela MESMA razao que as do OIDC: a ida
    # acontece antes de existir sessao, e a volta (`acs`) e um POST do PROVEDOR
    # de identidade, que nao carrega cookie nenhum deste painel. Exigir sessao
    # nelas tornaria o SSO impossivel -- e nao seria mais seguro: quem entra por
    # aqui ainda passa pela validacao de assinatura do proprio SAML.
    "/sso/saml/start",
    "/sso/saml/acs",
}

# Rotas citadas no despacho: `route == "/x"`, `path == "/x"`, startswith("/x")
ROUTE = re.compile(r'(?:route|path|request_path)\s*==\s*"(/[a-z0-9/_-]*)"')
ROUTE_PREFIX = re.compile(r'startswith\(\s*"(/[a-z0-9/_-]+)"')


class NothingAnswersWithoutLogin(unittest.TestCase):
    def setUp(self):
        self.source = SERVER_SOURCE.read_text(encoding="utf-8")

    def test_every_public_route_is_declared_here(self):
        """Uma rota nova servida antes do require_auth tem de passar por aqui."""
        # Trecho entre o início do do_GET e a primeira exigência de sessão: é
        # exatamente o que o servidor entrega sem olhar credencial.
        start = self.source.find("def do_GET")
        end = self.source.find("require_auth()", start)
        self.assertGreater(end, start, "não achei a exigência de sessão no do_GET")
        before_login = self.source[start:end]

        served = set(ROUTE.findall(before_login))
        unlisted = served - PUBLIC_ROUTES
        self.assertEqual(
            unlisted,
            set(),
            "estas rotas são servidas ANTES de exigir sessão e não estão na lista "
            f"de públicas: {sorted(unlisted)} -- se a rota deve mesmo ser "
            "pública, acrescente-a à lista COM o motivo; se não, mova-a para "
            "depois do require_auth",
        )

    def test_post_also_requires_a_session(self):
        """O POST muda estado: escapar da sessão ali é pior que no GET."""
        start = self.source.find("def do_POST")
        end = self.source.find("require_auth()", start)
        self.assertGreater(end, start, "o do_POST precisa exigir sessão")
        before_check = self.source[start:end]
        served = set(ROUTE.findall(before_check))
        # /login e /logout são POST sem sessão por definição: um a cria, o outro
        # a destrói, e exigir sessão para sair é prender quem quer ir embora.
        # /sso/saml/acs entra pelo mesmo tipo de razão: quem posta ali é o
        # PROVEDOR de identidade, que não tem cookie deste painel. Exigir sessão
        # tornaria o SSO impossível -- e o que autoriza a entrada por ali não é
        # o cookie, é a assinatura da asserção, verificada antes de qualquer
        # sessão ser emitida.
        outside = served - {"/login", "/logout", "/sso/saml/acs"}
        self.assertEqual(
            outside,
            set(),
            f"POST sem exigir sessão: {sorted(outside)}",
        )

    def test_session_is_required_before_the_body_is_read(self):
        """Ler o corpo antes de autenticar aceita carga de quem não entrou."""
        start = self.source.find("def do_POST")
        snippet = self.source[start : start + 2000]
        pos_auth = snippet.find("require_auth()")
        body_position = snippet.find("Content-Length")
        if body_position >= 0:
            self.assertLess(
                pos_auth,
                body_position,
                "o corpo do POST é lido antes de a sessão ser exigida",
            )


if __name__ == "__main__":
    unittest.main()
