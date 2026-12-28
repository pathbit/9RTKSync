# Painel

[English](Dashboard.md) | Português (Brasil) | [Español](Dashboard-es.md)

O painel é **renderizado no servidor**. O HTML chega com os dados já embutidos; o navegador nunca
consulta o banco SQLite, e a página funciona com JavaScript desligado. jQuery e Bootstrap só dão
conforto — os modais, o menu suspenso e a desativação de um botão depois do clique.

Fica em **http://localhost:9091** (porta interna 9090), atrás da tela de login (veja
[Autenticação](Authentication-pt-BR.md)).

---

## Disposição

| Seção | O que mostra |
| :--- | :--- |
| Aviso de segurança | Só enquanto nenhuma senha foi definida, na tela ou em `DASHBOARD_PASSWORD`. |
| Cartões de métricas | Total de conexões, contas OAuth, chaves de API, combos registrados. |
| Cartão do gateway | URL do gateway, status HTTP, latência, resumo do banco, **Testar conexão**. |
| Cartão do agendador | Estado, próxima execução, tokens renovados, último resultado, **Logs**. |
| Tabela de conexões | Provedor, nome, tipo, saúde, validade restante, última renovação e um botão de **detalhes** que abre o modal de cada conexão. |
| Chaves virtuais | As chaves que o próprio gateway emitiu (`apiKeys`), com a data de emissão e se o gateway ainda as aceita. O material da chave nunca é lido nem desenhado na tela. |
| Modelos cadastrados | O catálogo que o gateway publica em `/v1/models`, menos os combos. Status, validade restante e última renovação são **herdados** da conexão que serve cada modelo — um modelo não tem saúde própria. |
| Combos de resiliência | Combos registrados e a cascata de modelos de cada um. |

Os seis cartões abaixo das métricas são os mesmos, na mesma ordem, nos três painéis RTKSync.
Quando este gateway não tem dados para um deles, o cartão continua lá e diz por quê.

O catálogo de modelos é o único cartão que vem de HTTP e não do SQLite: o
gateway 9Router monta `/v1/models` na hora do pedido, a partir do registro estático de
provedores dele mais as conexões ativas, então não há tabela para ler. A leitura é autenticada
com uma chave que o próprio gateway emitiu; sem chave ativa, o cartão diz isso em vez
de afirmar que o catálogo está vazio. Um gateway que guarda só o hash das próprias chaves precisa de
`ROUTER_API_KEY`: veja [Variantes de gateway](Gateway-Variants-pt-BR.md#o-catálogo-de-modelos-e-router_api_key).

---

## Atualização da tela

Cada controle é uma requisição HTTP de verdade que redireciona de volta para a página recém
renderizada (POST-Redirect-GET), então o que você vê depois de uma ação é o estado novo, nunca um
em cache.

| Controle | Efeito |
| :--- | :--- |
| **Sincronizar agora** | Roda um ciclo completo do agendador (`POST /actions/cron`) e informa o que mudou. |
| **Testar conexão** | Invalida o cache de 30 s da sondagem e chama o gateway de verdade. |
| **Configurações** | Abre a tela de entrada federada (`POST /actions/sso`), que pede a senha atual do painel além da sessão. Veja [Entrada federada](Single-Sign-On-pt-BR.md). |

A página é servida com `Cache-Control: no-store, must-revalidate`, então recarregar no navegador
sempre chega ao servidor.

---

## Diagnóstico da renovação

Cada conexão diz por que foi ou não renovada, no modal de **detalhes** dela (o botão no fim da
linha):

| Diagnóstico | Significado |
| :--- | :--- |
| `Fora da margem de 15 min: renovação prevista em ~9 min` | Saudável. O token ainda está longe de vencer. |
| `Dentro da margem de 15 min: será renovada na próxima varredura` | A renovação está na hora e vai acontecer. |
| `Token expirado: renovação será tentada na próxima varredura` | Passou do prazo — confira os logs do agendador se persistir. |
| `Sem expiração registrada: será renovada na próxima varredura` | O gateway não guardou validade. |
| `A validade gravada não pode ser lida` | O valor guardado não é uma data; a linha mostra `Validade ilegível`. |
| `Chave estática: não expira, nada a renovar` | Provedor de chave de API. |
| `Credencial cifrada pelo gateway: apenas monitorada` | Linha com cofre ou cifrada em repouso. |
| `Instância local respondeu com 4 modelo(s)` | Provedor local, acessível. |
| `Instância local não respondeu ao catálogo de modelos` | Provedor local fora do ar. |

Para uma chave estática ou uma instância local, a coluna **Última renovação** e o modal de detalhes
mostram quando o resultado da verificação foi registrado pela última vez (`Resultado registrado`).
Uma chave é registrada a cada verificação. Uma instância local só é registrada quando o resultado
muda, então para ela o horário é o da última mudança, não o do último ciclo.

A margem vem de `REFRESH_MARGIN`.

---

## Logs do agendador

**Logs**, no cartão do agendador, abre o histórico por ciclo. Cada entrada se expande nas ações que
aquele ciclo produziu — renovações, autocorreções, erros de provedor. Um ciclo que falhou é marcado
em vermelho, na lista e com um selo no próprio botão.

Um ciclo sem nada a fazer aparece exatamente assim, em vez de uma tela vazia que você teria de
interpretar.

O histórico em memória guarda os últimos ciclos; o registro durável é o log em arquivo
(veja [Logs](Logging-pt-BR.md)).

---

## Idioma

Instalações novas começam em **English**; **Português** e **Español** estão no menu de bandeiras.
Uma instalação atualizada da 1.1.0 em que ninguém tinha escolhido um idioma continua em português.
A escolha é salva em `ui_prefs.sqlite`, um banco do próprio sincronizador, nunca no banco do
gateway; o navegador guarda uma cópia num cookie e no armazenamento dele. Uma tradução que falte
cai no inglês.

---

## Provedores locais

Uma instância Ollama, vLLM ou LM Studio é reconhecida como **Local**, mesmo com uma chave de API de
fachada, e a linha dela traz o `baseUrl` e
os modelos que a instância de fato serve, descobertos por `/api/tags` ou `/v1/models`.

Uma conexão é **Local** quando o `baseUrl` dela é um destes:

- `localhost`, `127.0.0.1`, `0.0.0.0`, `::1`, `host.docker.internal` ou um nome `.local`;
- um nome de host de uma palavra só, como um serviço do Docker (`http://ollama:11434`), quando a
  conexão não carrega chave nem token. Com um deles, a conexão é verificada como qualquer outra
  chave.

Qualquer outro endereço, inclusive um IP da LAN, não é sondado: a linha fica `Desconhecido`, a
menos que o teste do próprio gateway a tenha marcado como ativa, e o log diz por quê.

Uma instância que para de responder mostra o selo **Inacessível**, em vez de ser dada como
saudável.

---

## Segurança

Nenhum access token, refresh token ou chave de API é renderizado. Publique a porta só em
`127.0.0.1`; veja [Autenticação](Authentication-pt-BR.md#reforço-de-segurança).

---

## Endpoints JSON

Mantidos para automação; o próprio painel não os usa.

| Endpoint | Método | Função |
| :--- | :--- | :--- |
| `/healthz` | GET | Sondagem de saúde sem autenticação: `200 OK`, `503 DATABASE_NOT_READY` ou `503 ROUTER_SERVICE_UNREACHABLE`. [O que cada um significa](Troubleshooting-pt-BR.md#healthz-responde-503). |
| `/api/status` | GET | Estado completo em JSON. `status` é sempre `online`; `gatewayReachable` é `true`, `false` ou `null` quando nenhum endereço de gateway está configurado. |
| `/api/cron-status` | GET | Estado e histórico do agendador. |
| `/api/sync` | POST | Dispara uma passada de sincronização. |
| `/api/cron-run` | POST | Dispara um ciclo do agendador. |
