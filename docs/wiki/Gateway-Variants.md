# Gateway variants

*(Versão em português ao final.)*

9RTKSync opens the gateway's SQLite file read-write (tables `providerConnections`, `combos` and
`apiKeys`) and calls the gateway over HTTP only to see whether it answers and to read
`GET /v1/models`. A fork or a rewrite works when it keeps that file, those tables and the same
JSON inside `providerConnections.data`, and when the synchronizer's container user can write the
file.

## Compatibility

"As documented" means [`docker-compose.example.yml`](https://github.com/pathbit/9RTKSync/blob/main/docker-compose.example.yml)
with only the gateway `image` changed.

| Gateway | Kind | Tested | Result | What to set |
| :--- | :--- | :--- | :--- | :--- |
| `decolua/9router` | The original | `decolua/9router:0.6.5` | Works as documented | Nothing. `REQUIRE_API_KEY` and `REQUIRE_LOGIN` have no effect on it: its own `requireLogin` and `requireApiKey` settings decide, both on in a fresh volume ([Remote Access](Remote-Access.md)) |
| `mhiqrambg/9router-mibp-version` | JavaScript fork | `mhiqrambhrng/9router-mibp-version:2.0.0` | Works as documented | Nothing |
| `Vanszs/VansRouter` | JavaScript fork | `ghcr.io/vanszs/vansrouter:latest` (0.93.1) | Works as documented | Nothing. Its `/v1/models` does not list combos |
| `techysy/10router` | JavaScript fork that encrypts credentials at rest (`enc:v1:`) | `ghcr.io/techysy/10router:latest` (1.8.8) | Works as documented; encrypted credentials are [only monitored](#limits-that-no-setting-changes) | Nothing |
| `vibecoder11200/9router` | JavaScript fork that keeps only a mask and a hash of its own keys | `vibecoder11200/9router:0.6.99` | Works as documented | `ROUTER_API_KEY`, for the [model catalogue](#the-model-catalogue-and-router_api_key) |
| `giienew/9router-pro` | JavaScript fork: every credential encrypted, keys stored as a `sha256:` hash | npm `9router-pro` 0.5.109-pro.41 in an image built locally (none is published) | Works with configuration; credentials are only monitored | See [What to set](#what-to-set) |
| `yanstd888/9routerx` (9RouterX) | Go rewrite | `ghcr.io/yanstd888/9routerx:1.13.0` | Works with configuration | See [What to set](#what-to-set) |
| `luqman-v1/9router-go` | Go rewrite | `luqmenul/9router-go:1.9.20` | Works with configuration | See [What to set](#what-to-set) |
| `zakirkun/9router-rs` | Rust rewrite | `ghcr.io/zakirkun/9router-rs:0.6.4` | Works with configuration | See [What to set](#what-to-set) |
| `nightwalker89/n9router` | JavaScript fork that keeps its state in `db.json`, with no SQLite | `nightwalker8x/n9router:0.4.70` | Not supported | Nothing: see [Gateways that are not supported](#gateways-that-are-not-supported-or-cannot-be-used) |

## What to set

Each block has only the lines that differ from `docker-compose.example.yml`. A gateway without a
block needs none. On any gateway, `COMBOS_SYNC_ENABLED=0` leaves the gateway's combos alone
([Configuration](Configuration.md)).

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

- The gateway runs as `10001:10001` and keeps `/data/db/data.sqlite` with mode 0600 in a 0700 folder.
- Without `HOST=0.0.0.0` it listens on `127.0.0.1` only and `/healthz` answers `503 ROUTER_SERVICE_UNREACHABLE`.
- Remove the `9rtksync_logs:/app/logs` volume: that folder of the image belongs to uid 1000.
- The mounted home is then read as uid `10001`: a credential file your user keeps at mode 0600 is
  not read, with no log line ([Configuration](Configuration.md), `HOST_HOME`). The same holds for the
  other blocks that set this `user:`.
- `HOSTNAME`, `NEXT_PUBLIC_BASE_URL`, `NODE_ENV`, `REQUIRE_API_KEY` and `REQUIRE_LOGIN` have no effect on this gateway.
- With only the image changed the gateway does not start: `mkdir /app/data/db: permission denied`.
- To reach a local model server such as Ollama, set `ALLOW_PRIVATE_NETWORKING=true` on the gateway.
  It turns off the gateway's private-address check for every upstream, not only yours.
- A connection with no key still needs any placeholder key, or chat answers `502 has no API key`.

### 9router-go

```yaml
  9rtk-router:
    image: luqmenul/9router-go:1.9.20
    command: ["serve"]

  9rtk-sync:
    user: "0:0"
```

- The gateway runs as root: `db/` is 0700 and `data.sqlite` 0600, both `0:0`. The alternative to a
  root synchronizer is to run both services as the same non-root uid on a volume that already
  belongs to it.
- `command: ["serve"]` starts the server without the image's interactive menu.
- Keep `PORT=20128` (the image's default is 20130) and `DATA_DIR=/app/data`.
- This gateway ignores `REQUIRE_LOGIN=false` and `REQUIRE_API_KEY=false`: both stay required.
- A connection with no key still needs any placeholder key, or chat answers `502 has no API key`.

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

- The gateway runs as `10001:10001`; the database has mode 0644. The `9rtksync_logs:/app/logs`
  volume is removed, as for 9RouterX.
- Keep `HOSTNAME=0.0.0.0`: this gateway listens on it. Leave `DISABLE_BACKGROUND_TOKEN_REFRESH`
  unset: it switches off the gateway's own background renewal.
- With the documented `user: "1000:1000"` the database can be read and not written: `--status`
  lists the connections and exits `1` with the reason, `--once` exits `1` and `/healthz` answers
  `503 DATABASE_NOT_READY`.

### 9router-pro

```yaml
  9rtk-router:
    image: <your image, built from the npm package 9router-pro>
    environment:
      - PORT=20128
```

```bash
# .env
ROUTER_API_KEY=<a key of the gateway, in clear>
```

- No image is published. The one tested runs the npm package as uid 1000, so `user:`, `DB_PATH`
  and the volume stay as in the example.
- Without `PORT=20128` the gateway listens on 20127; set `ROUTER_URL` to that port instead if you
  prefer.

## The model catalogue and `ROUTER_API_KEY`

The gateway hands `/v1/models` only to a key it issued. By default the synchronizer sends the
oldest active key of `apiKeys.key` that can be sent: a hash (`argon2id:`, `sha256:`), a mask, a
value encrypted at rest and a key whose `expiresAt` has passed are skipped. vibecoder11200/9router,
9router-pro and the keys created in the 9RouterX panel leave nothing that can be sent, and the
**Registered models** card says `The gateway issues no active key, and it only hands the model
catalogue to a key it issued itself.` Set `ROUTER_API_KEY` to a key of the gateway in clear: it is
sent instead, the column is not read, and the value is never logged or drawn. Only that card
depends on it; synchronization, combos and `/healthz` do not.

## Limits that no setting changes

- **`[ok] active` on a local instance means the instance answers.** The synchronizer probes it
  directly, so a gateway that refuses to forward to it still shows the connection as active.
- **Credential vault of the Go rewrites.** With `ROUTER_MASTER_KEY`, 9RouterX and 9router-go move
  the secrets out of `data` into `secretCiphertext`, `tokenCiphertext` and `refreshCiphertext`.
  Nothing is damaged and the gateway keeps using the credentials, but the synchronizer cannot
  read them: each connection is listed with its type (`OAuth 2.0` or `API Key`) and is only
  monitored. Nothing is renewed, and no credential found on the host is written into the row.
  Version 1.0.4 did write
  the Google tokens found on the host into `data` of those rows, in clear, beside the vault.
  Leave the variable unset when the synchronizer must renew tokens.
- **Credentials encrypted at rest are only monitored.** 10router (`enc:v1:` text) and 9router-pro
  (a JSON envelope with `v`, `iv`, `tag`, `data`): such a credential is never renewed, never
  replaced by a credential found on the host and never sent anywhere; it stays byte-identical.
  Expiry and lock normalization of the plain fields, combos, the panel and `/healthz` work. The
  log says `<n> connection(s) have credentials encrypted at rest by the gateway and are only
  monitored: no renewal, no host credential, no credential check`.
- **A volume created by the original and opened by a rewrite.** 9RouterX as `10001` stops with
  `attempt to write a readonly database`: run both services as `1000:1000`, or
  `chown -R 10001:10001` the volume first; connections, combos and keys are kept. 9router-rs needs
  the same `chown` before it boots. 9router-go boots and its own migration changes data (one
  connection row in the test), with or without the synchronizer.
- **9router-go with `DATABASE_URL=postgres://...`** has no SQLite file, so there is nothing for
  the synchronizer to read (not measured).

## Gateways that are not supported or cannot be used

The database is refused before anything is written, and the reason is printed. `<...>` is a path
or a number.

No SQLite file, and a `db.json` in the database folder or one level above (n9router; 9Router
before it moved to SQLite) — not supported:

```text
No SQLite database at <DB_PATH>, and <folder>/db.json exists: this gateway keeps its state in a JSON file (n9router does, and so did 9Router before it moved to SQLite). 9RTKSync works only with the SQLite store. If the gateway is still starting or migrating, the next cycle finds the database.
```

The file is not this gateway's database (another project's, a table or a column missing):

```text
<DB_PATH> is not a 9Router database: the providerConnections table is missing
<DB_PATH> is not a 9Router database: providerConnections has no column <names>
<DB_PATH> is a directory, not a database file
```

A file SQLite cannot read gives SQLite's own error followed by `(<DB_PATH>)`.

The container user may not use the file:

```text
No access to the gateway database <DB_PATH> (<cause>): this process runs as uid:gid <uid>:<gid> and <path> belongs to <uid>:<gid>. Run the synchronizer with the same uid:gid as the gateway (the user: line of the compose file) and with the gateway's data volume mounted read-write.
```

`<cause>` is `Permission denied` when the folder cannot be entered (9RouterX and 9router-go with
`user: "1000:1000"`), `not readable and writable by this user` when the file can only be read
(9router-rs with `user: "1000:1000"`), or SQLite's error when a write is refused during a cycle.

| Where | What you get |
| :--- | :--- |
| `--status` | `[ERROR] <message>`, exit `1`. A database that can be read and not written is listed first. |
| `--once` | `[ERROR] Synchronization failed: <message>`, exit `1`. |
| Daemon | `[ERROR] <message>` in the log on every cycle; the process keeps running. |
| `POST /api/sync` | The message in `result.error`. |
| `/healthz` | `503 DATABASE_NOT_READY`. |
| Panel | The gateway card says `Database not found`, also when the file exists and was refused, and the **Registered models** card says `The gateway did not answer the model catalogue.` A database that can be read and not written is drawn as if nothing were wrong. |

A database that does not exist yet, with no `db.json` beside it, is waited for: `--once` prints
`[*] Waiting for the gateway to create its database.` and exits `0`, `--status` prints
`[ERROR] SQLite database not found at: <DB_PATH>` and exits `1`, and `/healthz` answers
`503 DATABASE_NOT_READY` until the file is there.

## Check a deployment

```bash
# Exit 0: connections listed. Exit 1: the cause is printed
docker exec 9rtk-sync 9RTKSync --status; echo "exit=$?"

# One cycle now. Exit 1 with a database that can be read and not written
docker exec 9rtk-sync 9RTKSync --once; echo "exit=$?"

# 200 OK, 503 DATABASE_NOT_READY or 503 ROUTER_SERVICE_UNREACHABLE
curl -s -w ' %{http_code}\n' http://127.0.0.1:9091/healthz

# The cause behind a 503 DATABASE_NOT_READY
docker logs 9rtk-sync 2>&1 | grep -F '[ERROR]' | tail -3
```

## How this was tested

Live on 2026-12-25, in Docker on arm64, with fake data and no route out, using 9RTKSync 1.0.4 plus
the changes this page describes, against the versions in the table. No home directory was mounted
(`HOST_HOME=/nonexistent`) and the credential check was off (`CREDENTIAL_CHECK_ENABLED=0`), with
two exceptions: one cycle on 9router-pro ran the credential check, and one cycle on 9RouterX and
on 9router-go ran with the vault on and a fake home holding fake Google credentials (no host
credential reached the database files and the encrypted columns stayed identical). Not measured:
any real provider (renewals ran only against a fake token endpoint, on 9RouterX and 9router-go);
host credential discovery on the other gateways (unit tests only, the encrypted credentials
included); amd64 images, other versions of each
gateway, the gateways' own panels reading what the synchronizer wrote, and long runs under load.
For n9router only the refusal was measured.

---

# Em português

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
| `decolua/9router` | O original | `decolua/9router:0.6.5` | Funciona como documentado | Nada. `REQUIRE_API_KEY` e `REQUIRE_LOGIN` não têm efeito nele: decidem os ajustes `requireLogin` e `requireApiKey` do próprio gateway, ligados os dois num volume novo ([Remote Access](Remote-Access.md)) |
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
estão ([Configuration](Configuration.md)).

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
  ([Configuration](Configuration.md), `HOST_HOME`). O mesmo vale para os outros blocos com este `user:`.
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
nunca entra em log nem é desenhado. Só esse cartão depende dela; a sincronização, os combos e o
`/healthz` não.

## Limites que nenhuma configuração muda

- **`[ok] active` numa instância local significa que a instância responde.** O sincronizador a
  consulta direto, então a conexão aparece ativa mesmo que o gateway se recuse a repassar para ela.
- **Cofre de credenciais das reescritas em Go.** Com `ROUTER_MASTER_KEY`, o 9RouterX e o
  9router-go tiram os segredos de `data` e os põem em `secretCiphertext`, `tokenCiphertext` e
  `refreshCiphertext`. Nada é danificado e o gateway continua usando as credenciais, mas o
  sincronizador não consegue lê-las: cada conexão aparece com o seu tipo (`OAuth 2.0` ou
  `API Key`) e é só monitorada. Nada é renovado, e nenhuma credencial achada no host é gravada na
  linha. A versão 1.0.4 gravava em
  `data` dessas linhas, em claro e ao lado do cofre, os tokens Google achados no host. Deixe a
  variável sem definir quando o sincronizador tiver de renovar tokens.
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
número. As mensagens saem em inglês.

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

Um banco que ainda não existe, sem `db.json` ao lado, é esperado: o `--once` imprime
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
