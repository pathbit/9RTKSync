# Variantes de gateway

[English](Gateway-Variants.md) | Português (Brasil) | [Español](Gateway-Variants-es.md)

O 9RTKSync abre o arquivo SQLite do gateway para leitura e escrita (tabelas `providerConnections`,
`combos` e `apiKeys`) e só chama o gateway por HTTP para saber se ele responde e para ler
`GET /v1/models`. Um fork ou uma reescrita funciona quando mantém esse arquivo, essas tabelas e o
mesmo JSON dentro de `providerConnections.data`, e quando o usuário do contêiner do sincronizador
consegue escrever no arquivo.

## Compatibilidade

"Como documentado" quer dizer o [`docker-compose.example.yml`](https://github.com/pathbit/9RTKSync/blob/main/docker-compose.example.yml)
só com a `image` do gateway trocada.

| Gateway | Tipo | Testado | Resultado | O que definir |
| :--- | :--- | :--- | :--- | :--- |
| `decolua/9router` | O original | `decolua/9router:0.6.5` | Funciona como documentado | Nada. `REQUIRE_API_KEY` e `REQUIRE_LOGIN` não têm efeito nele: decidem os ajustes `requireLogin` e `requireApiKey` do próprio gateway, ligados os dois num volume novo ([Acesso remoto](Remote-Access-pt-BR.md)) |
| `mhiqrambg/9router-mibp-version` | Fork em JavaScript | `mhiqrambhrng/9router-mibp-version:2.0.0` | Funciona como documentado | Nada |
| `Vanszs/VansRouter` | Fork em JavaScript | `ghcr.io/vanszs/vansrouter:latest` (0.93.1) | Funciona como documentado | Nada. O `/v1/models` dele não lista combos |
| `techysy/10router` | Fork em JavaScript que cifra credenciais em repouso (`enc:v1:`) | `ghcr.io/techysy/10router:latest` (1.8.8) | Funciona como documentado; credenciais cifradas são [só monitoradas](#limites-que-nenhuma-configuração-muda) | Nada |
| `vibecoder11200/9router` | Fork em JavaScript que guarda só a máscara e o hash das próprias chaves | `vibecoder11200/9router:0.6.99` | Funciona como documentado | `ROUTER_API_KEY`, para o [catálogo de modelos](#o-catálogo-de-modelos-e-router_api_key) |
| `giienew/9router-pro` | Fork em JavaScript: toda credencial cifrada, chaves guardadas como hash `sha256:` | npm `9router-pro` 0.5.109-pro.41 numa imagem construída localmente (nenhuma é publicada) | Funciona com configuração; as credenciais são só monitoradas | Veja [O que definir](#o-que-definir) |
| `yanstd888/9routerx` (9RouterX) | Reescrita em Go | `ghcr.io/yanstd888/9routerx:1.13.0` | Funciona com configuração | Veja [O que definir](#o-que-definir) |
| `luqman-v1/9router-go` | Reescrita em Go | `luqmenul/9router-go:1.9.20` | Funciona com configuração | Veja [O que definir](#o-que-definir) |
| `zakirkun/9router-rs` | Reescrita em Rust | `ghcr.io/zakirkun/9router-rs:0.6.4` | Funciona com configuração | Veja [O que definir](#o-que-definir) |
| `nightwalker89/n9router` | Fork em JavaScript que guarda o estado em `db.json`, sem SQLite | `nightwalker8x/n9router:0.4.70` | Não suportado | Nada: veja [Gateways não suportados](#gateways-não-suportados-ou-que-não-podem-ser-usados) |

## O que definir

Cada bloco traz só as linhas que diferem do `docker-compose.example.yml`. Gateway sem bloco não
precisa de nenhuma. Em qualquer gateway, `COMBOS_SYNC_ENABLED=0` deixa os combos do gateway como
estão ([Configuração](Configuration-pt-BR.md)).

### 9RouterX

```yaml
  9rtk-router:
    image: ghcr.io/yanstd888/9routerx:1.13.0
    environment:
      - DATA_DIR=/data
      - HOST=0.0.0.0
      - PORT=20128
    volumes:
      - 9router_data:/data

  9rtk-sync:
    user: "10001:10001"
    volumes:
      - 9router_data:/data
      - ${HOME}:/host:ro
    environment:
      - DB_PATH=/data/db/data.sqlite
      - DATA_DIR=/data/9rtksync
      - LOG_DIR=/data/9rtksync/logs
```

- O gateway roda como `10001:10001` e guarda `/data/db/data.sqlite` com modo 0600 numa pasta 0700.
- Sem `HOST=0.0.0.0` ele escuta só em `127.0.0.1` e o `/healthz` responde `503 ROUTER_SERVICE_UNREACHABLE`.
- Tire o volume `9rtksync_logs:/app/logs`: essa pasta da imagem pertence ao uid 1000.
- A pasta do usuário montada passa a ser lida como uid `10001`: um arquivo de credencial que o seu
  usuário guarda com modo 0600 não é lido, e nenhuma linha de log avisa
  ([Configuração](Configuration-pt-BR.md), `HOST_HOME`). O mesmo vale para os outros blocos com
  este `user:`.
- `HOSTNAME`, `NEXT_PUBLIC_BASE_URL`, `NODE_ENV`, `REQUIRE_API_KEY` e `REQUIRE_LOGIN` não têm efeito neste gateway.
- Só com a imagem trocada o gateway não sobe: `mkdir /app/data/db: permission denied`.
- Para alcançar um servidor de modelos local, como o Ollama, defina `ALLOW_PRIVATE_NETWORKING=true`
  no gateway. Isso desliga a verificação de endereço privado do gateway para todos os destinos, não
  só o seu.
- Uma conexão sem chave ainda precisa de uma chave qualquer, senão o chat responde
  `502 has no API key`.

### 9router-go

```yaml
  9rtk-router:
    image: luqmenul/9router-go:1.9.20
    command: ["serve"]

  9rtk-sync:
    user: "0:0"
```

- O gateway roda como root: `db/` é 0700 e `data.sqlite` 0600, os dois `0:0`. A alternativa ao
  sincronizador como root é rodar os dois serviços com o mesmo uid não root num volume que já
  pertença a ele.
- `command: ["serve"]` sobe o servidor sem o menu interativo da imagem.
- Mantenha `PORT=20128` (o padrão da imagem é 20130) e `DATA_DIR=/app/data`.
- Este gateway ignora `REQUIRE_LOGIN=false` e `REQUIRE_API_KEY=false`: os dois continuam exigidos.
- Uma conexão sem chave ainda precisa de uma chave qualquer, senão o chat responde
  `502 has no API key`.

### 9router-rs

```yaml
  9rtk-router:
    image: ghcr.io/zakirkun/9router-rs:0.6.4

  9rtk-sync:
    user: "10001:10001"
    volumes:
      - 9router_data:/app/data
      - ${HOME}:/host:ro
    environment:
      - LOG_DIR=/app/data/9rtksync-logs
```

- O gateway roda como `10001:10001`; o banco tem modo 0644. O volume `9rtksync_logs:/app/logs`
  sai, como no 9RouterX.
- Mantenha `HOSTNAME=0.0.0.0`: este gateway escuta nele. Deixe `DISABLE_BACKGROUND_TOKEN_REFRESH`
  sem definir: ela desliga a renovação em segundo plano do próprio gateway.
- Com o `user: "1000:1000"` documentado o banco pode ser lido e não escrito: o `--status` lista as
  conexões e sai com `1` e o motivo, o `--once` sai com `1` e o `/healthz` responde
  `503 DATABASE_NOT_READY`.

### 9router-pro

```yaml
  9rtk-router:
    image: <a sua imagem, construída do pacote npm 9router-pro>
    environment:
      - PORT=20128
```

```bash
# .env
ROUTER_API_KEY=<uma chave do gateway, em claro>
```

- Nenhuma imagem é publicada. A testada roda o pacote npm como uid 1000, então `user:`, `DB_PATH`
  e o volume ficam como no exemplo.
- Sem `PORT=20128` o gateway escuta em 20127; se preferir, aponte `ROUTER_URL` para essa porta.

## O catálogo de modelos e `ROUTER_API_KEY`

O gateway só entrega `/v1/models` a uma chave que ele emitiu. Por padrão o sincronizador envia a
chave ativa mais antiga de `apiKeys.key` que pode ser enviada: hash (`argon2id:`, `sha256:`),
máscara, valor cifrado em repouso e chave cujo `expiresAt` já passou são pulados. O
vibecoder11200/9router, o 9router-pro e as chaves criadas no painel do 9RouterX não deixam nada
que possa ser enviado, e o cartão **Modelos cadastrados** diz `O gateway não tem nenhuma chave
ativa emitida, e ele só entrega o catálogo de modelos a uma chave que ele mesmo emitiu.` Defina
`ROUTER_API_KEY` com uma chave do gateway em claro: é ela que vai, a coluna não é lida, e o valor
nunca entra em log nem é desenhado na tela. Só esse cartão depende dela; a sincronização, os combos
e o `/healthz` não.

## Limites que nenhuma configuração muda

- **`[ok] active` numa instância local significa que a instância responde.** O sincronizador a
  consulta direto, então a conexão aparece ativa mesmo que o gateway se recuse a repassar para ela.
- **Cofre de credenciais das reescritas em Go.** Com `ROUTER_MASTER_KEY`, o 9RouterX e o
  9router-go tiram os segredos de `data` e os põem em `secretCiphertext`, `tokenCiphertext` e
  `refreshCiphertext`. Nada é danificado e o gateway continua usando as credenciais, mas o
  sincronizador não consegue lê-las: cada conexão aparece com o seu tipo (`OAuth 2.0` ou
  `API Key`) e é só monitorada. Nada é renovado, e nenhuma credencial achada no host é gravada na
  linha. A versão 1.0.4 gravava em
  `data` dessas linhas, em claro e ao lado do cofre, os tokens Google achados no host.
  Deixe a variável sem definir quando o sincronizador tiver de renovar tokens.
- **Credenciais cifradas em repouso são só monitoradas.** 10router (texto `enc:v1:`) e 9router-pro
  (um envelope JSON com `v`, `iv`, `tag`, `data`): uma credencial assim nunca é renovada, nunca é
  trocada por uma credencial achada no host e nunca é enviada a lugar nenhum; fica idêntica byte
  a byte. A normalização de validade e de travas dos campos em claro, os combos, o painel e o
  `/healthz` funcionam. O log diz `<n> connection(s) have credentials encrypted at rest by the
  gateway and are only monitored: no renewal, no host credential, no credential check`.
- **Volume criado pelo original e aberto por uma reescrita.** O 9RouterX como `10001` para com
  `attempt to write a readonly database`: rode os dois serviços como `1000:1000`, ou faça
  `chown -R 10001:10001` no volume antes; conexões, combos e chaves são mantidos. O 9router-rs
  precisa do mesmo `chown` antes de subir. O 9router-go sobe e a migração dele altera dados (uma
  linha de conexão no teste), com ou sem o sincronizador.
- **9router-go com `DATABASE_URL=postgres://...`** não tem arquivo SQLite, então o sincronizador
  não tem o que ler (não medido).

## Gateways não suportados ou que não podem ser usados

O banco é recusado antes de qualquer escrita, e o motivo é impresso. `<...>` é um caminho ou um
número.

Sem arquivo SQLite, e com um `db.json` na pasta do banco ou na de cima (n9router; o 9Router antes
de migrar para SQLite) — não suportado:

```text
No SQLite database at <DB_PATH>, and <folder>/db.json exists: this gateway keeps its state in a JSON file (n9router does, and so did 9Router before it moved to SQLite). 9RTKSync works only with the SQLite store. If the gateway is still starting or migrating, the next cycle finds the database.
```

O arquivo não é o banco deste gateway (é de outro projeto, falta uma tabela ou uma coluna):

```text
<DB_PATH> is not a 9Router database: the providerConnections table is missing
<DB_PATH> is not a 9Router database: providerConnections has no column <names>
<DB_PATH> is a directory, not a database file
```

Um arquivo que o SQLite não consegue ler dá o erro do próprio SQLite seguido de `(<DB_PATH>)`.

O usuário do contêiner não pode usar o arquivo:

```text
No access to the gateway database <DB_PATH> (<cause>): this process runs as uid:gid <uid>:<gid> and <path> belongs to <uid>:<gid>. Run the synchronizer with the same uid:gid as the gateway (the user: line of the compose file) and with the gateway's data volume mounted read-write.
```

`<cause>` é `Permission denied` quando não dá para entrar na pasta (9RouterX e 9router-go com
`user: "1000:1000"`), `not readable and writable by this user` quando o arquivo só pode ser lido
(9router-rs com `user: "1000:1000"`), ou o erro do SQLite quando uma escrita é recusada no meio de
um ciclo.

| Onde | O que aparece |
| :--- | :--- |
| `--status` | `[ERROR] <mensagem>`, saída `1`. Um banco que pode ser lido e não escrito é listado antes. |
| `--once` | `[ERROR] Synchronization failed: <mensagem>`, saída `1`. |
| Daemon | `[ERROR] <mensagem>` no log a cada ciclo; o processo continua rodando. |
| `POST /api/sync` | A mensagem em `result.error`. |
| `/healthz` | `503 DATABASE_NOT_READY`. |
| Painel | O cartão do gateway diz `Banco não encontrado`, também quando o arquivo existe e foi recusado, e o cartão **Modelos cadastrados** diz `O gateway não respondeu ao catálogo de modelos.` Um banco que pode ser lido e não escrito é desenhado como se nada estivesse errado. |

Um banco que ainda não existe, sem `db.json` ao lado, é aguardado: o `--once` imprime
`[*] Waiting for the gateway to create its database.` e sai com `0`, o `--status` imprime
`[ERROR] SQLite database not found at: <DB_PATH>` e sai com `1`, e o `/healthz` responde
`503 DATABASE_NOT_READY` até o arquivo existir.

## Conferir uma implantação

```bash
# Saída 0: conexões listadas. Saída 1: a causa vem impressa
docker exec 9rtk-sync 9RTKSync --status; echo "exit=$?"

# Um ciclo agora. Saída 1 com um banco que pode ser lido e não escrito
docker exec 9rtk-sync 9RTKSync --once; echo "exit=$?"

# 200 OK, 503 DATABASE_NOT_READY ou 503 ROUTER_SERVICE_UNREACHABLE
curl -s -w ' %{http_code}\n' http://127.0.0.1:9091/healthz

# A causa por trás de um 503 DATABASE_NOT_READY
docker logs 9rtk-sync 2>&1 | grep -F '[ERROR]' | tail -3
```

## Como isto foi testado

Ao vivo em 25/12/2026, em Docker em arm64, com dados falsos e sem rota de saída, usando o
9RTKSync 1.0.4 mais as mudanças que esta página descreve, contra as versões da tabela. Nenhuma
pasta de usuário foi montada (`HOST_HOME=/nonexistent`) e a verificação de credenciais ficou
desligada (`CREDENTIAL_CHECK_ENABLED=0`), com duas exceções: um ciclo no 9router-pro rodou a
verificação de credenciais, e um ciclo no 9RouterX e no 9router-go rodou com o cofre ligado e
uma pasta de usuário falsa com credenciais Google falsas (nenhuma credencial do host chegou aos
arquivos do banco e as colunas cifradas ficaram idênticas). Não medido: nenhum provedor real (as
renovações rodaram só contra um endpoint de token falso, no 9RouterX e no 9router-go); a
descoberta de credenciais do host nos outros gateways (só testes unitários, incluídos os das
credenciais cifradas); imagens amd64, outras versões de cada gateway,
os painéis dos próprios gateways lendo o que o sincronizador escreveu, e execuções longas sob
carga. Do n9router só a recusa foi medida.
