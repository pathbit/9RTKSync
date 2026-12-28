# Testing where the traffic actually leaves from

English | [Português (Brasil)](Egress-Testing-pt-BR.md) | [Español](Egress-Testing-es.md)

Binding an account to a proxy is easy to configure and hard to verify. The
dashboard shows the binding, the pool test says OK, and none of that answers the
question that matters: **when the proxy goes down, does the gateway stop — or
does it quietly go direct, through the machine's own address, carrying the
account's token?**

The difference between those two answers is the difference between isolation and
the appearance of isolation. This page is a bench that answers it empirically.

---

## The bench

```bash
docker compose -f docker-compose.egress-test.yml up -d
tools/check_egress.sh
docker compose -f docker-compose.egress-test.yml down -v
```

Three containers, none of which touch the internet:

| Container | Address | Role |
| :--- | :--- | :--- |
| `9rtk-proxy-a` | `172.31.0.11` | an HTTP proxy |
| `9rtk-proxy-b` | `172.31.0.12` | a second one, so "went through *a* proxy" and "went through *this* proxy" can be told apart |
| `9rtk-echo` | `172.31.0.20` | the referee: answers with the source address it saw |

The referee is what makes this verifiable. It returns JSON:

```json
{"seen_from": "172.31.0.11", "via": "1.1 squid/6.13", "forwarded_for": "172.31.0.2"}
```

`seen_from` is the whole point — no guessing, no third-party IP service, no
dependency on network luck.

## What the script checks

1. **Baseline** — with no proxy, the referee sees the machine's address.
2. **Through a proxy** — the referee sees the *proxy's* address instead.
3. **Two proxies, two addresses** — what makes one-account-per-address possible.
4. **Proxy down** — the request must **fail**. If it still succeeds, it went
   direct, and that is the silent leak.
5. **Proxy back** — the egress returns with it.

Step 4 is the only one that separates isolation from its appearance.

## Pointing it at a real gateway

The script as shipped drives `curl`, which verifies the bench itself. To measure
the **gateway's** decision, configure the proxy in the gateway and let it make
the request:

```bash
# 1. put the gateway on the bench network
docker network connect 9rtk-egress-net <gateway-container>

# 2. register the pool through the gateway's own API, with a session of its
#    dashboard: without one, 9Router 0.6.5 answers 401 to the second request
curl -s -c gateway.cookies -X POST http://127.0.0.1:8081/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"password":"<the gateway password>"}'
curl -s -b gateway.cookies -X POST http://127.0.0.1:8081/api/proxy-pools \
  -H 'Content-Type: application/json' \
  -d '{"name":"bench","proxyUrl":"http://172.31.0.11:3128","isActive":true,"strictProxy":true}'

# 3. bind it to a connection, then watch the proxy log while traffic flows
docker logs -f 9rtk-proxy-a
```

A line like `172.31.0.2 TCP_TUNNEL/200 CONNECT api.provider.com:443` is the
gateway's container address going through the proxy — the binding works.

Then stop the proxy and send traffic again. **If the request still succeeds, the
gateway fell back to direct.**

## What was measured here

Against 9Router 0.6.5 (measured on 2026-12-25). The bench of this page was not
used: the gateway, a forward proxy and a fake provider as the referee ran on
Docker networks with no way out, once on a private range (`10.78.34.0/24`) and
once on a non-private one (`203.0.113.0/24`), and the results were the same on
both. The two requests of step 2 were sent by a script, not by `curl`.

- registering the pool: the gateway's `/api/proxy-pools` answered `401` without
  a session and `201` with one, for the body shown above;
- the pool binding works: with the proxy up, the referee saw the proxy's
  address and the proxy logged a `CONNECT` coming from the gateway's container;
- **`strictProxy` true, proxy stopped**: chat answered `503`,
  `Proxy required but failed (strictProxy=true)`, after 21 to 51 seconds, in
  all four rounds, and the referee saw no request;
- **`strictProxy` false, proxy stopped**: chat answered `200` after 3 to 11
  seconds, in all four rounds, and the referee saw the gateway's own address.
  Nothing in the answer says that it went direct; the only trace is a line in the gateway's log
  (`[ProxyFetch] Proxy failed, falling back to direct`);
- the **pool test path** detects a dead proxy:
  `"ok":false`, `"error":"Proxy test timed out"`. It asks the proxy for
  `google.com:443`, not for your provider, so on a bench with no way out it
  fails with the proxy up as well. A failed test left the pool with
  `isActive: false`. From then on, also with the proxy up again, a connection
  bound to the strict pool answered `503`,
  `Proxy required but none resolved (strictProxy=true)`, and one bound to the
  non-strict pool was served direct.

So: **test the path that carries your traffic, not the one the dashboard offers
you.** They do not ask the same question.
