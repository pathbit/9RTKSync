# Installation

Two supported paths: Docker (recommended) and a local Python virtual environment.
For a complete guide covering Docker run, Compose, Headroom, Caveman, Tunnel, and Tailscale, see [Docker Deployment](Docker-Deployment.md).

---

## Quick start

[Português (Brasil)](https://github.com/pathbit/9RTKSync/blob/main/README.md#início-rápido) · [Español](#inicio-rápido)

- For Docker deployment, install [Docker with Compose](https://docs.docker.com/compose/install/). The official images support `linux/amd64` and `linux/arm64`.
- When connecting to an existing gateway, have [9Router](https://github.com/decolua/9router) running and accessible to the synchronizer.
- For local development, install [Python 3.10 or later](https://www.python.org/downloads/) and use a virtual environment. Install [Git](https://git-scm.com/downloads) to clone the repository.
- For the optional agent tools, install [Node.js 24 LTS or later](https://nodejs.org/en/download) and follow the [agent tools quick start](https://github.com/pathbit/9RTKSync/blob/main/docs/agent-tools.en.md).

1. Clone the repository with `git clone https://github.com/pathbit/9RTKSync.git`.
2. From the repository root, copy [`.env.example`](https://github.com/pathbit/9RTKSync/blob/main/.env.example) to `.env` and fill in `INITIAL_PASSWORD` and `JWT_SECRET`. Set `DASHBOARD_PASSWORD` to define the dashboard password in `.env`. If you leave it empty, follow the [first sign-in instructions](Authentication.md).
3. Check the shared network with `docker network inspect rtk-inference-net`. If it is missing, create it once with `docker network create rtk-inference-net`.
4. Validate the configuration and start the services with the [versioned Compose file](https://github.com/pathbit/9RTKSync/blob/main/docker-compose.example.yml).

```bash
docker compose --env-file .env -f docker-compose.example.yml config --quiet
docker compose --env-file .env -f docker-compose.example.yml up -d
```

The first command should exit successfully. After startup, open the dashboard at `http://127.0.0.1:9091`. The `/healthz` endpoint should return HTTP 200 once 9Router is ready and reachable by the synchronizer.

**Agent tools guides.** [English](https://github.com/pathbit/9RTKSync/blob/main/docs/agent-tools.en.md) · [Português (Brasil)](https://github.com/pathbit/9RTKSync/blob/main/docs/agent-tools.md) · [Español](https://github.com/pathbit/9RTKSync/blob/main/docs/agent-tools.es.md)

## Inicio rápido

[Português (Brasil)](https://github.com/pathbit/9RTKSync/blob/main/README.md#início-rápido) · [English](#quick-start)

- Para desplegar con Docker, instala [Docker con Compose](https://docs.docker.com/compose/install/). Las imágenes oficiales admiten `linux/amd64` y `linux/arm64`.
- Si te conectas a un gateway existente, mantén 9Router en ejecución y accesible para el sincronizador.
- Para desarrollar en local, instala [Python 3.10 o posterior](https://www.python.org/downloads/) y usa un entorno virtual. Instala [Git](https://git-scm.com/downloads) para clonar el repositorio.
- Para las herramientas opcionales de agentes, instala [Node.js 24 LTS o posterior](https://nodejs.org/es/download) y sigue la [guía de inicio para agentes](https://github.com/pathbit/9RTKSync/blob/main/docs/agent-tools.es.md).

1. Clona el repositorio con `git clone https://github.com/pathbit/9RTKSync.git`.
2. Desde la raíz del repositorio, copia [`.env.example`](https://github.com/pathbit/9RTKSync/blob/main/.env.example) a `.env` y completa `INITIAL_PASSWORD` y `JWT_SECRET`. Configura `DASHBOARD_PASSWORD` para definir la contraseña del panel en `.env`. Si la dejas vacía, sigue las [instrucciones de primer acceso](Authentication.md).
3. Comprueba la red compartida con `docker network inspect rtk-inference-net`. Si todavía no existe, créala una vez con `docker network create rtk-inference-net`.
4. Valida la configuración e inicia los servicios con el [archivo Compose versionado](https://github.com/pathbit/9RTKSync/blob/main/docker-compose.example.yml).

```bash
docker compose --env-file .env -f docker-compose.example.yml config --quiet
docker compose --env-file .env -f docker-compose.example.yml up -d
```

El primer comando debe terminar correctamente. Después del inicio, abre el panel en `http://127.0.0.1:9091`. El endpoint `/healthz` debe responder con HTTP 200 cuando 9Router esté listo y accesible para el sincronizador.

**Guías de herramientas para agentes.** [Español](https://github.com/pathbit/9RTKSync/blob/main/docs/agent-tools.es.md) · [Português (Brasil)](https://github.com/pathbit/9RTKSync/blob/main/docs/agent-tools.md) · [English](https://github.com/pathbit/9RTKSync/blob/main/docs/agent-tools.en.md)

## Docker Compose

Install [Docker with Compose](https://docs.docker.com/compose/install/) before running the examples.

The official image is published to GHCR by GitHub Actions:

```bash
docker pull ghcr.io/pathbit/9rtksync:latest
```

A working `docker-compose.yml` alongside the gateway:

```yaml
name: 9rtksync-stack

services:
  9rtk-router:
    image: decolua/9router:latest
    container_name: 9rtk-router
    hostname: 9rtk-router
    networks:
      - 9rtksync-net
    restart: unless-stopped
    ports:
      # 20128 dentro do container; 8081 no host, para nao disputar a porta
      # padrao do 9Router com a stack do artigo.
      - "127.0.0.1:8081:20128"
    environment:
      - DATA_DIR=/app/data
      - PORT=20128
      - HOSTNAME=0.0.0.0
      # Without this line the login flow is redirected to the internal port,
      # which does not exist on the host.
      - NEXT_PUBLIC_BASE_URL=http://localhost:8081
    volumes:
      - 9router_data:/app/data

  9rtk-sync:
    # Same uid as the gateway. Both share the volume, and this service creates
    # db/ on startup: as root those directories are born root-owned and
    # 9router -- which runs as `node` (1000) -- loses write access to its own
    # volume ("EACCES: permission denied, mkdir '/app/data/db/backups'").
    user: "1000:1000"
    image: ghcr.io/pathbit/9rtksync:latest
    container_name: 9rtk-sync
    hostname: 9rtk-sync
    networks:
      - 9rtksync-net
    restart: unless-stopped
    ports:
      # Internal port 9090 (same in OmniRTKSync); published on 9091.
      # The 127.0.0.1 bind keeps the panel and the SQLite file off the internet.
      - "127.0.0.1:9091:9090"
    volumes:
      - 9router_data:/app/data
      - ${HOME}:/root/host:ro
      - 9rtksync_logs:/app/logs
    environment:
      - HOST_HOME=/root/host
      - DB_PATH=/app/data/db/data.sqlite
      - ROUTER_URL=http://9rtk-router:20128
      - SYNC_INTERVAL=300
      - REFRESH_MARGIN=900
      - WEB_PORT=9090
      - DASHBOARD_USER=admin
      - DASHBOARD_PASSWORD=change-me
      - LOG_DIR=/app/logs
      - LOG_RETENTION_DAYS=30
    depends_on:
      - 9rtk-router
    healthcheck:
      test: ["CMD", "/opt/venv/bin/python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9090/healthz', timeout=3)"]
      interval: 15s
      timeout: 5s
      retries: 3
      start_period: 10s

volumes:
  9router_data:
  9rtksync_logs:

networks:
  9rtksync-net:
    name: 9rtksync-net
    # The stack gets its own network. On the default network two stacks on the
    # same daemon resolve the same short name, and there is no telling which
    # gateway the synchronizer connected to.
```

Then open **http://localhost:9091**.

### Why these details matter

- **`9router_data` is shared.** The synchronizer reads and writes the same SQLite file the
  gateway uses; without the shared volume it has nothing to heal.
- **`${HOME}` is mounted read-only.** Antigravity and Gemini CLI credentials live in the host
  home (`~/.gemini/`, `~/.config/antigravity/`). Read-only is enough — the synchronizer never
  writes there.
- **The port is bound to `127.0.0.1`.** The panel reads credential metadata; it must not be
  reachable from the internet.
- **A named volume for the logs.** Otherwise they die with the container. See [Logging](Logging.md).

---

## Local virtual environment

Install [Python 3.10 or later](https://www.python.org/downloads/) and [Git](https://git-scm.com/downloads) for the source checkout. CI tests Python 3.10 through 3.14, and the official Docker image uses Python 3.14.

```bash
git clone https://github.com/pathbit/9RTKSync.git
cd 9RTKSync

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e .
```

### Commands

```bash
# Connection and combo status, no changes written
9RTKSync --status --db-path ~/.9router/data/db/data.sqlite

# One immediate synchronization pass
9RTKSync --once --db-path ~/.9router/data/db/data.sqlite

# Continuous daemon with the dashboard
9RTKSync --daemon --db-path ~/.9router/data/db/data.sqlite

# Daemon without the web server
9RTKSync --daemon --no-web
```

`--db-path` is optional: without it the synchronizer probes the usual locations. See
[Configuration](Configuration.md).

---

## Running the tests

```bash
source .venv/bin/activate
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py"
```

Or with no local install at all:

```bash
./run_tests.sh
```

---

## Upgrading

```bash
docker compose pull 9rtk-sync
docker compose up -d 9rtk-sync
```

State that survives upgrades lives in the data volume: `.dashboard_auth.json` (screen-set
credentials), `.dashboard_recovery` (break-glass hash) and `ui_prefs.sqlite` (interface
language). None of them are stored in the gateway's own database.

## Configuration: `.env` from the example

Everything is configured by environment variable, read from a `.env` next to the
compose file — Compose finds it on its own, with no flag.

```bash
make setup      # creates .env from .env.example, never overwriting an existing one
```

The target then lists exactly which variables were left blank. Fill them in and
bring the stack up.

`.env` is never versioned, and `.env.example` carries no secret value — a value
published in an example file is a public credential by definition. A test
guarantees every variable a compose requires exists in the example, so
`cp .env.example .env` never produces an incomplete `.env`.

## Ports

The three synchronizers listen on the **same port inside the container**
(`9090`) and publish on different host ports, so all three can run side by side.
Same for the gateways.

| Service | Inside | Published |
| :--- | :--- | :--- |
| 9Router | `20128` | `8081` |
| OmniRoute | `20128` | `8082` |
| LiteLLM | `4000` | `8083` |
| 9RTKSync panel | `9090` | `9091` |
| OmniRTKSync panel | `9090` | `9092` |
| LiteLlmRTKSync panel | `9090` | `9093` |

The article stack (`claudegravity`) keeps **`20128`**, 9Router's default port.
The repository stacks stay out of that range on purpose, so you can run the
article and all three synchronizers at once without a conflict.

All bound to `127.0.0.1`: the gateway holds real credentials and should not be
reachable from the local network.
