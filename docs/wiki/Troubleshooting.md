# Troubleshooting

English | [Português (Brasil)](Troubleshooting-pt-BR.md) | [Español](Troubleshooting-es.md)

Concrete symptoms, what they actually mean, and what to do.

---

## "The cron ran several times and never renewed the Antigravity token"

**Usually not a bug.** A token is only renewed once its remaining validity drops below
`REFRESH_MARGIN` (default 900 s = 15 min). A connection showing *24 min* remaining is correctly
left alone — renewing early would burn refresh-token rotations for nothing.

The dashboard states this per connection, under **Renewal diagnosis** in the details modal —
the button at the end of the connection row:

> Outside the 15 min margin: renewal expected in ~9 min

**When it *is* a problem:** the diagnosis says something else.

| Diagnosis | Meaning | Action |
| :--- | :--- | :--- |
| `No expiry recorded` | The connection has no `expiresAt`. | It will be renewed on the next sweep; if it persists, check the gateway wrote the field. |
| `The stored expiry cannot be read` | `expiresAt` holds a value that is not a date. | Fix it in the gateway, or reconnect the account. |
| `Token expired` | Renewal is due but has not succeeded. | Open **Logs** on the scheduler card — the failing cycle carries the provider error. |
| `Local instance did not answer the model catalog` | The local Ollama/vLLM is down. | Check the instance and its `baseUrl`. |

If you want renewal to happen sooner, raise the margin rather than shortening the interval:

```
REFRESH_MARGIN=1800     # renew during the last 30 minutes
```

---

## The local Ollama shows up but without its models

The connection is classified as **Local** and probed on `/api/tags` and `/v1/models`. If the
model list is empty:

- The connection has no `baseUrl` — the gateway stores it on the provider record; check it in the
  9Router UI.
- The container cannot reach the host instance. From inside the container, `localhost` is the
  container, not your machine. Use `host.docker.internal` (Docker Desktop), or the service name
  if the instance runs in Docker on the same network. A LAN IP address is not recognised as
  local, so it is not probed (see [Local providers](Dashboard.md#local-providers)).
- The instance requires an API key the connection does not carry.
- The instance answers with a redirect (`http` to `https`, a trailing slash) and requires a key.
  The key is sent to the stored address only, never to the redirect target, and the message
  ends with `after a redirect: the key is not sent to the address the instance pointed at`.
  Store the final address as `baseUrl`.

A local instance that does not answer shows the **Unreachable** badge — deliberately, so a dead
instance is not silently reported as healthy.

---

## The dashboard shows stale data

The page is rendered on the server and served with `Cache-Control: no-store`, so a reload always
re-reads the database.

If the numbers still look wrong, the synchronizer may not be writing at all — check
[`GET /healthz`](#healthz-answers-503).

---

## I forgot the dashboard password

Sign in with user `admin` and the **recovery credential** as the password. The value is never
written to the log; it is on disk, in `DATA_DIR` or next to `DB_PATH` when `DATA_DIR` is unset:

```bash
docker exec 9rtk-sync cat /app/data/db/.dashboard_recovery
```

To pin your own instead of relying on the generated one, set `DASHBOARD_RECOVERY_HASH` in the
service's `environment` and recreate the container. See [Authentication](Authentication.md).

---

## Changing the password from the dashboard answers `409 Conflict`

The service is in headless mode: `DASHBOARD_PASSWORD` is set in the environment, which makes the
environment the source of truth. Change it there and restart, or comment it out to hand control
back to the dashboard.

---

## `/healthz` answers 503

| Answer | Meaning |
| :--- | :--- |
| `200 OK` | The file at `DB_PATH` is a 9Router database, this process can read and write it, and the gateway answers. |
| `503 DATABASE_NOT_READY` | The file does not exist yet, is not a 9Router database, or cannot be read and written by this user. Checked first. |
| `503 ROUTER_SERVICE_UNREACHABLE` | The database is fine and `ROUTER_URL` gives no answer, or an HTTP status of 500 or above. The probe is kept for 30 s. |

The body does not say which cause it is. `docker exec 9rtk-sync 9RTKSync --status` prints it and
exits `1`. When the database was refused, every cycle also writes the cause to the log as an
`[ERROR]` line. A stack that has just come up answers `DATABASE_NOT_READY` until the gateway
creates its database.

---

## `No access to the gateway database ...`

**Cause:** the synchronizer runs with a uid that may not read and write the gateway's file. The
message names both: `this process runs as uid:gid 1000:1000 and /app/data/db belongs to 10001:10001`.
**Fix:** put the owner's uid:gid in the `user:` line of the `9rtk-sync` service and mount the data
volume read-write. Values for each gateway in [Gateway Variants](Gateway-Variants.md#what-to-set).

---

## `... is not a 9Router database`

**Cause:** `DB_PATH` points at a file that is not the gateway's: another project's database, or one
without the `providerConnections` table or one of its columns. Nothing is written to it.
**Fix:** point `DB_PATH` at the gateway's `data.sqlite` (`/app/data/db/data.sqlite` in the example;
other gateways in [Gateway Variants](Gateway-Variants.md#what-to-set)).

---

## `No SQLite database at ..., and .../db.json exists`

**Cause:** the gateway keeps its state in a JSON file: n9router does, and so did 9Router before it
moved to SQLite. **Fix:** none in the synchronizer, which works only with the SQLite store; use a
gateway from the table in [Gateway Variants](Gateway-Variants.md#compatibility). A gateway that is
still migrating is picked up by the next cycle.

---

## `Recovery credential generated ..., but it could not be saved`

**Cause:** the folder for the synchronizer's own files (`DATA_DIR`, or the folder of `DB_PATH`)
cannot be written by this process, usually together with `No access to the gateway database`. The
credential is valid only until the process ends and cannot be read anywhere.
**Fix:** correct the `user:` line as above, or point `DATA_DIR` at a folder this process can write,
or pin your own value with `DASHBOARD_RECOVERY_HASH`.

---

## The Registered models card says the gateway issues no active key

**Cause:** the gateway hands its model catalog only to a key it issued, and its database holds
none that can be sent: no active key, or only a hash or a mask of each one.
**Fix:** create a key in the gateway; when the gateway stores only the hash, set `ROUTER_API_KEY`
to a key in clear. Which gateways need it: [Gateway Variants](Gateway-Variants.md#the-model-catalog-and-router_api_key).

---

## Log files are not being written

The file log is best-effort — the synchronizer never refuses to start because of it. On startup
you will see:

```
[LOG] Log file unavailable in /app/logs: [Errno 13] Permission denied: '/app/logs/9rtksync.log'
```

Fix the volume permissions, or point `LOG_DIR` somewhere writable. Events keep going to stdout
while `LOG_TO_STDOUT=1`.

---

## The synchronizers fight over the same port

They listen on **9090 inside their own container** by design. Only the published host port
differs: `9091` for 9RTKSync, `9092` for OmniRTKSync, `9093` for LiteLlmRTKSync. If you changed
`WEB_PORT`, change it in one container only — there is no reason for the internal ports to
differ.

---

## Connections keep getting skipped by the gateway

Two separate causes, worth telling apart:

- **Expired rate-limit lock.** The synchronizer removes `rateLimitedUntil` and `modelLock_*`
  entries once they have expired, and resets `backoffLevel` with the former. Check the scheduler
  **Logs** for `Expired rateLimitedUntil lock successfully cleared`. A lock that is still running
  is the gateway's cooldown: it stays until it expires, and renewing the token does not lift it.
- **A gateway-side parsing bug.** Both upstream gateways had a bug where a credential expiry in
  certain shapes silently disabled their own proactive refresh. See [Upstream Fixes](Upstream-Fixes.md).
