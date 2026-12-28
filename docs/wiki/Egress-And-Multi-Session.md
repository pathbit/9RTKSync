# Multiple sessions on one account: where the traffic comes from

English | [Português (Brasil)](Egress-And-Multi-Session-pt-BR.md) | [Español](Egress-And-Multi-Session-es.md)

Providers let one account hold several concurrent sessions. What causes trouble
is not the number of sessions — it is **how they look from the outside**. When a
gateway fans many accounts out through a single machine, every one of those
accounts shows the same source address, and the pattern is what draws attention.

This page documents what **9Router** already gives you to control that, and what
the synchronizer shows about it. Every field below was read from the running
`decolua/9router` image and from its source — `src/lib/network/connectionProxy.js`
and `open-sse/utils/proxyFetch.js`. Nothing here is a claim about any provider's
policy, which we cannot verify and do not restate.

---

## What 9Router models

The egress endpoints live in the **`proxyPools`** table and the binding lives
**inside the connection**, under `providerSpecificData`:

| Field | What it does |
| --- | --- |
| `proxyPoolId` | Which pool this connection egresses through. The literal `"__none__"` means *explicitly disabled*. |
| `connectionProxyEnabled` | The legacy per-connection switch. |
| `connectionProxyUrl` | The legacy per-connection address, used when no pool resolves. |
| `connectionNoProxy` | Hosts to reach directly, bypassing the proxy. |

### How the address is actually chosen

`resolveConnectionProxyConfig()` decides, in this order:

1. **`proxyPoolId` set and the pool is usable** — the pool row must have
   `isActive === true` *and* a non-empty `proxyUrl`. The pool's URL wins.
2. **Otherwise it falls back to the legacy fields** on the connection
   (`connectionProxyEnabled` + `connectionProxyUrl`).
3. **Otherwise no proxy at all** — the request leaves through the host's own
   address.

Two consequences worth knowing before you rely on this:

> **A pool that is inactive, deleted or has an empty `proxyUrl` is not used.**
> Without `strictProxy` the connection silently falls back to the legacy fields,
> and if those are empty, that account goes back to sharing the host's address.
> On 9Router 0.6.5 a connection bound to an inactive pool with `strictProxy` on
> answered `503`, `Proxy required but none resolved`. Binding a pool is not
> enough — the pool has to be usable.

> **Pools of type `vercel`, `cloudflare` or `deno` are not HTTP proxies.** They
> are relays applied by rewriting the base URL, and the resolver deliberately
> returns `connectionProxyEnabled: false` for them, exposing the address as
> `vercelRelayUrl` instead. It takes precedence over the proxy path at request
> time.

### `strictProxy`: the difference between isolation and best effort

Each pool carries a `strictProxy` flag, and it decides what happens when the
proxy fails:

- **`strictProxy: true`** — the request fails: `Proxy required but failed`.
- **`strictProxy` unset or false** — `proxyFetch` logs a warning and **retries
  the request directly**, without the proxy.

That fallback is the one that undoes the whole arrangement: the account you
isolated goes out through the host's address at the first network hiccup, and
the only trace is a `console.warn` in the gateway log. **If the point of the
binding is to keep accounts apart, set `strictProxy` on the pool.**

Measured on 9Router 0.6.5, both held: with the flag on and the proxy stopped,
chat answered `503` and the provider saw no request; with it off, chat was
served direct. A pool whose test failed was left inactive, and from then on a
pool without the flag went direct with the proxy healthy again. The measurement
is in [Egress Testing](Egress-Testing.md).

### How to set it up

Through 9Router's own screens and API — the synchronizer never writes here:

1. Register each egress as a pool, with its `proxyUrl` and `isActive` on.
2. Set `strictProxy` on the pool, unless you would rather leak than fail.
3. On the connection, set `providerSpecificData.proxyPoolId` to that pool.
4. Give each account its **own** pool. Two accounts on one pool share an
   address, which is the situation you are trying to leave.

Verification, without leaving the box:

```sql
SELECT c.name AS account,
       CASE
         WHEN COALESCE(NULLIF(json_extract(c.data,'$.providerSpecificData.proxyPoolId'),''),'__none__') = '__none__'
           THEN CASE WHEN json_extract(c.data,'$.providerSpecificData.connectionProxyEnabled') = 1
                      AND NULLIF(json_extract(c.data,'$.providerSpecificData.connectionProxyUrl'),'') IS NOT NULL
                     THEN 'legacy (URL on the connection)'
                     ELSE 'SHARED (leaves through the host)' END
         WHEN p.id IS NULL   THEN 'pool missing -> SHARED'
         WHEN p.isActive = 0 THEN 'pool inactive -> not used'
         WHEN NULLIF(json_extract(p.data,'$.proxyUrl'),'') IS NULL
                             THEN 'pool has no URL -> not used'
         ELSE 'bound'
       END AS situation
FROM providerConnections c
LEFT JOIN proxyPools p
       ON p.id = json_extract(c.data,'$.providerSpecificData.proxyPoolId')
ORDER BY c.name;
```

Every row reading `SHARED` leaves through the same address as the others.

---

## What the synchronizer shows

The dashboard surfaces the binding **read-only**, per connection:

- **own egress** — the account has its own pool, and the dashboard names it;
- **shares the gateway address with N accounts** — no usable binding. The
  warning only appears from the **second** such account onwards: one account
  alone is the only owner of that address, and there is nothing to flag;
- **egress unknown** — the installation predates the proxy fields.

The synchronizer never creates, edits or deletes a pool or a binding. It reads,
and it tells you what it found. Ownership of the routing stays with the gateway,
the only component that can actually apply it to a request.

---

## The sibling gateway, for comparison

[OmniRTKSync](https://github.com/pathbit/OmniRTKSync) documents the same idea
for OmniRoute, which stores it differently: a `proxy_registry` of endpoints,
a `proxy_assignments` table binding them by `scope` (`global`, `provider`,
`account`) and a `proxy_scope_rotation` row per scope. There, a single proxy at
`scope='account'` pins that account's address. Same principle, different
storage — see that repository's copy of this page.

---

## Tailscale, and what it does and does not solve

Tailscale is one way to *obtain* egress addresses; it is not a replacement for
the binding above.

- An **exit node** gives the gateway host one stable outbound address — the
  node's. Useful when you want a known, stable address instead of whatever your
  ISP hands out. But it is **one address for the whole host**: with several
  accounts on one gateway, they all still share it. An exit node alone does not
  separate accounts.
- **Several exit nodes** do separate them, but only if each account is bound to
  a different one — and the binding is exactly the `proxyPoolId` above.
  Tailscale supplies the addresses; 9Router decides which account uses which.
- `--advertise-exit-node` plus `--exit-node` are per-host settings. To route
  per-account you still need one HTTP/SOCKS endpoint per node, registered as its
  own pool like any other egress.

The same holds for any provider of addresses — a VPS, a residential proxy, a
second uplink. The part that separates accounts is the per-account binding, not
the technology that produced the address.

### Reasonable defaults

- One egress per account when several accounts of the same provider live on one
  gateway.
- `strictProxy` on, so a failing proxy fails loudly instead of leaking.
- Prefer **stability over rotation** for a named account: an account whose
  address changes every few minutes looks less like a person, not more.
- Keep egress and account in the same region when the provider is
  region-sensitive.
