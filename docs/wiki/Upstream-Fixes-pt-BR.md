# Correções no upstream

[English](Upstream-Fixes.md) | Português (Brasil) | [Español](Upstream-Fixes-es.md)

Parte do que este sincronizador contorna são bugs nos próprios gateways. Nesses casos, a correção
pertence ao upstream — um contorno num sidecar só ajuda quem roda o sidecar.

Esta página acompanha o que foi achado e o que foi enviado.

---

## 9Router — `expiresAt` em epoch numérico desligava em silêncio a renovação OAuth

**PR no upstream:** [decolua/9router#3997](https://github.com/decolua/9router/pull/3997)

O `parseTimeMs()` em `open-sse/services/oauthCredentialManager.js` aceitava um `number` e qualquer
coisa que o `Date` consiga interpretar — mas um epoch numérico **em forma de string** caía no ramo
do `Date`, onde é um Invalid Date:

```js
new Date("1789012345678").getTime()  // NaN  -> parseTimeMs devolve null
```

Uma validade `null` desliga **os dois** caminhos de renovação proativa:

| Ponto de chamada | Efeito |
| :--- | :--- |
| `shouldRefreshCredentials()` | `expiresAtMs !== null` é falso — a renovação na hora do pedido nunca dispara. |
| `selectConnectionsNeedingRefresh()` | `if (expiresAtMs === null) continue;` — a varredura em segundo plano pula a conexão. |

A conexão então fica com um access token vencido e responde 401 até o usuário se autenticar de novo
à mão. É o mesmo sintoma visível da issue #2546 do upstream ("a sessão morre 40-45 min depois do
login"), alcançado por um formato de entrada diferente.

**De onde vem esse formato:** as rotas de importação em lote gravam o valor informado pelo usuário
como veio — `grok-cli/bulk-import/route.js:77`, `codex/bulk-import/route.js:97`,
`kiro/import-cli-proxy/route.js:20` — enquanto `lib/oauth/kiroExternalIdp.js` já normaliza para
ISO. A convenção existia; o parser só não aceitava o que essas rotas conseguiam gravar.

**Correção:** o `parseTimeMs()` converte strings numéricas usando a mesma heurística de segundos ou
milissegundos que já aplicava a números, e passa a ser exportado para o `normalizeExpiresAt()`
reaproveitar — um epoch já gravado se corrige sozinho para ISO na próxima renovação.

**O que o sincronizador faz hoje:** a cada varredura ele reescreve um `expiresAt` guardado como
número ou como string numérica em texto ISO 8601, para que o gateway volte a renovar aquela linha
com ou sem a correção no upstream.

---

## OmniRoute — validade em epoch numérico quebrava o health check de token

**PR no upstream:** [cheaper-inference/OmniRoute#13444](https://github.com/cheaper-inference/OmniRoute/pull/13444)

`provider_connections.expires_at` / `token_expires_at` são colunas **TEXT**, então um epoch sempre
volta como string. O `getEffectiveTokenExpiryMs()` ia direto ao `new Date()`:

```ts
new Date("1789012345678").getTime()  // NaN
new Date(1789012345).getTime()       // 1970-01-21 — segundos lidos como milissegundos
```

A função auxiliar irmã logo abaixo, `getCopilotTokenExpiryMs()`, já tratava os dois formatos
numéricos. O caminho principal das conexões nunca recebeu o mesmo tratamento.

Dois modos de falha em `checkConnection()`:

1. **String numérica → nunca renovada.** `NaN` → `0` → `hasKnownExpiry` falso → `isAboutToExpire`
   falso. Para um provedor com rotação (`codex`, `claude`, `kiro`, `openai`, …),
   `shouldRefreshByInterval` também é falso, então
   `if (!isAboutToExpire && !shouldRefreshByInterval) return;` sai cedo em toda varredura. A
   renovação guiada pela validade, que o comentário ao redor diz preferir, fica desligada em
   silêncio.
2. **Epoch em segundos como número → um laço de renovação.** Lido como milissegundos, ele cai em
   1970, então `isAboutToExpire` é sempre verdadeiro e *toda* varredura renova a conexão —
   queimando rotações de refresh token de uso único.

**Correção:** extrair o tratamento de número e string para um único `parseTokenExpiryMs()`
exportado e passar os dois pontos de chamada por ele.

**O que o sincronizador faz hoje:** o OmniRoute é o gateway do projeto irmão; o que o OmniRTKSync
grava está descrito abaixo.

---

## O que corrigimos do nosso lado

O [OmniRTKSync](https://github.com/pathbit/OmniRTKSync) gravava `expires_at` como string numérica
e `test_status = 'ok'`, que o OmniRoute não trata como saudável; agora grava ISO 8601 e `'active'`.
O 9RTKSync até a 1.0.4 reescrevia todo `expiresAt` como número, que as reescritas do gateway em Go
e Rust não conseguem ler; agora grava texto ISO 8601 com milissegundos e `Z`, e não toca em texto
que já traz fuso (veja [Variantes de gateway](Gateway-Variants-pt-BR.md)).
