# Testing where the traffic actually leaves from

*(Versão em português ao final.)*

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
tools/testa_saida_de_rede.sh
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
  Nothing in the answer says that it went direct;
- the **pool test path** detects a dead proxy:
  `"ok":false`, `"error":"Proxy test timed out"`. It asks the proxy for
  `google.com:443`, not for your provider, so on a bench with no way out it
  fails with the proxy up as well. A failed test left the pool with
  `isActive: false`. From then on, also with the proxy up again, a connection
  bound to the strict pool answered `503`,
  `Proxy required but none resolved (strictProxy=true)`, and one bound to the
  non-strict pool was served direct.

An earlier reading of this page (2026-09-12, gateway version not recorded) had
the **chat path** dropping the `strictProxy` flag and falling back to direct on
failure, reported upstream as
[decolua/9router#4007](https://github.com/decolua/9router/issues/4007). On
0.6.5 that did not happen: with the flag on, chat stopped. The direct exit is
what a pool with the flag off does, and the only trace was a line in the
gateway's log (`[ProxyFetch] Proxy failed, falling back to direct`).

So: **test the path that carries your traffic, not the one the dashboard offers
you.** They do not ask the same question.

---

# Em português

Vincular uma conta a um proxy é fácil de configurar e difícil de verificar. O
painel mostra o vínculo, o teste do pool diz OK, e nada disso responde à pergunta
que importa: **quando o proxy cai, o gateway para — ou sai em silêncio pelo
endereço da própria máquina, carregando o token da conta?**

A diferença entre essas duas respostas é a diferença entre isolamento e aparência
de isolamento. Esta página é uma bancada que responde isso empiricamente.

## A bancada

```bash
docker compose -f docker-compose.egress-test.yml up -d
tools/testa_saida_de_rede.sh
docker compose -f docker-compose.egress-test.yml down -v
```

Três containers, nenhum deles tocando a internet: dois proxies (para distinguir
"saiu por *um* proxy" de "saiu por *este* proxy") e um **árbitro**, que devolve
em JSON o endereço de origem que enxergou. É o `seen_from` que torna o resultado
verificável, sem palpite e sem depender de serviço de terceiro.

## O que o script verifica

1. **Linha de base** — sem proxy, o árbitro vê o endereço da máquina.
2. **Com proxy** — o árbitro vê o endereço *do proxy*.
3. **Dois proxies, dois endereços** — o que sustenta uma conta por endereço.
4. **Proxy fora do ar** — a requisição tem de **falhar**. Se ainda for atendida,
   ela saiu direto, e esse é o vazamento silencioso.
5. **Proxy de volta** — a saída volta com ele.

O passo 4 é o único que separa isolamento de aparência de isolamento.

## Apontando para um gateway real

O script, como vem, dirige o `curl` — isso verifica a bancada. Para medir a
decisão **do gateway**, configure o proxy nele e deixe-o fazer a requisição:
conecte o container do gateway à rede da bancada, cadastre o pool pela API dele
(ela pede uma sessão do painel do gateway: sem sessão o 9Router 0.6.5 responde
`401`), vincule a uma conexão e acompanhe `docker logs -f 9rtk-proxy-a`.

Uma linha como `172.31.0.2 TCP_TUNNEL/200 CONNECT api.provider.com:443` é o
endereço do container do gateway passando pelo proxy — o vínculo funciona.

Depois derrube o proxy e gere tráfego de novo. **Se a requisição ainda for
atendida, o gateway caiu para saída direta.**

## O que foi medido aqui

Contra o 9Router 0.6.5 (medido em 25/12/2026). A bancada desta página não foi
usada: o gateway, um proxy de encaminhamento e um provedor falso como árbitro
rodaram em redes Docker sem saída, uma vez numa faixa privada (`10.78.34.0/24`)
e outra numa não privada (`203.0.113.0/24`), e os resultados foram os mesmos
nas duas. Os dois pedidos do cadastro foram enviados por um script, não pelo
`curl`.

- cadastro do pool: o `/api/proxy-pools` do gateway respondeu `401` sem sessão
  e `201` com sessão, para o corpo `{"name":…,"proxyUrl":…,"isActive":true,"strictProxy":true}`;
- o vínculo do pool funciona: com o proxy no ar, o árbitro viu o endereço do
  proxy e o proxy registrou um `CONNECT` vindo do container do gateway;
- **`strictProxy` true, proxy parado**: o chat respondeu `503`,
  `Proxy required but failed (strictProxy=true)`, depois de 21 a 51 segundos,
  nas quatro rodadas, e o árbitro não viu pedido nenhum;
- **`strictProxy` false, proxy parado**: o chat respondeu `200` depois de 3 a
  11 segundos, nas quatro rodadas, e o árbitro viu o endereço do próprio
  gateway. Nada na resposta diz que ela saiu direto;
- o **caminho de teste do pool** detecta um proxy morto:
  `"ok":false`, `"error":"Proxy test timed out"`. Ele pede ao proxy o
  `google.com:443`, não o seu provedor, então numa bancada sem saída ele falha
  também com o proxy no ar. Um teste que falhou deixou o pool com
  `isActive: false`. Dali em diante, também com o proxy de volta, a conexão
  vinculada ao pool estrito respondeu `503`,
  `Proxy required but none resolved (strictProxy=true)`, e a vinculada ao pool
  não estrito foi atendida direto.

Uma leitura anterior desta página (12/09/2026, versão do gateway não anotada)
trazia o **caminho de chat** descartando a flag `strictProxy` e caindo para
saída direta quando o proxy falha, reportado em
[decolua/9router#4007](https://github.com/decolua/9router/issues/4007). Na
0.6.5 isso não aconteceu: com a flag ligada, o chat parou. A saída direta é o
que faz o pool com a flag desligada, e o único rastro foi uma linha no log do
gateway (`[ProxyFetch] Proxy failed, falling back to direct`).

Ou seja: **teste o caminho que carrega o seu tráfego, não o que o painel
oferece.** Os dois não fazem a mesma pergunta.
