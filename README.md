# 9RTKSync · 9Router Universal Token & Connection Synchronizer

English | [Português (Brasil)](README.pt-BR.md) | [Español](README.es.md)

[![CI](https://github.com/pathbit/9RTKSync/actions/workflows/ci.yml/badge.svg)](https://github.com/pathbit/9RTKSync/actions/workflows/ci.yml)
[![Release and Docker Package](https://github.com/pathbit/9RTKSync/actions/workflows/release.yml/badge.svg)](https://github.com/pathbit/9RTKSync/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Docker Package](https://img.shields.io/badge/docker-ghcr.io%2Fpathbit%2F9rtksync-blue)](https://github.com/pathbit/9RTKSync/pkgs/container/9rtksync)

**9RTKSync** keeps the accounts of a [9Router](https://github.com/decolua/9router) gateway working.
It renews OAuth tokens before they expire, rewrites expiry values the gateway cannot read, clears
expired rate-limit locks and shows why each account was or was not renewed.

Sibling projects: [OmniRTKSync](https://github.com/pathbit/OmniRTKSync) for OmniRoute and
[LiteLlmRTKSync](https://github.com/pathbit/LiteLlmRTKSync) for LiteLLM.

## Features

- **Expiry repair.** A value the gateway cannot read stops its own refresh. 9RTKSync rewrites it as
  ISO 8601 and leaves a value that already carries a time zone alone.
- **OAuth renewal.** Google Antigravity and Gemini CLI accounts are renewed 15 minutes before expiry
  (`REFRESH_MARGIN`). Claude, GitHub Copilot, Codex, Kiro and Kimi accounts are renewed when the
  connection carries its own `clientId`; an account with no known token endpoint (Windsurf) is only
  monitored. Host API keys are compared, never written.
- **Rate-limit locks.** Expired `rateLimitedUntil` and `modelLock_*` locks are removed and
  `backoffLevel` is reset. A running lock is left alone.
- **Combos.** `arsenal-supreme`, `arsenal-fast`, `arsenal-offline`, `claudegravity-fallback` and
  `claudegravity-thinking`, plus `arsenal-supremo` and `arsenal-rapido` for clients that still ask
  for them. A combo lists only models of enabled, accepted accounts. `COMBOS_SYNC_ENABLED=0` leaves
  the gateway's combos alone.
- **Dashboard.** Rendered on the server, on port `9090` in the container, published on
  `127.0.0.1:9091`.

## Quick start

You need [Docker with Compose](https://docs.docker.com/compose/install/) and [Git](https://git-scm.com/downloads).

```bash
git clone https://github.com/pathbit/9RTKSync.git
cd 9RTKSync
cp .env.example .env    # fill in INITIAL_PASSWORD and JWT_SECRET
docker network create rtk-inference-net    # once; skip if it exists
docker compose --env-file .env -f docker-compose.example.yml up -d
```

Open `http://127.0.0.1:9091`. `/healthz` answers 200 when 9Router is ready and reachable.

Using a fork or rewrite of 9Router? See [Gateway Variants](docs/wiki/Gateway-Variants.md).

## Signing in

User `admin` (or `DASHBOARD_USER`), password `DASHBOARD_PASSWORD` from `.env`. There is no factory
password: with it empty, read the recovery credential and set a password on the screen
([Authentication](docs/wiki/Authentication.md)):

```bash
docker exec 9rtk-sync cat /app/data/db/.dashboard_recovery
```

## Images

```bash
docker pull ghcr.io/pathbit/9rtksync:1.2.2
docker pull ghcr.io/pathbit/9rtksync:latest
```

A numeric tag pins a release; `:latest` follows the newest stable one. The
[latest GitHub Release](https://github.com/pathbit/9RTKSync/releases/latest) lists the version and the
digest. [`docker-compose.example.yml`](docker-compose.example.yml) is the stack to copy. To add the
synchronizer to a gateway you already run, copy its `9rtk-sync` service: same data volume and `user:`, `DB_PATH`, `ROUTER_URL`.

## Documentation

Start at the [wiki home](docs/wiki/Home.md): installation, every environment variable, the
dashboard, sign-in, logging and troubleshooting. Upgrading from 1.1.0: `pull` the new image before
`up -d --remove-orphans`, and read
[Upgrading to 1.2.0](docs/wiki/Docker-Deployment.md#upgrading-to-120).

## Development

Requires Python 3.10 or later. CI automatically tests the two latest stable Python minor releases still under support.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
make test    # or, with Docker only: make test-container
```

For a local run, point `ROUTER_URL` at your gateway, set `WEB_HOST=127.0.0.1` and remove `DB_PATH`, `HOST_HOME` and `LOG_DIR`. Then:

```bash
9RTKSync --status --db-path /path/to/data.sqlite
9RTKSync --once --db-path /path/to/data.sqlite
9RTKSync --daemon --db-path /path/to/data.sqlite
```

`docker-compose.test.yml` is a live bench (a real gateway plus the synchronizer). To check a built image: `pip install ".[test]"`, `docker build -t 9rtksync:test .`, then
`TEST_DOCKER_IMAGE=9rtksync:test python3 -m unittest tests/test_container.py`.

Agent tooling: [AgentDevKit resources](.pbai4devs/README.md),
[project selection](.pbai4devs/project.json), [guide](docs/agent-tools.md).

## Contributing

- `main` is the only branch and it is protected: open a pull request from a fork and wait for CI.
- Commits carry the human contributor's identity. Coding agents never sign commits or add agent
  attribution.
- Report bugs and ask for providers in [GitHub Issues](https://github.com/pathbit/9RTKSync/issues).
- Upstream gateway: [9Router on GitHub](https://github.com/decolua/9router).

## License

MIT. See [LICENSE](https://github.com/pathbit/9RTKSync/blob/main/LICENSE).

Developed with ❤️ by [Pathbit](https://www.pathbit.com.br/)
