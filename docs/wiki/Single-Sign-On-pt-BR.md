# Entrada federada: entrar por um provedor de identidade

[English](Single-Sign-On.md) | Português (Brasil)

O painel sempre teve duas portas, e a entrada federada acrescenta uma terceira
forma de **criar uma sessão** — não uma terceira espécie de sessão. O cookie
entregue no fim do fluxo é exatamente o que o formulário local entrega hoje,
assinado pelo mesmo segredo de processo de `session.py`.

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
Tailscale — veja [Remote Access](Remote-Access-pt-BR.md).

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
| `/sso/oidc/start` | o navegador, pela tela de entrada | não — é a sessão que ela existe para criar |
| `/sso/oidc/callback` | o navegador, voltando do provedor | não — mesmo motivo |
| `/sso/saml/start` | o navegador, pela tela de entrada | não — mesmo motivo |
| `/sso/saml/acs` | o navegador, entregando a asserção do provedor | não — mesmo motivo |
| `/sso/saml/metadata` | o operador, para entregar a descrição do serviço ao provedor | sim |
| `/actions/sso` | a tela de configuração | sim, **e ainda a senha atual do painel** |

As quatro públicas têm um teto próprio de tentativas por endereço, do tamanho do do
formulário de entrada, respondem 404 enquanto o SSO não estiver configurado e ligado, e
estão declaradas com o motivo em `tests/test_nothing_without_login.py`, que é a guarda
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

O [exemplo Keycloak em Docker](https://github.com/pathbit/9RTKSync/blob/main/examples/saml-keycloak/README.pt-BR.md) registra os três painéis de teste. Nesse exemplo, o descritor do realm está em `http://localhost:19557/realms/rtksync-lab/protocol/saml/descriptor`.

No Keycloak, crie um cliente SAML com o Entity ID do painel em `/sso/saml/metadata` e a URL de POST em `/sso/saml/acs`. Habilite a assinatura da resposta e da asserção, selecione NameID no formato e-mail e deixe a asserção sem criptografia. Desative **Client signature required** nesse cliente. O painel envia a AuthnRequest por HTTP-Redirect. Copie do descritor público do realm o Entity ID, a URL de SSO HTTP-Redirect e o certificado de assinatura. No painel, preencha esses campos, a URL base e a lista de e-mails ou domínios permitidos. O painel disponibiliza os metadados do SP a operadores autenticados.
