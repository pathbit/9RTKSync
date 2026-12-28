# Arquitetura

[English](Architecture.md) | Português (Brasil) | [Español](Architecture-es.md)

O 9RTKSync é um sidecar. Ele compartilha o arquivo SQLite do 9Router por um volume do Docker e
conserta o estado que o gateway guarda sobre as próprias conexões.

```
        ┌───────────────────────────────┐
        │  pasta do host (ro)           │
        │  ~/.gemini, ~/.config/…       │
        └───────────────┬───────────────┘
                        │ descoberta
                        ▼
 ┌────────────┐   ┌───────────┐    volume comum   ┌──────────────┐
 │ navegador  │──►│ 9RTKSync  │◄─────────────────►│ data.sqlite  │
 │  :9091     │   │  :9090    │                   │ providerConn │
 └────────────┘   └─────┬─────┘                   └──────▲───────┘
                        │ sondagem HTTP                  │
                        ▼                                │
                  ┌───────────┐                          │
                  │  9Router  │──────────────────────────┘
                  │  :20128   │
                  └───────────┘
```

---

## Módulos

| Módulo | Responsabilidade |
| :--- | :--- |
| `cli.py` | Leitura dos argumentos, inicialização do log e da credencial de recuperação, pontos de entrada. |
| `daemon.py` | `SyncEngine.sync_all()` — uma passada completa por todas as conexões. |
| `cron.py` | Agendador em segundo plano; guarda o histórico por ciclo com as ações que cada um produziu. |
| `gateway.py` | Tudo que sabe o que ESTE gateway guarda e onde: leituras e escritas no SQLite em `providerConnections` e `combos`, o catálogo de modelos por HTTP e a emenda `load_dashboard_data()`. |
| `identity.py` | O único arquivo que pode diferir entre os painéis irmãos: nome, gateway, paleta, ícone, portas, nomes de cookie. |
| `models.py` | `ConnectionRecord` e as propriedades derivadas (`is_oauth`, `is_local`, `remaining_seconds`, `health_status`). |
| `normalizer.py` | Autocorreção do formato das credenciais e remoção de travas antigas. |
| `discovery.py` | Encontra credenciais de provedores no sistema de arquivos do host. |
| `providers/` | Um handler por família de credencial: Google, OAuth genérico, chave de API, local. |
| `combos.py` | Mantém os combos de fallback registrados; um combo só é gravado quando mudou, e `COMBOS_SYNC_ENABLED=0` desliga isso. |
| `web.py` | Servidor HTTP, roteamento, ações. |
| `render.py` | Renderização do HTML no servidor. |
| `i18n.py`, `prefs.py` | Idioma da interface e a persistência dele em SQLite. |
| `auth.py`, `logs.py` | Regras de credencial e o log persistente em arquivo. |
| `legacy.py` | Rotas, campos de formulário, parâmetros de consulta e marcas de log antigos que ainda são aceitos. |

---

## Uma passada de sincronização

O `SyncEngine.sync_all()` primeiro recusa um banco que não pode usar (veja
[Variantes de gateway](Gateway-Variants-pt-BR.md#gateways-não-suportados-ou-que-não-podem-ser-usados)). Depois,
para cada conexão:

1. **Autocorrige o formato.** O `normalize_connection_data()` reescreve um `expiresAt` guardado como
   número, string numérica ou texto sem fuso como texto ISO 8601 com milissegundos e
   `Z`, deriva o valor de `expiresIn` quando ele falta, descarta um
   `rateLimitedUntil` vencido (zerando o `backoffLevel`) e remove as entradas `modelLock_*`
   vencidas. Uma trava em curso não é mexida.
2. **Escolhe um handler.** Vence o primeiro provedor cujo `can_handle()` casar. Uma conexão cuja
   credencial o gateway cifrou em repouso não recebe nenhum: ela é só monitorada.

   | Handler | Casa com |
   | :--- | :--- |
   | `GoogleProvider` | Antigravity, Gemini CLI |
   | `GenericOAuthProvider` | Claude, Copilot, Codex, Kiro, Windsurf e outras famílias OAuth |
   | `ApiKeyProvider` | Chaves de API estáticas |
   | `LocalProvider` | Ollama, vLLM, LM Studio, compatíveis com OpenAI, qualquer `baseUrl` local |

3. **Renova ou sonda.** O `GoogleProvider` renova quando a validade restante cai abaixo de
   `REFRESH_MARGIN`, quando a conexão carrega um erro ou quando há uma trava de rate limit em curso —
   nesse caso no máximo uma vez por hora, e a renovação deixa a trava onde está. O
   `GenericOAuthProvider` renova dentro da margem quando a conexão carrega um `clientId` e o
   endpoint de token é conhecido; caso contrário, a renovação do próprio gateway continua no
   comando. O `LocalProvider` consulta o catálogo de modelos da instância. O `ApiKeyProvider`
   pergunta ao provedor se a chave ainda é aceita.
4. **Grava de volta.** Só quando algo mudou, e só enquanto a linha ainda contém o que foi lido no
   começo do ciclo: uma linha que o gateway reescreveu nesse meio-tempo fica para o próximo.

Uma linha que não possa ser lida ou tratada é informada e não interrompe o ciclo para as outras.

Os combos de fallback são sincronizados duas vezes: antes da primeira conexão, a partir do que o
banco tem naquele momento, e depois da última, para que uma conta recusada num ciclo saia dos
combos nesse mesmo ciclo.

Toda ação é registrada duas vezes: no log em arquivo e na entrada do ciclo que o botão **Logs** do
painel mostra.

---

## Descoberta de credenciais no host

O `HostDiscoveryEngine` varre o ponto de montagem do host, somente leitura, em busca de arquivos de
credencial de provedores — tokens do Antigravity e do Gemini CLI em `~/.gemini/` e
`~/.config/antigravity/`, além de qualquer caminho indicado em `ANTIGRAVITY_TOKEN_PATH`. Um refresh
token mais novo achado no host é promovido para a conexão do gateway da mesma conta (mesmo e-mail
ou mesmo refresh token), e é isso que permite a um `gemini auth login` local consertar uma conta
antiga no gateway. Um login do Antigravity não é usado numa conta do Gemini CLI, nem o contrário.
Uma chave de API do host é comparada e informada, nunca gravada.

---

## Interoperar com o formato do gateway

O sincronizador e o gateway compartilham um banco, então precisam concordar sobre o formato dos
valores. Duas convenções importam:

- **`expiresAt`.** O 9Router guarda o estado da conexão numa coluna JSON `data`. O 9RTKSync grava
  texto ISO 8601 com milissegundos e `Z`, o formato que todas as variantes testadas leem: as
  reescritas em Go e em Rust só leem texto RFC 3339 e param de renovar uma linha cuja validade seja
  um número.
- **`testStatus`.** `"ok"` e `"active"` são lidos como saudável; `"active"` é o que dispara o reset
  do estado de saúde do próprio gateway. Uma chave que o provedor recusou é gravada como `error`, a
  palavra que o teste de conexão do próprio gateway grava; uma instância local que não respondeu é
  gravada como `unreachable`; o que a sondagem achou vai em `credentialState`, que só o
  sincronizador lê. Medido no 9Router 0.6.5: pedidos de chat ainda chegam a uma conta em `error`,
  mas os modelos dela saem da parte viva de `/v1/models` do gateway, e é por isso que a sondagem
  local, feita a partir da rede do sincronizador, não grava essa palavra. Lido no código-fonte, não
  medido: o 9RouterX e o 9router-rs não escolhem contas pelo `testStatus`; o 9router-go só estaciona
  o valor exato `reauth_required`.

O projeto irmão trabalha com um esquema relacional em que o mesmo campo é uma coluna TEXT, e as
regras são diferentes. Errar isso desliga em silêncio a renovação proativa do gateway — veja
[Correções no upstream](Upstream-Fixes-pt-BR.md).

---

## Camada web

- `ThreadingHTTPServer` com `daemon_threads`, para que um pedido lento não bloqueie a sondagem de
  saúde.
- A sondagem do gateway fica em cache por 30 s, então `/healthz` não custa uma chamada HTTP de
  saída a cada pedido.
- Desconexões do cliente (`BrokenPipe`, `ConnectionReset`, `ConnectionAborted`) são engolidas;
  erros de verdade ainda chegam ao handler padrão.
- Toda página é montada por `render.py` com os dados já embutidos — o banco nunca sai do processo
  do servidor.
- As ações são POST-Redirect-GET em `/actions/*`.

---

## Estado que pertence ao sincronizador

Gravado ao lado do banco (ou em `DATA_DIR`), nunca dentro do esquema do gateway:

| Arquivo | Conteúdo |
| :--- | :--- |
| `ui_prefs.sqlite` | Idioma da interface, credenciais definidas pela tela (com hash), configuração da entrada federada. |
| `.dashboard_recovery` | Hash de recuperação de emergência, modo `0600`. |
| `.sso_client_secret` | Segredo do cliente OIDC digitado na tela, modo `0600`. |
| `.dashboard_auth.json` | Deixado por versões antigas; é lido até a próxima troca de senha e então removido. |
| `logs/9rtksync.log` | Log persistente com rotação. |
