# Single sign-on: signing in through an identity provider

*(Versão em português ao final.)*

**Private OIDC providers.** By default, the dashboard connects directly to public HTTPS addresses. For an internal provider, set `OIDC_PRIVATE_ORIGINS` in the service environment to its exact origins, separated by commas (for example, `https://idp.internal:8443`). Include the scheme and any explicit port. Omit the path. Restart the service before testing. HTTP is limited to explicitly listed loopback origins.

The panel has always had two doors, and single sign-on adds a third way of
*creating a session* — not a third kind of session. The cookie handed out at the
end of the federated flow is byte for byte the one the local form hands out
today, signed by the same per-process secret in
[`src/nine_rtksync/sessao.py`](https://github.com/pathbit/9RTKSync/blob/main/src/nine_rtksync/sessao.py).

> **It is optional, and it starts off.** With nothing configured the panel
> behaves exactly as it does today: the sign-in screen is the same, and the
> `/sso/` routes answer 404 like any route that does not exist.

---

## What is implemented, and what is not

| | Status |
|---|---|
| OIDC sign-in (discovery, PKCE, code exchange, userinfo, allowlist) | **Implemented**, no external dependency |
| SAML2 configuration tab | Available with the optional SAML build |
| SAML2 sign-in (assertion validation) | Validates signed responses with the optional `python3-saml` dependency |
| Federated sign-out (single logout) | **Out of scope** |

The optional dependency handles XML canonicalization and signature verification.

---

## The rule, end to end

1. The sign-in screen keeps the local user-and-password form unless **Local
   login** is turned off. Keep it on, so a dead identity provider does not lock
   you out of the browser.
2. When single sign-on is configured **and** the provider's discovery document
   answers, the screen also draws a **link** (never a form: the panel's own
   content policy declares `form-action 'self'`, and a form pointing outside is
   blocked by the browser with no visible error).
3. Clicking it sends the browser to the provider with PKCE, `state` and `nonce`.
   The three values are signed into a short-lived cookie that lives for ten
   minutes, is scoped to the `/sso/` path, and is consumed on the way back.
4. On the return, before any session is created, the panel checks, stopping at
   the first failure: the state cookie's signature; `state`; the presence of the
   authorization code; the code exchange at the provider; then `iss`, `aud`,
   `azp`, `exp`, `iat` and `nonce` of the identity token; then the subject read
   from the user-information endpoint against the one in the token; then
   `email_verified`; then the allowlist.
5. Only then is the session cookie issued, for the principal `sso:<e-mail>`. A local user name
   of that form is refused when the panel credentials are saved.
   The allowlist is read again on every request: a person removed from it, or single sign-on switched off, ends that person's open session at once.
6. Every failure shows **one** message. Telling apart "wrong state" from "e-mail
   not allowed" tells an attacker how far they got; the detail goes to the
   internal log, which never carries the code or any token.

---

## Configuring it against Google (a worked example)

**Before anything**: single sign-on needs a **fixed public address**. A quick
tunnel gets a new address on every start, and the return address you registered
at the provider stops matching the moment it changes — every sign-in then fails
with a provider-side error you cannot fix from here. Use a named tunnel or
Tailscale. See [Remote Access](Remote-Access.md).

1. **In the Google Cloud console**, create an OAuth client of type *Web
   application*.
2. Add the **authorised redirect URI**. The panel shows the exact string to copy
   under the Settings button once you fill in the public address; it is your
   public address followed by `/sso/oidc/callback`. One character of difference
   and Google refuses the exchange.
3. Copy the client ID and the client secret.
4. **In the panel**, sign in locally and open **Settings** in the header bar.
5. Fill in, on the OIDC tab:
   - *Identity provider*: OIDC
   - *Public panel address*: your fixed address, scheme and host only
   - *Issuer*: `https://accounts.google.com`
   - *Client ID* and *Client secret*
   - *Allowed domains*: your company domain — **this is mandatory**. Without it,
     "sign in with Google" means every Google account on the planet can sign in
     to your panel.
6. Type your **current panel password** and save. The password is required on
   top of the session on purpose: whoever steals an eight-hour session cookie
   must not be able to point the panel at an identity provider of their own and
   put themselves on the allowlist.
7. Sign out and check that the sign-in screen now shows both the local form and
   the provider button.

Any provider that publishes a discovery document works the same way — Microsoft
Entra, Okta, Authentik, Keycloak. Two notes from the checks above: the issuer
must match the `issuer` field of the discovery document character for character,
and providers that omit `email_verified` will not pass, because a panel that
reads live credentials should not trust an unconfirmed e-mail address.

### Where the secret lives

The client secret **never** goes into the preferences database, and a page load
never sends it back to the browser — the screen says only that a value is
stored, and offers a field to replace it. Saving with that field empty keeps the
current value.

Two places, in order of precedence:

1. `OIDC_CLIENT_SECRET` in the environment. When it is set, the environment is
   the source of truth and the screen locks the field — the same rule
   `DASHBOARD_PASSWORD` already follows.
2. A file named `.sso_client_secret`, created with mode `0600` next to the
   recovery credential, inside the data directory (`DATA_DIR`, or the directory
   of the gateway database).

If neither exists, single sign-on does not turn on. It does not turn on quietly
without a secret, which would put a button on the sign-in screen leading to a
generic failure.

---

## When the provider goes down

Nothing here traps you outside the panel. In increasing order of bluntness:

1. **The local form stays while Local login is on**, with your panel user and
   password.
2. **The recovery credential still works.** See [Authentication](Authentication.md).
3. **The non-HTML door stays open.** `curl`, cron and monitoring sign in with
   Basic Auth, which never goes through single sign-on. With **Local login** off
   it accepts only the recovery credential.
4. **The button disappears on its own.** The sign-in screen asks the provider
   for its discovery document; when that fails the button is simply not drawn,
   and the failure is remembered for a minute so a dead provider cannot make
   every sign-in screen wait for a timeout.
5. **The emergency switch**: set `SSO_DISABLED=1` in the environment and bring
   the container back up. It beats the database without touching it, so nothing
   you configured is lost when you take the variable back out.
6. **From the screen**: open Settings, set the provider to *Disabled*, type the
   panel password, save.

One thing that looks like a bug and is not: signing out ends the **panel**
session only. Your session at the identity provider is still open, so clicking
the provider button again comes back in without asking for a password. Federated
sign-out is not implemented.

---

## The routes

| Route | Who calls it | Session required |
|---|---|---|
| `/sso/oidc/iniciar` | the browser, from the sign-in screen | no — it is the session it exists to create |
| `/sso/oidc/callback` | the browser, coming back from the provider | no — same reason |
| `/sso/saml/iniciar` | the browser, from the sign-in screen | no — same reason |
| `/sso/saml/acs` | the browser, posting the provider's assertion | no — same reason |
| `/sso/saml/metadata` | the operator, to hand the service description to the provider | yes |
| `/acoes/sso` | the settings screen | yes, **plus the current panel password** |

The four public ones share a per-address attempt ceiling of their own, the size of
the sign-in form's, answer 404 while single sign-on is not configured and enabled, and
are declared with their reason in `tests/test_nada_sem_login.py`, which is the
guard that refuses any new route escaping the session requirement. A page of another
site that embeds one of the four public ones gets **403** and nothing is counted.

Two details that are decisions, not accidents:

- The return address sent to the provider is always built from the configured
  public address, **never** from the request's `Host` header. `Host` is chosen
  by whoever is calling, and deriving the return address from it is the
  definition of an open redirect.
- The callback answers **200 with a small page that refreshes to `/`**, not a
  302. A redirect chain that started on another site does not carry a
  `SameSite=Strict` cookie on the next hop, so a 302 would land the operator on
  the sign-in screen holding a perfectly valid session. No parameter of the
  return is ever used as the destination; it is always `/`.

---

## SAML 2.0

The panel uses the Python `saml` extra. Build the container with the extra from the repository root.

```bash
docker build --build-arg ENABLE_SAML=1 -t 9rtksync:saml .
```

Set `image: 9rtksync:saml` for the sync service in Compose. The standard image offers OIDC.

The [Docker Keycloak example](https://github.com/pathbit/9RTKSync/tree/main/examples/saml-keycloak) registers all three test panels. In that example, the realm descriptor is at `http://localhost:19557/realms/rtksync-lab/protocol/saml/descriptor`.

In Keycloak, create a SAML client with the panel entity ID at `/sso/saml/metadata` and the POST endpoint at `/sso/saml/acs`. Enable signatures for both the response and assertion, use an email-format NameID and leave the assertion unencrypted. Disable **Client signature required** for this client. The panel sends its AuthnRequest over HTTP-Redirect. Copy the IdP entity ID, HTTP-Redirect SSO URL and signing certificate from the realm descriptor. Enter them in the panel along with its base URL and the email or domain allowlist. Authenticated operators can download the SP metadata.

---

# Em português

**Provedores OIDC privados.** Por padrão, o painel se conecta diretamente a endereços HTTPS públicos. Para um provedor interno, defina `OIDC_PRIVATE_ORIGINS` no ambiente do serviço com as origens exatas separadas por vírgulas (por exemplo, `https://idp.interno:8443`). Inclua o protocolo e a porta explícita, sem o caminho. Reinicie o serviço antes do teste. HTTP só é aceito em origens de loopback listadas explicitamente.

O painel sempre teve duas portas, e a entrada federada acrescenta uma terceira
forma de **criar uma sessão** — não uma terceira espécie de sessão. O cookie
entregue no fim do fluxo é exatamente o que o formulário local entrega hoje,
assinado pelo mesmo segredo de processo de `sessao.py`.

> **É opcional, e nasce desligada.** Sem configuração o painel funciona
> exatamente como hoje: a tela de entrada é a mesma, e as rotas `/sso/`
> respondem 404 como qualquer rota que não existe.

## O que está pronto, e o que não está

| | Situação |
|---|---|
| Entrada por OIDC (descoberta, PKCE, troca do código, perfil, lista de permissão) | **Pronta**, sem dependência externa |
| Aba de configuração SAML2 | Disponível no build opcional com SAML |
| Entrada por SAML2 (validação da asserção) | Valida respostas assinadas com a dependência opcional `python3-saml` |
| Saída federada (logout no provedor) | **Fora de escopo** |

A dependência opcional trata a canonicalização e a verificação da assinatura XML.

## A regra, de ponta a ponta

1. A tela de entrada mantém o formulário local de usuário e senha, a menos que
   você desligue o **Login local**. Deixe-o ligado: é por ele que se entra no
   navegador se o provedor de identidade cair.
2. Quando há configuração completa **e** o documento de descoberta responde, a
   tela também desenha um **link** (nunca um formulário: a política de conteúdo
   do painel declara `form-action 'self'`, e um formulário apontando para fora é
   bloqueado pelo navegador sem erro visível).
3. O clique manda o navegador ao provedor com PKCE, `state` e `nonce`. Os três
   viajam assinados num cookie de dez minutos, preso ao caminho `/sso/` e
   consumido na volta.
4. Na volta, antes de qualquer sessão, o painel confere, parando na primeira
   falha: a assinatura do cookie de estado; o `state`; a presença do código; a
   troca do código no provedor; `iss`, `aud`, `azp`, `exp`, `iat` e `nonce` do
   token de identidade; o identificador de conta lido do perfil contra o do
   token; o `email_verified`; e a lista de permissão.
5. Só então o cookie de sessão é emitido, para `sso:<e-mail>`. Um nome de usuário local nesse
   formato é recusado ao salvar as credenciais do painel.
   A lista é lida de novo a cada pedido: tirar a pessoa dela, ou desligar o acesso federado, encerra na hora a sessão que ela tinha aberta.
6. Toda falha exibe **uma** frase. Distinguir "state errado" de "e-mail fora da
   lista" conta ao atacante até onde ele chegou; o detalhe vai para o log
   interno, que nunca carrega o código nem token nenhum.

## Configurando no Google (exemplo completo)

**Antes de tudo**: a entrada federada exige um **endereço público fixo**. O túnel
rápido troca de endereço a cada subida, e o endereço de retorno cadastrado no
provedor deixa de bater no instante em que isso acontece. Use túnel nomeado ou
Tailscale — veja [Remote Access](Remote-Access.md).

1. **No console do Google Cloud**, crie um cliente OAuth do tipo *aplicação web*.
2. Cadastre o **endereço de retorno autorizado**. O painel mostra a linha exata
   para copiar, no botão Configurações, assim que você preenche o endereço
   público; é o seu endereço seguido de `/sso/oidc/callback`. Um caractere de
   diferença e o Google recusa a troca.
3. Copie o identificador e o segredo do cliente.
4. **No painel**, entre com a senha local e abra **Configurações**, na barra do
   cabeçalho.
5. Preencha, na aba OIDC:
   - *Provedor de identidade*: OIDC
   - *Endereço público do painel*: o seu endereço fixo, só esquema e host
   - *Emissor*: `https://accounts.google.com`
   - *Identificador* e *segredo do cliente*
   - *Domínios autorizados*: o domínio da sua empresa — **isto é obrigatório**.
     Sem ele, "entrar com o Google" significa que toda conta Google do planeta
     entra no seu painel.
6. Digite a **senha atual do painel** e salve. Ela é exigida além da sessão de
   propósito: quem rouba um cookie de oito horas não pode com isso apontar o
   painel a um provedor próprio e se pôr na lista de permissão.
7. Saia e confira que a tela de entrada agora mostra o formulário local **e** o
   botão do provedor.

Qualquer provedor que publique documento de descoberta funciona igual — Entra,
Okta, Authentik, Keycloak. Dois avisos vindos das conferências acima: o emissor
tem de bater caractere a caractere com o campo `issuer` do documento, e provedor
que não envia `email_verified` não passa, porque um painel que lê credenciais não
deve confiar num e-mail não confirmado.

### Onde mora o segredo

O segredo do cliente **nunca** vai para o banco de preferências, e nenhuma
renderização o devolve ao navegador — a tela diz apenas que existe um valor
guardado, e oferece um campo para substituí-lo. Salvar com esse campo em branco
mantém o valor atual.

Dois lugares, nesta ordem de precedência:

1. `OIDC_CLIENT_SECRET` no ambiente. Definida, o ambiente é a fonte da verdade e
   a tela trava o campo — a mesma regra que `DASHBOARD_PASSWORD` já segue.
2. Um arquivo `.sso_client_secret`, criado com modo `0600` ao lado da credencial
   de recuperação, dentro do diretório de dados (`DATA_DIR`, ou o diretório do
   banco do gateway).

Sem nenhum dos dois, o SSO não liga. Ele não liga em silêncio sem segredo, o que
poria um botão na tela levando a uma falha genérica.

## Quando o provedor cai

Nada aqui tranca você do lado de fora. Em ordem crescente de contundência:

1. **O formulário local fica enquanto o Login local estiver ligado**, com o
   seu usuário e senha.
2. **A credencial de recuperação continua valendo.** Veja [Authentication](Authentication.md).
3. **A porta não-HTML continua aberta.** `curl`, cron e monitoramento entram
   por Basic Auth, que nunca passa pelo SSO. Com o **Login local** desligado, ela
   aceita só a credencial de recuperação.
4. **O botão some sozinho.** A tela pergunta ao provedor pelo documento de
   descoberta; quando isso falha o botão simplesmente não é desenhado, e a falha
   fica memorizada por um minuto para que um provedor morto não faça cada tela de
   entrada esperar o tempo limite.
5. **O interruptor de emergência**: `SSO_DISABLED=1` no ambiente e suba o
   container de novo. Ele vence o banco sem tocar nele, então nada do que você
   configurou se perde quando a variável sair.
6. **Pela tela**: abra Configurações, ponha o provedor em *Desligado*, digite a
   senha do painel e salve.

Uma coisa que parece defeito e não é: "Sair" encerra só a sessão do **painel**.
A sua sessão no provedor continua de pé, então clicar de novo no botão volta sem pedir
senha. A saída federada não está implementada.

## As rotas

| Rota | Quem chama | Exige sessão |
|---|---|---|
| `/sso/oidc/iniciar` | o navegador, pela tela de entrada | não — é a sessão que ela existe para criar |
| `/sso/oidc/callback` | o navegador, voltando do provedor | não — mesmo motivo |
| `/sso/saml/iniciar` | o navegador, pela tela de entrada | não — mesmo motivo |
| `/sso/saml/acs` | o navegador, entregando a asserção do provedor | não — mesmo motivo |
| `/sso/saml/metadata` | o operador, para entregar a descrição do serviço ao provedor | sim |
| `/acoes/sso` | a tela de configuração | sim, **e ainda a senha atual do painel** |

As quatro públicas têm um teto próprio de tentativas por endereço, do tamanho do do
formulário de entrada, respondem 404 enquanto o SSO não estiver configurado e ligado, e
estão declaradas com o motivo em `tests/test_nada_sem_login.py`, que é a guarda
que recusa qualquer rota nova escapando da exigência de sessão. A página de outro site
que embute uma das quatro públicas recebe **403**, e nada é contado.

Dois detalhes que são decisão, e não acaso:

- O endereço de retorno enviado ao provedor nasce sempre do endereço público
  configurado, **nunca** do cabeçalho `Host` da requisição. O `Host` é escolhido
  por quem chama, e derivar dali o endereço de retorno é a definição de
  redirecionamento aberto.
- A volta responde **200 com uma página que recarrega para `/`**, e não um 302.
  Uma cadeia de redirecionamento iniciada em outro site não carrega o cookie
  `SameSite=Strict` no salto seguinte, então o 302 deixaria o operador na tela de
  entrada com uma sessão perfeitamente válida no bolso. Nenhum parâmetro da volta
  vira destino; ele é sempre `/`.

## SAML 2.0 no painel

O painel usa o extra `saml` do Python. Para ativá-lo no contêiner, execute na raiz:

```bash
docker build --build-arg ENABLE_SAML=1 -t 9rtksync:saml .
```

No serviço do sincronizador do Compose, use `image: 9rtksync:saml`. A imagem padrão mantém apenas a opção OIDC.

O [exemplo Keycloak em Docker](https://github.com/pathbit/9RTKSync/tree/main/examples/saml-keycloak) registra os três painéis de teste. Nesse exemplo, o descritor do realm está em `http://localhost:19557/realms/rtksync-lab/protocol/saml/descriptor`.

No Keycloak, crie um cliente SAML com o Entity ID do painel em `/sso/saml/metadata` e a URL de POST em `/sso/saml/acs`. Habilite a assinatura da resposta e da asserção, selecione NameID no formato e-mail e deixe a asserção sem criptografia. Desative **Client signature required** nesse cliente. O painel envia a AuthnRequest por HTTP-Redirect. Copie do descritor público do realm o Entity ID, a URL de SSO HTTP-Redirect e o certificado de assinatura. No painel, preencha esses campos, a URL base e a lista de e-mails ou domínios permitidos. O painel disponibiliza os metadados do SP a operadores autenticados.
