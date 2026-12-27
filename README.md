# 9RTKSync · 9Router Universal Token & Connection Synchronizer

[![CI](https://github.com/pathbit/9RTKSync/actions/workflows/ci.yml/badge.svg)](https://github.com/pathbit/9RTKSync/actions/workflows/ci.yml)
[![Release and Docker Package](https://github.com/pathbit/9RTKSync/actions/workflows/release.yml/badge.svg)](https://github.com/pathbit/9RTKSync/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Docker Package](https://img.shields.io/badge/docker-ghcr.io%2Fpathbit%2F9rtksync-blue)](https://github.com/pathbit/9RTKSync/pkgs/container/9rtksync)

**`9RTKSync`** (*9Router Universal Token & Connection Synchronizer*) is a high-availability self-healing guardian for [9Router](https://github.com/decolua/9router) gateways. It eliminates sudden disconnects, premature OAuth token expirations, date format corruptions, and lingering rate-limit locks, keeping all connected accounts healthy and persistent.


## Início rápido

[English](docs/wiki/Installation.md#quick-start) · [Español](docs/wiki/Installation.md#inicio-rápido)

### Pré-requisitos

Instale [Docker com Compose](https://docs.docker.com/compose/install/) e [Git](https://git-scm.com/downloads) para clonar o repositório. Para desenvolver fora do contêiner, instale [Python 3.10 ou posterior](https://www.python.org/downloads/) e use um ambiente virtual.

### Executar e conferir

1. Clone o repositório com `git clone https://github.com/pathbit/9RTKSync.git`.
2. Na raiz do repositório, copie [`.env.example`](.env.example) para `.env` e preencha `INITIAL_PASSWORD` e `JWT_SECRET`. Configure `DASHBOARD_PASSWORD` se quiser definir a senha do painel no `.env`. Com a senha vazia, siga o [primeiro acesso](docs/wiki/Authentication.md).
3. Confira a rede compartilhada com `docker network inspect rtk-inference-net`. Se ela ainda não existir, crie-a uma vez com `docker network create rtk-inference-net`.
4. Valide a configuração e suba os serviços com o [Compose versionado](docker-compose.example.yml).

```bash
docker compose --env-file .env -f docker-compose.example.yml config --quiet
docker compose --env-file .env -f docker-compose.example.yml up -d
```

O primeiro comando deve terminar sem erros. Após a inicialização, abra o painel em `http://127.0.0.1:9091`. O endpoint `/healthz` deve responder com HTTP 200 quando o 9Router estiver pronto e acessível ao sincronizador.

Usa um fork ou uma reescrita do 9Router? [Variantes de gateway](docs/wiki/Gateway-Variants.md#em-português) diz quais funcionam e o que configurar.

**Guias dos kits de agentes.** [Português (Brasil)](docs/agent-tools.md) · [English](docs/agent-tools.en.md) · [Español](docs/agent-tools.es.md)

Os detalhes técnicos deste README seguem em inglês.

## Documentation

The [project documentation](docs/wiki/Home.md) covers installation, the complete
environment-variable contract, the dashboard, authentication and break-glass recovery,
persistent logging, architecture, troubleshooting, and the upstream gateway fixes.
For a fork or a rewrite of 9Router, [Gateway Variants](docs/wiki/Gateway-Variants.md) says
which ones work and what to set.

Edit the files in `docs/wiki/` and open a pull request to update the documentation.

---

## Core Features

* **Expiry Format Self-Healing**
  * 9Router keeps `expiresAt` inside the JSON `data` column of each connection. A value in a shape the gateway cannot read (a numeric string on 9Router, a number on its rewrites in Go and Rust) silently stops the gateway's own proactive refresh for that connection.
  * `9RTKSync` rewrites a number, a numeric string or text without a time zone as ISO 8601 text with milliseconds and `Z` (for example `"2026-09-12T11:54:08.336Z"`), the shape every gateway variant tested reads, and leaves text that already carries a zone untouched.
* **Universal Proactive OAuth Renewal**
  * **Google Antigravity** and **Gemini CLI** connections: renews before expiration (15-minute margin) and synchronizes host tokens generated locally (`~/.gemini/`) into the same account. Host API keys are compared, never written.
  * **Claude OAuth, GitHub Copilot, OpenAI Codex, AWS Kiro, Kimi**: monitors token validity and renews inside the margin when the connection carries its own `clientId`; otherwise the gateway's own refresh stays in charge. **Codeium Windsurf** is monitored only.
* **Rate-Limit Lock Clearing**
  * Removes `rateLimitedUntil` and `modelLock_*` locks once they have expired, and resets `backoffLevel` with the former. A lock that is still running is the gateway's cooldown and stays in place: renewing a token does not lift it.
* **Built-in Web Dashboard**
  * Lightweight web server on port `9090` (published on `9091`) featuring a modern interface, live account countdowns, real-time gateway health diagnostics, and manual sync triggers.
* **Resilience Combos Enforcement**
  * Keeps fallback combos registered in SQLite (`arsenal-supremo`, `arsenal-rapido`, `arsenal-offline`, `claudegravity-fallback`, `claudegravity-thinking`) and writes one only when it changed. A combo lists only models of enabled, accepted accounts: `ag/…` needs Antigravity, the others Groq, Mistral or OpenRouter keys, and `arsenal-offline` a local Ollama connection. `COMBOS_SYNC_ENABLED=0` leaves the gateway's combos alone.

---

## 🔑 Signing in to the dashboard

| | |
| :--- | :--- |
| **Address** | `http://localhost:9091` |
| **User** | `admin` — or whatever you set in `DASHBOARD_USER` |
| **Password** | the value of `DASHBOARD_PASSWORD` in your `.env` |

There is **no factory password**. With `DASHBOARD_PASSWORD` empty, sign in as `admin` with the
recovery credential generated on first boot, then set a password on the screen
([Authentication](docs/wiki/Authentication.md)):

```bash
docker exec 9rtk-sync cat /app/data/db/.dashboard_recovery
```

> **Português:** o painel pede usuário e senha. O usuário é `admin` (ou o que
> estiver em `DASHBOARD_USER`) e a senha é a que **você** definir em
> `DASHBOARD_PASSWORD` no `.env` — não existe senha de fábrica, porque um valor
> fixo publicado na imagem é uma credencial pública. Se subiu sem definir senha,
> use o comando acima para ler a credencial de recuperação e entre com ela.

## Running with Docker

`make setup` creates `.env` from [`.env.example`](.env.example);
[Installation](docs/wiki/Installation.md) lists the ports.

GitHub Actions publishes the official GHCR images from a version tag whose commit is on `main` and whose number matches `pyproject.toml`. The workflow tests the package, checks the installed CLI and version on both architectures, and checks the dashboard in the release container. It promotes the verified digest to `:latest` after publishing the newest stable GitHub Release. Use a numeric tag to pin a release or `:latest` to follow the newest stable release. The [latest GitHub Release](https://github.com/pathbit/9RTKSync/releases/latest) lists the current version and image digest. See the [Docker Deployment Guide](docs/wiki/Docker-Deployment.md) for commands.

```bash
docker pull ghcr.io/pathbit/9rtksync:1.1.0
docker pull ghcr.io/pathbit/9rtksync:latest
```

[`docker-compose.example.yml`](docker-compose.example.yml) is the stack to copy. To add the
synchronizer to a gateway you already run, copy its `9rtk-sync` service:
it needs the gateway's data volume, the same `user:`, `DB_PATH` and `ROUTER_URL`.

---

## Local Development in Virtual Environment

Use a virtual environment for local runs. The package requires Python 3.10 or later. CI tests Python 3.10 through 3.14, and the Docker image uses Python 3.14.

### 1. Clone the Repository

```bash
git clone https://github.com/pathbit/9RTKSync.git
cd 9RTKSync
```

### 2. Create and Activate the Virtual Environment

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e .
```

### 3. Configure Environment Variables (.env)

Copy the official template to create your local `.env` file (the `.env` file is strictly ignored by git):

```bash
cp .env.example .env
```

The example is written for the container. For a local run, point `ROUTER_URL` at your gateway,
set `WEB_HOST=127.0.0.1`, and remove `DB_PATH`, `HOST_HOME` and `LOG_DIR`.

### 4. Available CLI Commands

```bash
# View current status of 9Router connections and combos
9RTKSync --status --db-path /path/to/data.sqlite

# Run an immediate one-shot synchronization pass
9RTKSync --once --db-path /path/to/data.sqlite

# Run continuous background daemon with web dashboard on port 9090 (published on 9091)
9RTKSync --daemon --db-path /path/to/data.sqlite
```

Exit codes of `--status` and `--once`: [Installation](docs/wiki/Installation.md#commands).

---

## Environment Variables

[Configuration](docs/wiki/Configuration.md) lists every variable; [`.env.example`](.env.example) is
the template.

---

## Web Dashboard

When running with `ENABLE_WEB_DASHBOARD=1`, access the dashboard in your browser:

👉 **http://localhost:9091**

Dashboard capabilities:
* Live operational metrics (Total Connections, OAuth Accounts, API Keys, Resilience Combos).
* Six domain cards, in the same order as the sibling panels: gateway connection, scheduler, monitored connections, virtual keys, registered models, resilience combos.
* Real-time countdown meters with visual health badges for every connection.
* Gateway diagnostic card with millisecond latency testing.
* Password change modal for credential rotation.
* Manual sync trigger, from the panel or from a script.

The buttons on the panel post to `/acoes/…` and answer with a redirect
(POST-Redirect-GET), so a reload never repeats the action. The `/api/…` routes
(`POST /api/test-gateway`, `/api/change-password`, `/api/sync`, `/api/cron-run`)
do the same work for `curl` and for monitoring, and they answer JSON.

---

## Unit and Integration Testing

You can run the test suite with zero installations on your host machine (Docker only), or locally via your virtual environment.

### Option 1. Container Testing (Zero Host Installation)

The only requirement is Docker. Nothing else needs to be installed on your machine:

```bash
# Direct shell test runner
./run_tests.sh

# Or via Makefile target
make test-container

# docker-compose.test.yml nao tem servico de teste: e uma bancada viva
# (gateway real + este sincronizador) para conferir a stack de ponta a ponta.
docker compose -f docker-compose.test.yml up -d
docker compose -f docker-compose.test.yml down -v
```

### Option 2. Local Virtual Environment (Optional Prerequisites)

To run the tests directly on your host, use a supported Python version in a virtual environment.

```bash
source .venv/bin/activate
make test
# Or directly
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py"
```

### Option 3. Automated Docker Image Validation with Testcontainers

Validates that the generated Docker image boots cleanly, exposes the web dashboard on port 9090, responds on `/login` (200 OK) and `/healthz`, and executes CLI commands:

```bash
# Install package with test dependencies
pip install ".[test]"

docker build -t 9rtksync:test .

# Run Testcontainers against the image you built
TEST_DOCKER_IMAGE=9rtksync:test python3 -m unittest tests/test_container.py -v
```

A passing run reports `OK`. The smoke test requires a running Docker daemon and the named image. It checks the installed CLI and expects HTTP 200 from `/login`. With the gateway database absent, the isolated container returns HTTP 503 with `DATABASE_NOT_READY`.

---

## AgentDevKit and AgentModelKit

The repository tracks the [shared AgentDevKit resources](.pbai4devs/README.md)
and the [project’s agent selection](.pbai4devs/project.json). Use the quick start
to restore the local Codex references and configure models for OpenCode.

[Português do Brasil](docs/agent-tools.md) · [English](docs/agent-tools.en.md) · [Español](docs/agent-tools.es.md)

---

## Contributing and Branch Protection

* This repository keeps only the protected `main` branch. Open pull requests from a fork and wait for the required CI checks.
* Commits use the human contributor's identity. Coding agents never sign commits or add agent attribution. If a cryptographic signature is required, the human contributor signs.
* For bug reports or new provider requests, please open an issue in [GitHub Issues](https://github.com/pathbit/9RTKSync/issues).
* Official upstream gateway: [9Router on GitHub](https://github.com/decolua/9router).

---

## 📄 License

Distributed under the MIT License. The full text is available in [LICENSE](https://github.com/pathbit/9RTKSync/blob/main/LICENSE).

In practice: use, copy, modify, and distribute freely, including commercially, provided that copyright and license notices accompany copies. The software is provided as is, without warranty.

---

Developed with ❤️ by [Pathbit](https://www.pathbit.com.br/)
