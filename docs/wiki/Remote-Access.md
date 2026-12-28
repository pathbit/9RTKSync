# Remote access: tunnel, Tailscale and what must come first

English | [Português (Brasil)](Remote-Access-pt-BR.md) | [Español](Remote-Access-es.md)

Reaching the gateway from another machine — your laptop away from home, a
teammate, a phone — has three usual answers. They differ in who can reach you,
and the order in which you turn things on decides whether that is safe.

> **This page is about getting IN.** Sending traffic OUT through a chosen
> address, so each account has its own source IP, is a different problem with a
> different answer — see [Egress and Multi-Session](Egress-And-Multi-Session.md).
> Tailscale appears in both pages doing two unrelated jobs.

---

## Read this before enabling anything

The stacks in this repository set neither `REQUIRE_API_KEY` nor `REQUIRE_LOGIN`:
on 9Router 0.6.5 they **change nothing**. The gateway was started with them at
`false`, at `true`, mixed and absent, and answered every request the same way;
neither name appears in any file of its image. What decides is a
pair of settings of the gateway itself, `requireLogin` and `requireApiKey`, kept
in its database and both on in a fresh volume: the gateway of these stacks
starts with login and key required.

What follows was measured on that version, from a second container on the
gateway's network, which is where the `tunnel` and `tailnet` profiles of the
example compose stand, and from inside the gateway's own network namespace:

1. **Keep `requireApiKey` on.** The inference endpoints (`/v1`, `/v1beta`,
   `/codex`, `/responses` and their `/api` forms) are called by your coding
   tools without a dashboard session, so the key is their lock. To the second
   container they answered `401`, `API key required for remote API access`,
   without a valid key; with `requireApiKey` off, the gateway's own loopback
   was served without one. Before you expose the address, also put something
   that authenticates first in front of the gateway (a tailnet, Cloudflare
   Access, the reverse proxy of Option 3; none of them was started here):
   **whoever reaches an unprotected gateway can spend your accounts**.
2. **With `requireLogin` off, the gateway's admin surface falls open.** Its
   `/api/settings`, `/api/keys`, `/api/providers` and the rest of the gateway's
   admin routes answered `401` without a session *only while `requireLogin` was
   on*. With it off they answered `200` to the second container, and the
   gateway's `POST /api/keys` gave it a key that chat then accepted: **anyone
   who reaches the address can spend your accounts**.
3. **`INITIAL_PASSWORD` stands in until the gateway has a password of its
   own.** A fresh gateway accepted the `INITIAL_PASSWORD` value at its login and
   went on reporting `hasPassword: false`. The Profile page of its dashboard
   stores a password through the gateway's `PATCH /api/settings`; once that
   call had stored one, the `INITIAL_PASSWORD` value was refused, also after
   the container was recreated.

9Router's dashboard warns about the third point on its Endpoint & Key page.
While no password is stored, which is how these stacks start, the build of
0.6.5 shows this text in an amber warning, and the `Enable` buttons of its
tunnel rows answer `Security required:` plus the same text instead of starting
anything (read in the image's files; the page was not rendered here):

> *Change the default dashboard password before activating the tunnel.*

With `requireLogin` off the text becomes *Enable "Require login" and set a
custom password before activating the tunnel.*

So the order is not a preference:

```
1. a password stored in the gateway's Profile page
2. Require login (Profile) and Require API key (Endpoint & Key) both on
3. a key for your tools (Endpoint & Key, API Keys)
4. only then, the tunnel or Tailscale
```

Step 2 is a check in a fresh volume, where both are already on; a volume used
before keeps what was saved in it. The same two switches are
`PATCH /api/settings` of the gateway with a session (`{"requireLogin":true}`,
`{"requireApiKey":true}`): a change applied to the next request and survived a
restart.

---

## Run them as Compose profiles

The `Enable` buttons of the `Tunnel` and `Tailscale` rows in the gateway's dashboard act inside the
gateway's container, and nothing in the compose file records it. The 9Router 0.6.5 image ships
neither `cloudflared` nor `tailscale`: it downloads `cloudflared` into the data folder, and the
Tailscale install calls `curl` and `sudo`, which the image lacks too (read in the image's files;
neither button was pressed). The example compose declares both as optional services:

```bash
docker compose -f docker-compose.example.yml --profile tunnel up -d    # public URL through Cloudflare
docker compose -f docker-compose.example.yml --profile tailnet up -d   # your tailnet only
```

Without `--profile` neither starts. Follow the order above first. Neither profile was run for this
page.

**Cloudflare.** Without `TUNNEL_TOKEN` in `.env` the service starts a quick tunnel to the gateway,
and the address is in the log:

```bash
docker logs 9rtk-tunnel 2>&1 | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com'
```

That address is new on every start and public to whoever has it: good for a demo, not for daily
use. With `TUNNEL_TOKEN` (a named tunnel created at Cloudflare) the address is stable, the
destination is the one configured in the tunnel, and you can put Cloudflare Access in front, which
authenticates before the request reaches the gateway.

**Tailscale.** Create an ephemeral key at <https://login.tailscale.com/admin/settings/keys>, so the
node leaves your tailnet when the container dies, put it in `.env` as `TS_AUTHKEY`, start the
profile and read the node's name:

```bash
docker exec 9rtk-tailnet tailscale status
```

The node joins the tailnet and publishes neither the gateway nor the dashboard. To have an address
on it, use [Option 2](#option-2--tailscale-the-one-to-prefer).

---

## Option 1 — Cloudflare tunnel (built into 9Router)

The dashboard's **API Endpoint** card, on the Endpoint & Key page, has a
`Tunnel` row with an `Enable` button. In the code of 9Router 0.6.5 it downloads
`cloudflared` into the gateway's data folder, starts a Cloudflare quick tunnel
and shows a public `https://…trycloudflare.com` address that reaches your
gateway without opening any port on your router. It was not started here. What
was measured is the gate in front of it: the gateway's `/api/tunnel/enable`
answered `403`, `Local only: CLI token required`, to a second container even
with a valid session, and let a request through only from inside the gateway's
own network namespace. A browser that reaches the container through the
published port was not measured. The `tunnel` profile of the example compose
does not depend on that button.

**When it fits:** you need a URL reachable from anywhere, including devices you
do not control, and you accept that the address is public to whoever has it.

**What to know:**

- The URL is **public**. There is no allow-list — the only thing between the
  internet and your accounts is the gateway's own login and its API keys.
- The address changes every time the tunnel is re-enabled, unless you bring your
  own named Cloudflare tunnel.
- The dashboard refuses to enable while login is off or no password is stored —
  but that gate lives in the screen. On 9Router 0.6.5 the gateway's own
  `/api/tunnel/enable` let through, with `requireLogin` off, a loopback request
  with no session at all (measured with `GET`, answered `405` instead of `403`;
  the tunnel was never enabled). Do steps 1 and 2 of the order above first and
  the question does not arise.

---

## Option 2 — Tailscale (the one to prefer)

The same card has a `Tailscale` row, and it is **not** this option. In 9Router
0.6.5 its dialog is titled *Tailscale Funnel* and the code behind it runs
`tailscale funnel`, which publishes the gateway on the internet. It was not run
here: the image has no `tailscale`, `curl` or `sudo`, and the gateway's routes
behind that row answered a second container `403`, like the tunnel's. This
option is Tailscale set up by hand, below: your machine joins your private
tailnet and the gateway becomes reachable at a `100.x.y.z` address, or at a
MagicDNS name, on the port you publish on the tailnet interface (`8081` in the
recipe).

**When it fits:** almost always. Only devices you enrolled in your tailnet can
reach the gateway — the address is not public, and there is nothing for a
stranger to find.

**Setting it up by hand**, which is also how you do it for OmniRoute and LiteLLM:

```bash
# 1. On the host that runs the gateway
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up

# 2. Find the address it received
tailscale ip -4        # e.g. 100.101.102.103

# 3. Publish the gateway on the tailnet interface instead of loopback
#    (in the compose, replace 127.0.0.1 with the tailnet address)
ports:
  - "100.101.102.103:8081:20128"

# 4. From another device already in the tailnet
curl http://100.101.102.103:8081/v1/models
```

Binding to the tailnet address rather than `0.0.0.0` matters: `0.0.0.0` also
exposes the gateway to the local network — the café Wi-Fi, the office VLAN —
which is exactly what you were avoiding.

**MagicDNS** makes this readable: with it on, `http://your-host:8081` works from
any device in the tailnet, and the address survives a change of IP.

---

## Option 3 — your own reverse proxy

A VPS with Caddy or nginx in front, TLS terminated there, Basic Auth or mTLS on
top. More work, and the only option that lets you put your own authentication
layer in front of the gateway instead of relying on its own login and keys.

Worth it when several people share one gateway and you want access logs and
revocation per person — neither of which the gateway's own login gives you.

---

## Which one

| | Tunnel | Tailscale | Reverse proxy |
| :--- | :--- | :--- | :--- |
| Who can reach it | anyone with the URL | only your tailnet | whoever you let through |
| Setup | one command (the `tunnel` profile) | 3 commands | real work |
| Stable address | no (unless named) | yes (MagicDNS) | yes |
| Control in the gateway's dashboard (9Router 0.6.5) | `Tunnel` row: not started here, and its route refused a client outside the gateway's container | `Tailscale` row: it runs `tailscale funnel`, which is not the setup of Option 2 | — |
| Works for OmniRoute / LiteLLM | OmniRoute 3.8.56 has tunnel controls of its own; LiteLLM 1.115.0 has none | **yes**, same recipe | yes |
| Sensible default | for a one-off demo | **for everyday use** | shared or audited setups |

---

## After exposing it, check what you exposed

```bash
# From another device, WITHOUT credentials — both should refuse
curl -si https://<your-address>/v1/models     | head -1     # expect 401
curl -si https://<your-address>/api/settings  | head -1     # expect 401

# The synchronizer dashboard should not be exposed at all
curl -si https://<your-address>:9091/       | head -1     # expect connection refused
```

On 9Router 0.6.5 the first line answered `401` to a second container in every
state of the gateway's two settings: it shows that the gateway takes the
request for a remote one, and nothing about either setting. The second line
tells `requireLogin` apart: the gateway's `/api/settings` answered `401` while
it was on, and `200` with its settings in the body while it was off. Neither
line tells `requireApiKey` apart: confirm in the gateway's dashboard that
`Require API key` is on (Endpoint & Key page) before you expose anything. `/`
answered `307` in every state and proves nothing. These were measured between
containers, with the requests sent by a script and not by `curl`; no tunnel
and no tailnet was started in the tests.

The dashboard of this synchronizer has no reason to leave the machine: it reads the
gateway's database and shows credentials' health. Keep its port on
`127.0.0.1`. The `tunnel` profile, without `TUNNEL_TOKEN`, points at the gateway
and not at the dashboard; the dashboard only needs a stable public address for
[single sign-on](Single-Sign-On.md).

If you expose it anyway, the login is prepared for it: its own form with a
session cookie, a cap of ten attempts per address every five minutes
(**429** with `Retry-After`), a wait that doubles on each failure and a click
challenge on the form, which after three failures no client can leave out. The
form, the Basic Auth that scripts use and single sign-on each have their own window of ten. Each
refused credential leaves a `[LOGIN]` line in the log with the address, never the
user or the password.

Once an address fills a window, that door answers **429** to everything that
comes from it, the right password and the recovery credential included, until
fewer than ten of its attempts are less than five minutes old. A refused attempt is not counted. A session
that is already open keeps working. Behind a reverse proxy every visitor arrives
with the proxy's address: list the proxy in `TRUSTED_PROXIES` and the dashboard
counts the address the proxy declares in `X-Forwarded-For`.

A proxy has two more things to do. If it terminates TLS, have it send
`X-Forwarded-Proto: https`: without it the session cookie goes out without
`Secure`, unless single sign-on is on and the request arrives with the `Host`
of its public address. And the dashboard only answers to names it knows: put the
public name in `ALLOWED_HOSTS`, or it answers **421** (IP addresses, names
without a dot and the single sign-on public address are accepted already).
