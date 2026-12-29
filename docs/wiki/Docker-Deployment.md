# Docker & Docker Compose Deployment Guide

English | [Português (Brasil)](Docker-Deployment-pt-BR.md) | [Español](Docker-Deployment-es.md)

Run **9RTKSync** and **9Router** with Docker and Docker Compose.

---

## 1. Official packages and image versions

Official multi-architecture Docker images (`linux/amd64` and `linux/arm64`) are published to the GitHub Container Registry (GHCR).

Use a numeric tag to pin a release or `:latest` to follow the newest stable release. Find the current release tag in the [latest GitHub Release](https://github.com/pathbit/9RTKSync/releases/latest). To pin Compose, use the same numeric tag in its `image` field.

```bash
docker pull ghcr.io/pathbit/9rtksync:1.2.1
docker pull ghcr.io/pathbit/9rtksync:latest
docker buildx imagetools inspect ghcr.io/pathbit/9rtksync:1.2.1
```

The manifest lists `linux/amd64` and `linux/arm64`. Its `Digest` should match the value in the GitHub Release notes.

For rollback, pull the previously deployed numeric tag.

---

## Upgrading to 1.2.1

Version 1.2.1 updates the GitHub Actions that run tests and publish Docker images.
The test environment now pins `certifi` to 2026.11.20 in `uv.lock`.

If you run 1.2.0, keep your configuration and data volumes. If you pin the image, set its
tag to `1.2.1`, then pull the new image and recreate the synchronizer.

---

## Upgrading to 1.2.0

1.2.0 renames files, identifiers, routes and tools to English. Old routes, form fields, query
parameters and the compose profile `tunel` still work. What may need an action from you:

- **Run this once, in this order:** pull the new image, then recreate. With a tunnel, add
  `--profile tunnel` to the second command.

  ```bash
  docker compose -f docker-compose.example.yml pull 9rtk-sync
  docker compose -f docker-compose.example.yml up -d --remove-orphans
  ```

  Without `pull`, Compose keeps running the cached `:latest`, still 1.1.0. If you pinned a numeric
  tag, change it to `1.2.0` first. The tunnel service is now `9rtk-tunnel`: `--remove-orphans`
  removes the one started under the old name, which would otherwise keep the gateway public.
- **Sign in again.** Open sessions end when the container restarts.
- **Log tag changed.** `[PAINEL]` is now `[DASHBOARD]`. Update any alert that searches for it.
- **Renamed tools, with no shim:** `tools/testa_saida_de_rede` is now `tools/check_egress.sh`, and
  `tools/valida_docs` is now `tools/validate_docs.py`.
- **New combos:** `arsenal-supreme` and `arsenal-fast`. `arsenal-supremo` and `arsenal-rapido`
  stay for the clients that ask for them.
- **Log messages are in English.** 1.1.0 wrote them in Portuguese: update alerts that match the
  text.
- **Failed sign-ins are logged twice,** in the new words and in the 1.1.0 ones
  (`[LOGIN] credential refused on the form, from …` and
  `[LOGIN] credencial recusada no formulário, de …`), so filters such as fail2ban keep matching.
  A filter that matches any `[LOGIN]` line counts each failure twice.
- **Language.** New installations start in English. An existing installation where nobody chose a
  language stays in Portuguese. An upgrade is recognised by the files 1.1.0
  left, which may be only its log: keep the data and log folders, or it can start in English.

---

## Upgrading to 1.1.0

What may need an action from you:

- **Host logins** reach only the 9Router connection of the same account (same e-mail or refresh token), and host API keys are no longer written: add them in 9Router.
- **Native installs**: `HOST_HOME` is now used as it is. Remove `HOST_HOME=/host` from an environment copied from `.env.example`.
- **`--status`** exits 1 when the database can be read but not written.
- **Pinned images**: the example compose runs `decolua/9router:0.6.5` and `headroom:0.46.0` instead of `latest`. If yours already runs a newer release, keep your tag.
- **Dashboard host name.** A dashboard reached by a name with a dot (`panel.example.com`) needs that name in `ALLOWED_HOSTS`. IP addresses, names without a dot and the single sign-on public address are still accepted.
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

## 4. Headroom (optional)

Headroom is a proxy that compresses what your coding tool sends to 9Router. Start its profile and
point the tool at `http://127.0.0.1:8787/v1` with your 9Router key:

```bash
docker compose -f docker-compose.example.yml --profile headroom up -d
```

---

## 5. Remote access

Ports are bound to `127.0.0.1`. Read [Remote Access](Remote-Access.md) before enabling either
profile: in the wrong order, anyone who reaches the address can spend your LLM balances.

```bash
# Cloudflare: without TUNNEL_TOKEN, a quick tunnel; `docker logs 9rtk-tunnel` shows the address
docker compose -f docker-compose.example.yml --profile tunnel up -d

# Tailscale: joins your tailnet with TS_AUTHKEY and publishes nothing on it
docker compose -f docker-compose.example.yml --profile tailnet up -d
```

---

## 6. Container Healthchecks & Monitoring

Verify the status of all services:

```bash
docker compose -f docker-compose.example.yml ps
```

The synchronizer exposes `/healthz` on port 9090 (host 9091): `200 OK`, `503 DATABASE_NOT_READY`
or `503 ROUTER_SERVICE_UNREACHABLE`. What each one means is in
[Troubleshooting](Troubleshooting.md#healthz-answers-503).
