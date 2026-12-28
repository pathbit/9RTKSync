# Architecture

English | [Português (Brasil)](Architecture-pt-BR.md) | [Español](Architecture-es.md)

9RTKSync is a sidecar. It shares the 9Router SQLite file through a Docker volume and repairs the
state the gateway keeps about its own connections.

```
        ┌───────────────────────────────┐
        │  host home (read-only mount)  │
        │  ~/.gemini, ~/.config/…       │
        └───────────────┬───────────────┘
                        │ discovery
                        ▼
 ┌────────────┐   ┌───────────┐   shared volume   ┌──────────────┐
 │  browser   │──►│ 9RTKSync  │◄─────────────────►│ data.sqlite  │
 │  :9091     │   │  :9090    │                   │ providerConn │
 └────────────┘   └─────┬─────┘                   └──────▲───────┘
                        │ HTTP probe                     │
                        ▼                                │
                  ┌───────────┐                          │
                  │  9Router  │──────────────────────────┘
                  │  :20128   │
                  └───────────┘
```

---

## Modules

| Module | Responsibility |
| :--- | :--- |
| `cli.py` | Argument parsing, bootstrap of logging and the recovery credential, entry points. |
| `daemon.py` | `SyncEngine.sync_all()` — one full pass over every connection. |
| `cron.py` | Background scheduler; keeps per-cycle history with the actions each produced. |
| `gateway.py` | Everything that knows what THIS gateway stores and where: SQLite reads and writes against `providerConnections` and `combos`, the HTTP model catalog, and the `load_dashboard_data()` seam. |
| `identity.py` | The only file that may differ from the sibling dashboards: name, gateway, palette, icon, ports, cookie names. |
| `models.py` | `ConnectionRecord` and its derived properties (`is_oauth`, `is_local`, `remaining_seconds`, `health_status`). |
| `normalizer.py` | Credential-format self-healing and stale-lock removal. |
| `discovery.py` | Finds provider credentials on the host filesystem. |
| `providers/` | One handler per credential family: Google, generic OAuth, API key, local. |
| `combos.py` | Keeps the fallback combos registered; a combo is written only when it changed, and `COMBOS_SYNC_ENABLED=0` switches this off. |
| `web.py` | HTTP server, routing, actions. |
| `render.py` | Server-side HTML rendering. |
| `i18n.py`, `prefs.py` | Interface language and its SQLite persistence. |
| `auth.py`, `logs.py` | Credential rules and the persistent file log. |
| `legacy.py` | Old routes, form fields, query parameters and log tags that are still accepted. |

---

## One synchronization pass

`SyncEngine.sync_all()` first refuses a database it cannot use (see
[Gateway Variants](Gateway-Variants.md#gateways-that-are-not-supported-or-cannot-be-used)). Then,
per connection:

1. **Self-heal the format.** `normalize_connection_data()` rewrites an `expiresAt` stored as a
   number, a numeric string or text without a time zone as ISO 8601 text with milliseconds and
   `Z`, derives it from `expiresIn` when absent, drops an expired
   `rateLimitedUntil` (resetting `backoffLevel`) and removes expired `modelLock_*` entries. A lock
   that is still running is left alone.
2. **Pick a handler.** The first provider whose `can_handle()` matches wins. A connection whose
   credential the gateway encrypted at rest gets none: it is only monitored.

   | Handler | Matches |
   | :--- | :--- |
   | `GoogleProvider` | Antigravity, Gemini CLI |
   | `GenericOAuthProvider` | Claude, Copilot, Codex, Kiro, Windsurf and other OAuth families |
   | `ApiKeyProvider` | Static API keys |
   | `LocalProvider` | Ollama, vLLM, LM Studio, OpenAI-compatible, any local `baseUrl` |

3. **Renew or probe.** `GoogleProvider` renews when the remaining validity drops below
   `REFRESH_MARGIN`, when the connection carries an error, or when a rate-limit lock is running —
   then at most once per hour, and the renewal leaves the lock in place. `GenericOAuthProvider`
   renews inside the margin when the connection carries a `clientId` and the token endpoint is
   known; otherwise the gateway's own refresh stays in charge. `LocalProvider` queries the
   instance's model catalog. `ApiKeyProvider` asks the provider whether the key is still accepted.
4. **Write back.** Only when something changed, and only while the row still holds what was read
   at the start of the cycle: a row the gateway rewrote in the meantime is left for the next one.

A row that cannot be read or handled is reported and does not stop the cycle for the others.

The fallback combos are synchronized twice: before the first connection, from what the database
holds then, and after the last one, so that an account refused in a cycle leaves the combos in
that same cycle.

Every action is recorded twice: in the file log, and in the cycle entry the dashboard's **Logs**
button shows.

---

## Credential discovery on the host

`HostDiscoveryEngine` scans the read-only host mount for provider credential files — Antigravity
and Gemini CLI tokens under `~/.gemini/` and `~/.config/antigravity/`, plus any path given in
`ANTIGRAVITY_TOKEN_PATH`. A fresher refresh token found on the host is promoted into the gateway
connection of the same account (same e-mail or same refresh token), which is what lets a local
`gemini auth login` heal a stale gateway account. An Antigravity login is not used for a Gemini CLI
account, or the other way round. A host API key is compared and reported, never written.

---

## Interoperating with the gateway's format

The synchronizer and the gateway share a database, so they must agree on how values are shaped.
Two conventions matter:

- **`expiresAt`.** 9Router keeps connection state inside a JSON `data` column. 9RTKSync writes
  ISO 8601 text with milliseconds and `Z`, the shape every variant tested reads: the rewrites in
  Go and Rust read only RFC 3339 text and stop refreshing a row whose expiry is a number.
- **`testStatus`.** `"ok"` and `"active"` both read as healthy; `"active"` is what triggers the
  gateway's own health-state reset. A key the provider refused is written as `error`, the word the
  gateway's own connection test writes; a local instance that did not answer is written as
  `unreachable`; what the probe found goes in `credentialState`, which only the synchronizer reads.
  Measured on 9Router 0.6.5: chat requests still reach an account in `error`, but its models leave
  the live part of `/v1/models`, which is why the local probe, run from the synchronizer's network,
  does not write it. Read in the sources, not measured: 9RouterX and 9router-rs do not choose
  accounts by `testStatus`; 9router-go parks only the exact value `reauth_required`.

The sibling project targets a relational schema where the same field is a TEXT column, and the
rules are different. Getting this wrong silently disables the gateway's proactive refresh — see
[Upstream Fixes](Upstream-Fixes.md).

---

## Web layer

- `ThreadingHTTPServer` with `daemon_threads`, so a slow request does not block the health probe.
- The gateway probe is cached for 30 s, so `/healthz` does not cost an outbound HTTP call per
  call.
- Client disconnects (`BrokenPipe`, `ConnectionReset`, `ConnectionAborted`) are swallowed; real
  errors still reach the default handler.
- Every page is built by `render.py` with the data already embedded — the database never leaves
  the server process.
- Actions are POST-Redirect-GET under `/actions/*`.

---

## State owned by the synchronizer

Written next to the database (or `DATA_DIR`), never inside the gateway's schema:

| File | Contents |
| :--- | :--- |
| `ui_prefs.sqlite` | Interface language, credentials set from the screen (hashed), single sign-on settings. |
| `.dashboard_recovery` | Break-glass hash, mode `0600`. |
| `.sso_client_secret` | OIDC client secret typed on the screen, mode `0600`. |
| `.dashboard_auth.json` | Left by older versions; read until the password is next changed, then removed. |
| `logs/9rtksync.log` | Rotating persistent log. |
