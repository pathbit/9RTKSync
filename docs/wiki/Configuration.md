# Configuration

Everything is reachable from the environment. You never have to open the dashboard to configure
the service — that is a hard contract, covered by `tests/test_config_env.py`.

Values are read from the process environment first, then from a `.env` file in the working
directory (`load_dotenv` never overwrites a variable that is already set).

Switches (`CRON_ENABLED`, `COMBOS_SYNC_ENABLED`, `CREDENTIAL_CHECK_ENABLED`,
`ENABLE_WEB_DASHBOARD`) are on with `1`, `true`, `yes` or `on`, in any case; any other word
switches the feature off, and an empty value keeps the default. A numeric setting
(`SYNC_INTERVAL`, `CRON_INTERVAL`, `REFRESH_MARGIN`, `WEB_PORT`, `CREDENTIAL_CHECK_TIMEOUT`) that
is not a number stops the start with exit code `2` and a message naming the variable.

---

## Database and host discovery

| Variable | Default | Description |
| :--- | :--- | :--- |
| `DB_PATH` | auto-detected | Path to the 9Router SQLite file. When unset, the first existing candidate wins: `/app/data/db/data.sqlite`, `/app/data/data.sqlite`, `/app/data/storage.sqlite`, `~/.9router/data/db/data.sqlite`, `~/.9router/data.sqlite`, `~/.9router/db/data.sqlite`, `/data/db/data.sqlite` (`~` is `HOST_HOME`). |
| `HOST_HOME` | auto-detected | Host home directory mounted into the container. Unset, it falls back to `/root/host`, then `/host`, then the process home. Set, it is used as it is: if the folder does not exist or the container user cannot enter it, no host credential is discovered and a `WARNING` names it. The example mounts it at `/host`: a container user other than root cannot enter `/root`, so a home mounted under it is never read. The files are read as the container user (the `user:` line): a credential file that this uid may not read (such a file is usually mode `0600` and owned by your user on the host) is skipped with no log line. On a host whose user is not that uid nothing is discovered until the uid is given read access to the files and to the folders above them. |
| `DATA_DIR` | — | Base directory for the panel's own state files (`ui_prefs.sqlite`, `.dashboard_recovery`, `.sso_client_secret`). Defaults to the directory holding `DB_PATH`. |
| `ANTIGRAVITY_TOKEN_PATH` | — | Extra path to an Antigravity/Gemini credential file. It is tried after the built-in locations of the standalone token and before `oauth_creds.json`. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | — | OAuth client used to renew Google accounts, when neither the connection nor the host login carries one. |
| `ANTIGRAVITY_CLIENT_ID`/`_SECRET`, `GEMINI_CLI_CLIENT_ID`/`_SECRET` | — | A pair per tool, which wins over `GOOGLE_CLIENT_*`. In 9Router 0.6.5 the values are in `open-sse/providers/registry/{antigravity,gemini-cli}.js`. |
| `MODULE` | `all` | Which combos to sync: `all` (or `0003`) manages the five (`arsenal-supremo`, `arsenal-rapido`, `arsenal-offline`, `claudegravity-fallback`, `claudegravity-thinking`); any other value manages only the two `claudegravity-*`. A model is kept only when its provider has an enabled, accepted account (`ag` = Antigravity); `arsenal-offline` takes a model of the local Ollama connection (`ollama-local`). |

---

## Gateway connectivity

| Variable | Default | Description |
| :--- | :--- | :--- |
| `ROUTER_URL` | `http://127.0.0.1:20128` | Base URL of the 9Router gateway, used by `/healthz` and by the **Test connection** button. |
| `ROUTER_API_KEY` | *(empty)* | A key of the gateway, in clear, sent as the bearer when the panel reads the model catalogue (`/v1/models`). Set, it is used instead of the key read from the gateway database, and it is never logged or drawn. Needed when the gateway stores its keys only as a hash or a mask: see [Gateway Variants](Gateway-Variants.md). |

The gateway probe result is cached for 30 seconds.

---

## Synchronization and scheduling

| Variable | Default | Description |
| :--- | :--- | :--- |
| `SYNC_INTERVAL` | `300` | Seconds between synchronization passes. |
| `REFRESH_MARGIN` | `900` | Seconds of remaining validity below which a token is renewed. |
| `CRON_INTERVAL` | inherits `SYNC_INTERVAL` | Dedicated interval for the scheduler, when you want it to differ from the sync pass. |
| `CRON_ENABLED` | `1` | `0` disables the automatic scheduler entirely. Synchronization then only happens on a manual trigger (`--once`, the **Sync now** button, or `POST /api/sync`). |
| `COMBOS_SYNC_ENABLED` | `1` | `0` leaves the gateway's combos alone: the cycle inserts, updates and removes none. With `1` a managed combo is written only when its models or kind changed. |
| `CREDENTIAL_CHECK_ENABLED` | `1` | Asks each provider whether the stored credential is still accepted. `0` turns the live check off and the panel falls back to reporting `Not checked`. A credential the gateway encrypted at rest is never sent, so it is not checked either. The credential goes only to the address it is stored for: when that address redirects, also to itself (`http` to `https`, a trailing slash), the key does not follow and the check reports `unreachable` with `Redirected: the credential is not sent to another address`. Store the final address in the connection. |
| `CREDENTIAL_CHECK_TIMEOUT` | `8` | Seconds allowed per credential probe. |

> **A token is only renewed inside the margin.** With the defaults, a token with 24 minutes left
> is *not* renewed, because 24 min > 15 min. That is correct behavior, not a failure — the
> dashboard states the reason per connection. See [Troubleshooting](Troubleshooting.md).

---

## Web dashboard

| Variable | Default | Description |
| :--- | :--- | :--- |
| `ENABLE_WEB_DASHBOARD` | `1` | `0` runs the synchronizer headless, with no HTTP server at all. |
| `WEB_HOST` | `0.0.0.0` | Listen interface **inside** the container. Keep the published port bound to `127.0.0.1` on the host. |
| `WEB_PORT` | `9090` | Internal port. Identical in the three synchronizers; the published host port is what differs (`9091` here, `9092` for OmniRTKSync, `9093` for LiteLlmRTKSync). |
| `ALLOWED_HOSTS` | *(empty)* | Extra names the panel answers to, comma separated (`*` accepts any). IP addresses, names without a dot and the single sign-on public address are always accepted; any other `Host` receives `421`. |
| `TRUSTED_PROXIES` | *(empty)* | Reverse proxies whose `X-Forwarded-For` is believed, as addresses or networks (`172.18.0.0/16`), so the attempt ceiling counts the visitor and not the proxy. |

---

## Authentication

| Variable | Default | Description |
| :--- | :--- | :--- |
| `DASHBOARD_USER` | `admin` | Panel user. |
| `DASHBOARD_PASSWORD` | *(empty)* | Panel password. Left empty, the first sign-in uses the recovery credential generated on first boot. |
| `DASHBOARD_RECOVERY_HASH` | generated | Break-glass credential: sign in as `admin` with this value as the password. When unset, a random value is generated on first boot, stored with mode `0600` in `.dashboard_recovery` and never logged. |

**Headless mode.** Setting `DASHBOARD_PASSWORD` makes the environment the source of truth
(`DASHBOARD_USER` alone does not): the credentials saved from the screen are ignored, and changing
the password from the panel answers `409 Conflict`. Comment the variable out to hand control
back to the dashboard.

Full rules in [Authentication](Authentication.md).

**Single sign-on.** Two variables, and everything else is configured from the screen:

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `OIDC_CLIENT_SECRET` | *(empty)* | Client secret of the OIDC application. Set here, the environment wins over the file the screen writes, and the screen locks the field. Left empty, the panel stores the secret in `.sso_client_secret` with mode `0600`, next to the recovery credential. |
| `SSO_DISABLED` | `0` | `1` switches single sign-on off without touching the database — the emergency way back in when the identity provider is down. |

Full rules in [Single Sign-On](Single-Sign-On.md).

---

## Logging

| Variable | Default | Description |
| :--- | :--- | :--- |
| `LOG_DIR` | `<DB_PATH dir>/logs` | Directory for log files. Falls back to `~/.9rtksync/logs`. |
| `LOG_RETENTION_DAYS` | `30` | Days before rotated files are purged. Minimum `1`. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR`. |
| `LOG_TO_STDOUT` | `1` | `0` stops mirroring events on the container stdout. |

Details in [Logging](Logging.md).

---

## CLI overrides

Command-line flags take precedence over the environment for a single run:

```bash
9RTKSync --status  --db-path /path/to/data.sqlite
9RTKSync --once    --db-path /path/to/data.sqlite
9RTKSync --daemon  --db-path /path/to/data.sqlite --interval 60 --margin 1200 --port 9090
9RTKSync --daemon  --no-web
```

---

## Fully headless example

No dashboard, no interactive setup, scheduler on a one-minute cadence, logs kept for 90 days:

```yaml
environment:
  - DB_PATH=/app/data/db/data.sqlite
  - ROUTER_URL=http://9rtk-router:20128
  - SYNC_INTERVAL=60
  - REFRESH_MARGIN=1200
  - ENABLE_WEB_DASHBOARD=0
  - LOG_DIR=/app/logs
  - LOG_RETENTION_DAYS=90
  - LOG_TO_STDOUT=0
# The image ships a HEALTHCHECK that probes /healthz, which only the dashboard
# serves. With the dashboard off, that probe can never succeed and the container
# is reported unhealthy forever -- which also stops any `depends_on:
# service_healthy` from ever being satisfied. Disable the check along with the
# dashboard:
healthcheck:
  disable: true
```

> **Portugues:** a imagem traz um HEALTHCHECK que consulta `/healthz`, servido
> apenas pelo painel. Com o painel desligado a sonda nunca passa e o container
> fica eternamente marcado como *unhealthy*, travando qualquer
> `depends_on: service_healthy`. Desligue a verificacao junto com o painel, como
> no exemplo acima.
