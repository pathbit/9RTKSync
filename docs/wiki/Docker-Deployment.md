# Docker & Docker Compose Deployment Guide

*(Versão em português disponível na segunda metade desta página.)*

Complete guide to deploying **9RTKSync** and **9Router** via Docker and Docker Compose, including token optimization with **Headroom** and **Caveman**, remote access via **Cloudflare Tunnel** and **Tailscale**.

---

## 1. Official packages and image versions

Official multi-architecture Docker images (`linux/amd64` and `linux/arm64`) are published to the GitHub Container Registry (GHCR):

Use a numeric tag to pin a release or `:latest` to follow the newest stable release. A pull request to `main` runs CI. The release workflow publishes the image from the version tag. Find the current release tag in the [latest GitHub Release](https://github.com/pathbit/9RTKSync/releases/latest). To pin Compose, use the same numeric tag in its `image` field.

```bash
docker pull ghcr.io/pathbit/9rtksync:1.1.0
docker pull ghcr.io/pathbit/9rtksync:latest
docker buildx imagetools inspect ghcr.io/pathbit/9rtksync:1.1.0
```

The manifest lists `linux/amd64` and `linux/arm64`. Its `Digest` should match the value in the GitHub Release notes.

For rollback, pull the previously deployed numeric tag.

---

## Upgrading to 1.1.0

What may need an action from you:

- **Host logins** reach only the 9Router connection of the same account (same e-mail or refresh token), and host API keys are no longer written: add them in 9Router.
- **Native installs**: `HOST_HOME` is now used as it is. Remove `HOST_HOME=/host` from an environment copied from `.env.example`.
- **`--status`** exits 1 when the database can be read but not written.
- **Pinned images**: the example compose runs `decolua/9router:0.6.5` and `headroom:0.46.0` instead of `latest`. If yours already runs a newer release, keep your tag.
- **Panel host name.** A panel reached by a name with a dot (`panel.example.com`) needs that name in `ALLOWED_HOSTS`. IP addresses, names without a dot and the single sign-on public address are still accepted.
- **Scripts that reuse a session cookie** must send `Origin` on their POSTs, and a password change made with a session asks for the current password. Scripts using Basic Auth need nothing.
- **Local login off** (single sign-on): Basic Auth accepts only the recovery credential, no longer the local password.

---

## 2. Quick Start with Standalone Docker

If you already have a 9Router instance running on your host machine or network:

```bash
docker run -d \
  --name 9rtk-sync \
  --restart unless-stopped \
  --user 1000:1000 \
  -p 127.0.0.1:9091:9090 \
  -v 9router_data:/app/data \
  -v "${HOME}:/host:ro" \
  -v 9rtksync_logs:/app/logs \
  -e DB_PATH=/app/data/db/data.sqlite \
  -e LOG_DIR=/app/logs \
  -e ROUTER_URL=http://host.docker.internal:20128 \
  -e DASHBOARD_USER=admin \
  -e DASHBOARD_PASSWORD=your-secure-password \
  ghcr.io/pathbit/9rtksync:latest
```

`9router_data` stands for the volume or folder that holds your 9Router's `db/data.sqlite`; the
example stack names it `9rtksync-stack_9router_data`.

---

## 3. Production Deployment with Docker Compose

The standard production setup runs 9Router (gateway) and 9RTKSync (synchronizer) on an isolated internal management network (`9rtksync-net`), and on the shared inference network `rtk-inference-net`, which must exist before the stack starts (`docker network create rtk-inference-net`). The example runs the original gateway image with `user: "1000:1000"` on the synchronizer; for a fork or a rewrite, [Gateway Variants](Gateway-Variants.md) has the `image`, `user:` and paths to change.

### Step 1: Initialize Configuration

```bash
cp .env.example .env
# Edit .env and configure INITIAL_PASSWORD, JWT_SECRET, and DASHBOARD_PASSWORD
```

### Step 2: Launch Stack

```bash
docker compose -f docker-compose.example.yml up -d
```

### Service Map and Port Allocation

| Service | Container Name | Internal Port | Host Published Port | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **9Router** | `9rtk-router` | `20128` | `127.0.0.1:8081` | Gateway API & Admin |
| **9RTKSync** | `9rtk-sync` | `9090` | `127.0.0.1:9091` | Guardian Dashboard & Healthz |
| **Headroom** *(optional)* | `9rtk-headroom` | `8787` | `127.0.0.1:8787` | Token Compression Proxy |

Dashboard access: **http://localhost:9091**

---

## 4. Token & Cost Optimization: Headroom & Caveman

AI coding agents (such as **Claude Code**, **Cursor**, **Windsurf**, and **Roo Code**) consume vast amounts of tokens when sending large files, terminal logs, git diffs, and conversational explanations. Using **Headroom** and **Caveman** together drastically cuts token consumption and prevents rate limits.

```
┌────────────────────────────────┐
│   Coding Agent / Developer     │
│   (Claude Code / Cursor)       │
└───────────────┬────────────────┘
                │
                ▼
┌────────────────────────────────┐
│      Caveman (Plugin/Skill)    │  <-- Minimizes OUTPUT tokens
│   (Enforces concise responses) │
└───────────────┬────────────────┘
                │
                ▼
┌────────────────────────────────┐
│     Headroom (Proxy: 8787)     │  <-- Compresses INPUT tokens
│  (Trims logs, AST & context)   │
└───────────────┬────────────────┘
                │
                ▼
┌────────────────────────────────┐
│     9Router (Gateway: 8081)    │  <-- Routing & Fallback Combos
└───────────────▲────────────────┘
                │
┌───────────────┴────────────────┐
│    9RTKSync (Guardian: 9091)   │  <-- OAuth renewal & rate-limit healing
└────────────────────────────────┘
```

### Headroom: Input Token Compression Proxy

Headroom acts as a middleware proxy sitting between your coding agent and 9Router:
- Analyzes context payloads, logs, git diffs, and structured JSON.
- Compresses input tokens by 20% to 80% without losing critical code semantics.
- To start with Docker Compose:

```bash
docker compose -f docker-compose.example.yml --profile headroom up -d
```

Configure your coding tool to point to Headroom (`http://127.0.0.1:8787/v1`) with 9Router credentials. Headroom automatically proxies optimized requests to `http://9rtk-router:20128`.

### Caveman: Output Token Reduction Skill

While Headroom compresses what the LLM *reads*, Caveman minimizes what the LLM *writes*:
- Enforces an ultra-terse, compact agent communication style ("concise mode").
- Strips conversational filler, preamble, and pleasantries while maintaining strict accuracy for code edits and terminal actions.
- Configured in Claude Code (`settings.local.json` prompt instructions) or agent system instructions.

---

## 5. Remote Access: Cloudflare Tunnel & Tailscale

Ports are bound to `127.0.0.1`. Read [Remote Access](Remote-Access.md) before enabling either
profile: in the wrong order, anyone who reaches the address can spend your LLM balances.

```bash
# Public URL through Cloudflare. Without TUNNEL_TOKEN it is a quick tunnel, and
# `docker logs 9rtk-tunel` shows the address. With TUNNEL_TOKEN in .env it is your
# named tunnel, routed as configured at Cloudflare.
docker compose -f docker-compose.example.yml --profile tunel up -d

# Joins your tailnet with TS_AUTHKEY from .env, and publishes nothing on it.
docker compose -f docker-compose.example.yml --profile tailnet up -d
```

Neither profile was run for this page.

---

## 6. Container Healthchecks & Monitoring

Verify the status of all services:

```bash
docker compose -f docker-compose.example.yml ps
```

The synchronizer exposes `/healthz` on port 9090 (host 9091): `200 OK`, `503 DATABASE_NOT_READY`
or `503 ROUTER_SERVICE_UNREACHABLE`. What each one means is in
[Troubleshooting](Troubleshooting.md#healthz-answers-503).

---

*(Versão em Português)*

# Guia de Implantação via Docker e Docker Compose

Guia completo para implantar o **9RTKSync** e o **9Router** via Docker e Docker Compose, com otimização de tokens via **Headroom** e **Caveman**, acesso remoto seguro via **Cloudflare Tunnel** e **Tailscale**.

## 1. Pacotes oficiais e versões de imagem

As imagens oficiais para `linux/amd64` e `linux/arm64` são publicadas no GitHub Container Registry. Use a tag numérica para fixar uma release ou `:latest` para acompanhar a versão estável mais recente. Pull requests para `main` passam pelo CI. O fluxo de release publica a imagem a partir da tag da versão. Consulte a [última release no GitHub](https://github.com/pathbit/9RTKSync/releases/latest) para ver a tag atual. No Compose, fixe a mesma tag no campo `image`.

```bash
docker pull ghcr.io/pathbit/9rtksync:1.1.0
docker pull ghcr.io/pathbit/9rtksync:latest
docker buildx imagetools inspect ghcr.io/pathbit/9rtksync:1.1.0
```

O manifesto lista `linux/amd64` e `linux/arm64`. O campo `Digest` deve coincidir com o valor nas notas da release no GitHub.

Para reverter, use a tag numérica que estava em produção.

## Atualizando para a 1.1.0

O que pode pedir uma ação sua:

- **Logins do host** só chegam à conexão do 9Router da mesma conta (mesmo e-mail ou mesmo refresh token), e chaves de API do host não são mais gravadas: cadastre-as no 9Router.
- **Instalação nativa**: o `HOST_HOME` passa a ser usado como está. Remova `HOST_HOME=/host` de um ambiente copiado do `.env.example`.
- **`--status`** sai com 1 quando o banco pode ser lido mas não gravado.
- **Imagens fixadas**: o compose de exemplo usa `decolua/9router:0.6.5` e `headroom:0.46.0` em vez de `latest`. Se a sua instalação já roda uma versão mais nova, mantenha a sua tag.
- **Nome de host do painel.** Um painel acessado por um nome com ponto (`painel.exemplo.com`) precisa desse nome em `ALLOWED_HOSTS`. Endereços IP, nomes sem ponto e o endereço público do login único continuam aceitos.
- **Scripts que reaproveitam o cookie de sessão** precisam enviar `Origin` nos POSTs, e a troca de senha feita com sessão pede a senha atual. Scripts com Basic Auth não precisam de nada.
- **Login local desligado** (login único): o Basic Auth aceita somente a credencial de recuperação, não mais a senha local.

## 2. Implantação Rápida com Docker Run

Para executar o sincronizador apontando para um 9Router já existente:

```bash
docker run -d \
  --name 9rtk-sync \
  --restart unless-stopped \
  --user 1000:1000 \
  -p 127.0.0.1:9091:9090 \
  -v 9router_data:/app/data \
  -v "${HOME}:/host:ro" \
  -v 9rtksync_logs:/app/logs \
  -e DB_PATH=/app/data/db/data.sqlite \
  -e LOG_DIR=/app/logs \
  -e ROUTER_URL=http://host.docker.internal:20128 \
  -e DASHBOARD_USER=admin \
  -e DASHBOARD_PASSWORD=sua-senha-segura \
  ghcr.io/pathbit/9rtksync:latest
```

`9router_data` é o volume ou a pasta que guarda o `db/data.sqlite` do seu 9Router; a stack de
exemplo o chama de `9rtksync-stack_9router_data`.

## 3. Implantação Completa com Docker Compose

```bash
# 1. Prepare as variáveis de ambiente
cp .env.example .env

# 2. Inicie a stack
docker compose -f docker-compose.example.yml up -d
```

Acesse o painel web em: **http://localhost:9091**

O exemplo usa a imagem do gateway original e `user: "1000:1000"` no sincronizador; para um fork ou uma reescrita, [Variantes de gateway](Gateway-Variants.md#em-português) traz a `image`, o `user:` e os caminhos a trocar.

## 4. Otimização de Tokens: Headroom e Caveman

A combinação de **Headroom** e **Caveman** atua em duas frentes complementares:
1. **Headroom (Entrada/Input):** Middleware proxy que intercepta context windows, logs de compilação e comandos git diff, compactando a carga antes do envio ao 9Router. Ative via perfil:
   ```bash
   docker compose -f docker-compose.example.yml --profile headroom up -d
   ```
   Aponte seus clientes para `http://127.0.0.1:8787/v1`.
2. **Caveman (Saída/Output):** Instrução de estilo conciso para agentes (Claude Code / Cursor) que elimina rodeios e respostas prolixas, gerando respostas diretas e economizando 30% a 60% de tokens de saída.

## 5. Acesso Remoto: Cloudflare Tunnel e Tailscale

As portas ficam em `127.0.0.1`. Leia [Acesso remoto](Remote-Access.md#em-português) antes de
ligar qualquer um dos perfis: na ordem errada, quem alcançar o endereço gasta as suas contas.

```bash
# URL pública pela Cloudflare. Sem TUNNEL_TOKEN é um quick tunnel, e
# `docker logs 9rtk-tunel` mostra o endereço. Com TUNNEL_TOKEN no .env é o seu túnel
# nomeado, roteado como estiver configurado na Cloudflare.
docker compose -f docker-compose.example.yml --profile tunel up -d

# Entra na sua tailnet com o TS_AUTHKEY do .env e não publica nada nela.
docker compose -f docker-compose.example.yml --profile tailnet up -d
```

Nenhum dos dois perfis foi executado para esta página.

## Imágenes oficiales y versión fija

Las imágenes de GitHub Container Registry admiten `linux/amd64` y `linux/arm64`. Usa una etiqueta numérica para fijar una versión o `:latest` para seguir la versión estable más reciente. Las solicitudes de cambio a `main` pasan por CI. El flujo de publicación toma la imagen de la etiqueta de versión. Consulta la [última versión de GitHub](https://github.com/pathbit/9RTKSync/releases/latest) para conocer la etiqueta actual. En Compose, fija la misma etiqueta numérica en el campo `image`. Para volver a una versión previa, usa la etiqueta numérica que estaba en producción.

```bash
docker pull ghcr.io/pathbit/9rtksync:1.1.0
docker pull ghcr.io/pathbit/9rtksync:latest
docker buildx imagetools inspect ghcr.io/pathbit/9rtksync:1.1.0
```

El manifiesto enumera `linux/amd64` y `linux/arm64`. El campo `Digest` debe coincidir con el valor de las notas de la versión en GitHub.

## Actualizar a 1.1.0

Lo que puede requerir una acción por tu parte:

- **Los inicios de sesión del host** solo llegan a la conexión de 9Router de la misma cuenta (mismo correo o mismo refresh token), y las claves de API del host ya no se escriben: añádelas en 9Router.
- **Instalación nativa**: `HOST_HOME` se usa tal como está. Quita `HOST_HOME=/host` de un entorno copiado de `.env.example`.
- **`--status`** termina con 1 cuando la base de datos se puede leer pero no escribir.
- **Imágenes fijadas**: el compose de ejemplo usa `decolua/9router:0.6.5` y `headroom:0.46.0` en lugar de `latest`. Si tu instalación ya ejecuta una versión más nueva, conserva tu etiqueta.
- **Nombre de host del panel.** Un panel al que se accede por un nombre con punto (`panel.ejemplo.com`) necesita ese nombre en `ALLOWED_HOSTS`. Las direcciones IP, los nombres sin punto y la dirección pública del inicio de sesión único se siguen aceptando.
- **Los scripts que reutilizan la cookie de sesión** deben enviar `Origin` en sus POST, y el cambio de contraseña hecho con una sesión pide la contraseña actual. Los scripts con Basic Auth no necesitan nada.
- **Inicio de sesión local desactivado** (inicio de sesión único): Basic Auth solo acepta la credencial de recuperación, ya no la contraseña local.
