# Installation

English | [Português (Brasil)](Installation-pt-BR.md) | [Español](Installation-es.md)

Two supported paths: Docker (recommended) and a local Python virtual environment.
For a complete guide covering Docker run, Compose, Headroom, Tunnel, and Tailscale, see [Docker Deployment](Docker-Deployment.md).

---

## Quick start

- For Docker deployment, install [Docker with Compose](https://docs.docker.com/compose/install/). The official images support `linux/amd64` and `linux/arm64`.
- When connecting to an existing gateway, have [9Router](https://github.com/decolua/9router) running and accessible to the synchronizer.
- For local development, install [Python 3.10 or later](https://www.python.org/downloads/) and use a virtual environment. Install [Git](https://git-scm.com/downloads) to clone the repository.
- For the optional agent tools, install [Node.js 24 LTS or later](https://nodejs.org/en/download) and follow the [agent tools quick start](https://github.com/pathbit/9RTKSync/blob/main/docs/agent-tools.md).

1. Clone the repository with `git clone https://github.com/pathbit/9RTKSync.git`.
2. From the repository root, copy [`.env.example`](https://github.com/pathbit/9RTKSync/blob/main/.env.example) to `.env` and fill in `INITIAL_PASSWORD` and `JWT_SECRET`. Set `DASHBOARD_PASSWORD` to define the dashboard password in `.env`. If you leave it empty, follow the [first sign-in instructions](Authentication.md).
3. Check the shared network with `docker network inspect rtk-inference-net`. If it is missing, create it once with `docker network create rtk-inference-net`.
4. Validate the configuration and start the services with the [versioned Compose file](https://github.com/pathbit/9RTKSync/blob/main/docker-compose.example.yml).

```bash
docker compose --env-file .env -f docker-compose.example.yml config --quiet
docker compose --env-file .env -f docker-compose.example.yml up -d
```

The first command should exit successfully. After startup, open the dashboard at `http://127.0.0.1:9091`. The `/healthz` endpoint should return HTTP 200 once 9Router is ready and reachable by the synchronizer.

## Docker Compose

[`docker-compose.example.yml`](https://github.com/pathbit/9RTKSync/blob/main/docker-compose.example.yml)
is the stack to copy; [Quick start](#quick-start) brings it up, and the dashboard answers on
**http://localhost:9091**. To add the synchronizer to a gateway you already run, copy its
`9rtk-sync` service and give it your gateway's data volume and address;
[Why these details matter](#why-these-details-matter) says what must match.

The official image is published to GHCR by GitHub Actions:

```bash
docker pull ghcr.io/pathbit/9rtksync:latest
```

### Why these details matter

- **The image and `user: "1000:1000"` are those of the original gateway.** A fork or a rewrite
  may run as another uid or keep its data elsewhere: [Gateway Variants](Gateway-Variants.md)
  has the lines to change.
- **`9router_data` is shared.** The synchronizer reads and writes the same SQLite file the
  gateway uses; without the shared volume it has nothing to heal.
- **`${HOME}` is mounted read-only.** Antigravity and Gemini CLI credentials live in the host
  home (`~/.gemini/`, `~/.config/antigravity/`). Read-only is enough — the synchronizer never
  writes there.
- **The port is bound to `127.0.0.1`.** The dashboard reads credential metadata; it must not be
  reachable from the internet.
- **A named volume for the logs.** Otherwise they die with the container. See [Logging](Logging.md).

---

## Local virtual environment

Install [Python 3.10 or later](https://www.python.org/downloads/) and [Git](https://git-scm.com/downloads) for the source checkout.
CI automatically tests the two latest stable Python minor releases still under support.
Each Docker release uses the older of the two. Local Docker builds default to Python 3.14.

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
9RTKSync --status --db-path ~/.9router/db/data.sqlite

# One immediate synchronization pass
9RTKSync --once --db-path ~/.9router/db/data.sqlite

# Continuous daemon with the dashboard
9RTKSync --daemon --db-path ~/.9router/db/data.sqlite

# Daemon without the web server
9RTKSync --daemon --no-web
```

`--db-path` is optional: without it the synchronizer probes the usual locations. See
[Configuration](Configuration.md).

| Command | Exit `0` | Exit `1` |
| :--- | :--- | :--- |
| `--status` | Connections and combos listed. | The database is missing, is not a 9Router database or cannot be read and written; the cause follows `[ERROR]`. |
| `--once` | The cycle ran, or the gateway has not created its database yet. | The database was refused or cannot be written, or a connection failed; the cause follows `[ERROR] Synchronization failed:`. |

Every mode exits `2` when a numeric setting is not a number. The messages are listed in
[Gateway Variants](Gateway-Variants.md#gateways-that-are-not-supported-or-cannot-be-used).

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
docker compose --env-file .env -f docker-compose.example.yml pull 9rtk-sync
docker compose --env-file .env -f docker-compose.example.yml up -d --remove-orphans
```

`pull` comes first: without it, Compose keeps running the cached `:latest`. With a tunnel, add
`--profile tunnel` to the second command. Coming from 1.1.0, also read
[Upgrading to 1.2.0](Docker-Deployment.md#upgrading-to-120).

State that survives upgrades lives in the data volume: `ui_prefs.sqlite` (interface language and
screen-set credentials) and `.dashboard_recovery` (break-glass hash). None of them are stored in
the gateway's own database.
