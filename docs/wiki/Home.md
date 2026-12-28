# 9RTKSync

English | [Português (Brasil)](Home-pt-BR.md) | [Español](Home-es.md)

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
| [Docker Deployment](Docker-Deployment.md) | Docker run, Compose, Headroom, Tunnel, Tailscale |
| [Configuration](Configuration.md) | Every environment variable |
| [Gateway Variants](Gateway-Variants.md) | Forks and rewrites of 9Router: which ones work, and what to set for each |
| [Dashboard](Dashboard.md) | The server-rendered dashboard, language switcher, cron logs |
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

## License

MIT — see [LICENSE](https://github.com/pathbit/9RTKSync/blob/main/LICENSE).

Built by [Pathbit](https://www.pathbit.com.br/).
