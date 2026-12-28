# Entrada federada: entrar por um provedor de identidade

[English](Single-Sign-On.md) | Português (Brasil) | [Español](Single-Sign-On-es.md)

**Provedores OIDC privados.** Por padrão, o painel se conecta diretamente a endereços HTTPS públicos. Para um provedor interno, defina `OIDC_PRIVATE_ORIGINS` no ambiente do serviço com as origens exatas separadas por vírgulas (por exemplo, `https://idp.interno:8443`). Inclua o protocolo e a porta explícita, sem o caminho. Reinicie o serviço antes do teste. HTTP só é aceito em origens de loopback listadas explicitamente.

O painel sempre teve duas portas, e a entrada federada acrescenta uma terceira
forma de *criar uma sessão* — não um terceiro tipo de sessão. O cookie entregue
no fim do fluxo federado é byte a byte o que o formulário local entrega hoje,
assinado pelo mesmo segredo por processo em
[`src/nine_rtksync/session.py`](https://github.com/pathbit/9RTKSync/blob/main/src/nine_rtksync/session.py).

> **É opcional, e começa desligada.** Sem nada configurado, o painel se comporta
> exatamente como hoje: a tela de login é a mesma, e as rotas `/sso/` respondem
> 404 como qualquer rota que não existe.

---

## O que está implementado, e o que não está

| | Situação |
|---|---|
| Entrada por OIDC (descoberta, PKCE, troca do código, userinfo, lista de permissão) | **Implementada**, sem dependência externa |
| Aba de configuração do SAML2 | Disponível na build opcional com SAML |
| Entrada por SAML2 (validação da asserção) | Valida respostas assinadas com a dependência opcional `python3-saml` |
| Saída federada (single logout) | **Fora de escopo** |

A dependência opcional cuida da canonicalização do XML e da verificação da assinatura.

---

## A regra, de ponta a ponta

1. A tela de login mantém o formulário local de usuário e senha, a menos que o
   **Login local** esteja desligado. Deixe-o ligado, para que um provedor de
   identidade fora do ar não tranque você fora do navegador.
2. Quando a entrada federada está configurada **e** o documento de descoberta do
   provedor responde, a tela também desenha um **link** (nunca um formulário: a
   política de conteúdo do próprio painel declara `form-action 'self'`, e um
   formulário apontando para fora é bloqueado pelo navegador sem erro visível).
3. O navegador envia ao provedor o desafio PKCE, o `state` e o `nonce`. O painel
   guarda o verificador, o `state` e o `nonce` em memória por até dez minutos. O cookie
   de `/sso/` contém apenas um identificador aleatório assinado de uso único.
4. No retorno, antes de qualquer sessão ser criada, o painel confere, parando na
   primeira falha: a assinatura do cookie de estado; o `state`; a presença do
   código de autorização; a troca do código no provedor; depois `iss`, `aud`,
   `azp`, `exp`, `iat` e `nonce` do token de identidade; depois o identificador
   da conta lido do endpoint de informações do usuário contra o do token; depois
   o `email_verified`; depois a lista de permissão.
5. Só então o cookie de sessão é emitido, para o principal `sso:<e-mail>`. Um
   nome de usuário local nesse formato é recusado quando as credenciais do
   painel são salvas.
   A lista de permissão é lida de novo a cada pedido: tirar uma pessoa dela, ou desligar a entrada federada, encerra na hora a sessão que essa pessoa tinha aberta.
6. Toda falha mostra **uma** mensagem. Distinguir "state errado" de "e-mail não
   autorizado" conta ao atacante até onde ele chegou; o detalhe vai para o log
   interno, que nunca carrega o código nem token algum.

---

## Configurando no Google (um exemplo completo)

**Antes de tudo**: a entrada federada precisa de um **endereço público fixo**. Um
quick tunnel ganha um endereço novo a cada subida, e o endereço de retorno que
você cadastrou no provedor deixa de bater no momento em que ele muda — toda
entrada passa a falhar com um erro do lado do provedor que você não consegue
corrigir daqui. Use um túnel nomeado ou o Tailscale. Veja
[Acesso remoto](Remote-Access-pt-BR.md).

1. **No console do Google Cloud**, crie um cliente OAuth do tipo *Web
   application*.
2. Acrescente o **URI de redirecionamento autorizado**. O painel mostra a linha
   exata a copiar, pelo botão Configurações, depois que você preenche o endereço
   público; é o seu endereço público seguido de `/sso/oidc/callback`. Um
   caractere de diferença e o Google recusa a troca.
3. Copie o identificador do cliente e o segredo do cliente.
4. **No painel**, entre com a senha local e abra **Configurações** na barra do
   cabeçalho.
5. Preencha, na aba OIDC:
   - *Habilitar OpenID Connect (OIDC)*: ligado
   - *Endereço público do painel*: o seu endereço fixo, só esquema e host
   - *Emissor (issuer)*: `https://accounts.google.com`
   - *Identificador do cliente* e *Segredo do cliente*
   - *Domínios autorizados*: o domínio da sua empresa — **isto é obrigatório**.
     Sem ele, "entrar com o Google" significa que toda conta Google do planeta
     consegue entrar no seu painel.
6. Digite a sua **senha atual do painel** e salve. A senha é exigida além da
   sessão de propósito: quem rouba um cookie de sessão de oito horas não pode
   conseguir apontar o painel para um provedor de identidade próprio e se pôr na
   lista de permissão.
7. Saia e confira que a tela de login agora mostra o formulário local e o botão
   do provedor.

Qualquer provedor que publique um documento de descoberta funciona do mesmo jeito
— Microsoft Entra, Okta, Authentik, Keycloak. Duas observações vindas das
conferências acima: o emissor tem de bater com o campo `issuer` do documento de
descoberta caractere a caractere, e provedores que omitem o `email_verified` não
passam, porque um painel que lê credenciais vivas não deve confiar num e-mail não
confirmado.

### Onde fica o segredo

O segredo do cliente **nunca** vai para o banco de preferências, e carregar uma
página nunca o devolve ao navegador — a tela só diz que há um valor guardado e
oferece um campo para substituí-lo. Salvar com esse campo vazio mantém o valor
atual.

Dois lugares, nesta ordem de precedência:

1. `OIDC_CLIENT_SECRET` no ambiente. Quando ela está definida, o ambiente é a
   fonte da verdade e a tela trava o campo — a mesma regra que
   `DASHBOARD_PASSWORD` já segue.
2. Um arquivo chamado `.sso_client_secret`, criado com modo `0600` ao lado da
   credencial de recuperação, dentro do diretório de dados (`DATA_DIR`, ou o
   diretório do banco do gateway).

Se nenhum dos dois existe, a entrada federada não liga. Ela não liga quietinha
sem segredo, o que poria na tela de login um botão que leva a uma falha genérica.

---

## Quando o provedor cai

Nada aqui deixa você preso do lado de fora do painel. Em ordem crescente de
contundência:

1. **O formulário local continua enquanto o Login local estiver ligado**, com o
   usuário e a senha do painel.
2. **A credencial de recuperação continua funcionando.** Veja [Autenticação](Authentication-pt-BR.md).
3. **A porta não HTML continua aberta.** `curl`, cron e monitoramento entram com
   Basic Auth, que nunca passa pela entrada federada. Com o **Login local**
   desligado, ela aceita somente a credencial de recuperação.
4. **O botão some sozinho.** A tela de login pede ao provedor o documento de
   descoberta; quando isso falha, o botão simplesmente não é desenhado, e a
   falha é lembrada por um minuto, para que um provedor fora do ar não faça cada
   tela de login esperar um tempo limite.
5. **O interruptor de emergência**: defina `SSO_DISABLED=1` no ambiente e suba o
   contêiner de novo. Ele vence o banco sem tocar nele, então nada do que você
   configurou se perde quando você tira a variável.
6. **Pela tela**: abra Configurações, desligue **Habilitar OpenID Connect (OIDC)**, digite a
   senha do painel e salve.

Uma coisa que parece bug e não é: sair encerra somente a sessão do **painel**. A
sua sessão no provedor de identidade continua aberta, então clicar de novo no
botão do provedor volta a entrar sem pedir senha. A saída federada não está
implementada.

---

## As rotas

| Rota | Quem chama | Exige sessão |
|---|---|---|
| `/sso/oidc/start` | o navegador, pela tela de login | não — é a sessão que ela existe para criar |
| `/sso/oidc/callback` | o navegador, voltando do provedor | não — mesmo motivo |
| `/sso/saml/start` | o navegador, pela tela de login | não — mesmo motivo |
| `/sso/saml/acs` | o navegador, entregando a asserção do provedor | não — mesmo motivo |
| `/sso/saml/metadata` | o operador, para entregar a descrição do serviço ao provedor | sim |
| `/actions/sso` | a tela de configurações | sim, **mais a senha atual do painel** |

As quatro públicas compartilham um teto próprio de tentativas por endereço, do
tamanho do teto do formulário de login, respondem 404 enquanto a entrada federada
não está configurada e ligada, e estão declaradas com o motivo em
`tests/test_nothing_without_login.py`, que é a guarda que recusa qualquer rota
nova que escape da exigência de sessão. Uma página de outro site que embute uma
das quatro públicas recebe **403**, e nada é contado.

Dois detalhes que são decisão, não acaso:

- O endereço de retorno enviado ao provedor é sempre montado a partir do endereço
  público configurado, **nunca** do cabeçalho `Host` do pedido. O `Host` é
  escolhido por quem chama, e derivar o endereço de retorno dele é a própria
  definição de redirecionamento aberto.
- O callback responde **200 com uma pequena página que recarrega para `/`**, não
  um 302. Uma cadeia de redirecionamentos que começou em outro site não leva um
  cookie `SameSite=Strict` no salto seguinte, então um 302 deixaria o operador na
  tela de login com uma sessão perfeitamente válida na mão. Nenhum parâmetro do
  retorno é usado como destino; é sempre `/`.

---

## SAML 2.0

O painel usa o extra `saml` do Python. Construa o contêiner com o extra a partir da raiz do repositório.

```bash
docker build --build-arg ENABLE_SAML=1 -t 9rtksync:saml .
```

Defina `image: 9rtksync:saml` no serviço do sincronizador no Compose. A imagem padrão oferece OIDC.

O [exemplo de Keycloak em Docker](https://github.com/pathbit/9RTKSync/blob/main/examples/saml-keycloak/README.pt-BR.md) registra os três painéis de teste. Nesse exemplo, o descritor do realm fica em `http://localhost:19557/realms/rtksync-lab/protocol/saml/descriptor`.

No Keycloak, crie um cliente SAML com o Entity ID do painel em `/sso/saml/metadata` e o endpoint de POST em `/sso/saml/acs`. Habilite a assinatura tanto da resposta quanto da asserção, use um NameID no formato e-mail e deixe a asserção sem criptografia. Desative **Client signature required** nesse cliente. O painel envia a AuthnRequest por HTTP-Redirect. Copie do descritor do realm o Entity ID do IdP, a URL de SSO por HTTP-Redirect e o certificado de assinatura. Informe-os no painel junto com a URL base e a lista de e-mails ou domínios autorizados. Operadores autenticados podem baixar os metadados do SP.
