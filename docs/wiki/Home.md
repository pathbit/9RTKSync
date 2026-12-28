# 9RTKSync

**9Router Universal Token & Connection Synchronizer** — a high-availability guardian for
[9Router](https://github.com/decolua/9router) gateways. It keeps OAuth accounts alive, heals
credential formats the gateway cannot read, clears stale rate-limit locks, and reports exactly
why each connection was or was not renewed.

The source of these guides is [`docs/wiki/`](https://github.com/pathbit/9RTKSync/tree/main/docs/wiki) in the main repository. Open a pull request there to update the guides. GitHub Actions republishes them when changes reach `main` after the Wiki has been initialized.

---

## Pages

| Page | What it covers |
| :--- | :--- |
| [Installation](Installation.md) | Docker Compose and local virtual environment |
| [Docker Deployment](Docker-Deployment.md) | Docker run, Compose, Headroom, Caveman, Tunnel, Tailscale |
| [Configuration](Configuration.md) | Every environment variable — the full headless contract |
| [Gateway Variants](Gateway-Variants.md) | Forks and rewrites of 9Router: which ones work, and what to set for each |
| [Dashboard](Dashboard.md) | The server-rendered panel, language switcher, cron logs |
| [Authentication](Authentication.md) | Credentials, headless mode, break-glass recovery |
| [Single Sign-On](Single-Sign-On.md) | Optional OIDC sign-in beside the local form, and how to get back in when the provider is down |
| [Logging](Logging.md) | Persistent file log, rotation, 30-day retention |
| [Architecture](Architecture.md) | How the sync engine talks to the 9Router database |
| [Remote Access](Remote-Access.md) | Tunnel, Tailscale, and what has to be on before either |
| [Egress Testing](Egress-Testing.md) | A bench that proves where the traffic actually leaves from |
| [Egress and Multi-Session](Egress-And-Multi-Session.md) | Why several accounts sharing one outbound address is the risk, and what the gateway models |
| [Licensing and Capacity](Licensing-And-Capacity.md) | How many subscriptions for how many developers, and which field answers it |
| [Troubleshooting](Troubleshooting.md) | Concrete symptoms and what they actually mean |
| [Upstream Fixes](Upstream-Fixes.md) | Bugs found in the gateways and the patches sent upstream |

---

## What it does

**Credential format healing.** 9Router stores `expiresAt` inside a JSON `data` column. When a
value arrives in a shape the gateway's parser rejects, its proactive refresh silently stops
firing for that connection and the account 401s until someone re-authenticates by hand.
9RTKSync normalizes those values on every sweep.

**Proactive OAuth renewal.** Google Antigravity and Gemini CLI tokens are refreshed before they
expire, using a configurable margin (`REFRESH_MARGIN`, default 15 minutes). Credentials found on
the host (`~/.gemini/`, `~/.config/antigravity/`) are synced into the connection of the same
account only (same e-mail or same refresh token). A host API key is reported, never written.

**Rate-limit unlocking.** Expired `rateLimitedUntil` locks and stale `modelLock_*` entries are
removed, and `backoffLevel` is reset, so a connection stops being skipped once its cooldown has
actually passed. A lock that is still running is left alone.

**Local provider health.** Ollama, vLLM, LM Studio and any OpenAI-compatible local instance are
probed for their model catalog ([which addresses count as local](Dashboard.md#local-providers)). A local instance that stops answering shows as `Unreachable`
instead of being assumed healthy.

**Server-rendered dashboard.** Port `9090` inside the container (published on `9091`), bound to
loopback. The page is assembled on the server with the data already embedded — the browser never
queries the SQLite database.

---

## The sibling project

If you run [OmniRoute](https://github.com/cheaper-inference/OmniRoute) instead of 9Router, use
[OmniRTKSync](https://github.com/pathbit/OmniRTKSync), which targets that gateway's relational
schema. The two projects share the same dashboard, logging, authentication and configuration
contract; only the database layer and the provider set differ. For a
[LiteLLM](https://github.com/BerriAI/litellm) proxy there is a third sibling,
[LiteLlmRTKSync](https://github.com/pathbit/LiteLlmRTKSync): it shares the authentication, session
and logging code, but reads the proxy's administrative API and never writes to the gateway.

The three synchronizers listen on **port 9090 inside their container**. The published host
ports differ so they can run side by side: `9091` for 9RTKSync, `9092` for OmniRTKSync, `9093`
for LiteLlmRTKSync.

---

## Signing in to the dashboard

**http://localhost:9091**, user `admin` (or `DASHBOARD_USER`). There is no factory
password: set `DASHBOARD_PASSWORD` in `.env`, or sign in with the recovery credential generated on
first boot. See [Authentication](Authentication.md).

## License

MIT — see [LICENSE](https://github.com/pathbit/9RTKSync/blob/main/LICENSE).

Built by [Pathbit](https://www.pathbit.com.br/).
