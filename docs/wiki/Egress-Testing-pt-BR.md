# Testar de onde o tráfego realmente sai

[English](Egress-Testing.md) | Português (Brasil) | [Español](Egress-Testing-es.md)

Vincular uma conta a um proxy é fácil de configurar e difícil de verificar. O
painel mostra o vínculo, o teste do pool diz OK, e nada disso responde à pergunta
que importa: **quando o proxy cai, o gateway para — ou sai em silêncio direto,
pelo endereço da própria máquina, carregando o token da conta?**

A diferença entre essas duas respostas é a diferença entre isolamento e a
aparência de isolamento. Esta página é uma bancada que responde isso
empiricamente.

---

## A bancada

```bash
docker compose -f docker-compose.egress-test.yml up -d
tools/check_egress.sh
docker compose -f docker-compose.egress-test.yml down -v
```

Três contêineres, nenhum deles tocando a internet:

| Contêiner | Endereço | Papel |
| :--- | :--- | :--- |
| `9rtk-proxy-a` | `172.31.0.11` | um proxy HTTP |
| `9rtk-proxy-b` | `172.31.0.12` | um segundo, para distinguir "saiu por *um* proxy" de "saiu por *este* proxy" |
| `9rtk-echo` | `172.31.0.20` | o árbitro: responde com o endereço de origem que enxergou |

É o árbitro que torna isso verificável. Ele devolve JSON:

```json
{"seen_from": "172.31.0.11", "via": "1.1 squid/6.13", "forwarded_for": "172.31.0.2"}
```

O `seen_from` é o ponto — sem palpite, sem serviço de IP de terceiro, sem depender
de sorte na rede.

## O que o script verifica

1. **Linha de base** — sem proxy, o árbitro vê o endereço da máquina.
2. **Por um proxy** — o árbitro passa a ver o endereço *do proxy*.
3. **Dois proxies, dois endereços** — o que torna possível uma conta por endereço.
4. **Proxy fora do ar** — a requisição precisa **falhar**. Se ainda assim der
   certo, ela saiu direto, e esse é o vazamento silencioso.
5. **Proxy de volta** — a saída volta com ele.

O passo 4 é o único que separa isolamento de aparência de isolamento.

## Apontando para um gateway real

O script, como vem, usa o `curl`, o que verifica a própria bancada. Para medir a
decisão **do gateway**, configure o proxy no gateway e deixe-o fazer a
requisição:

```bash
# 1. ponha o gateway na rede da bancada
docker network connect 9rtk-egress-net <gateway-container>

# 2. cadastre o pool pela própria API do gateway, com uma sessão do painel
#    dele: sem sessão, o 9Router 0.6.5 responde 401 ao segundo pedido
curl -s -c gateway.cookies -X POST http://127.0.0.1:8081/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"password":"<a senha do gateway>"}'
curl -s -b gateway.cookies -X POST http://127.0.0.1:8081/api/proxy-pools \
  -H 'Content-Type: application/json' \
  -d '{"name":"bench","proxyUrl":"http://172.31.0.11:3128","isActive":true,"strictProxy":true}'

# 3. vincule o pool a uma conexão e acompanhe o log do proxy enquanto há tráfego
docker logs -f 9rtk-proxy-a
```

Uma linha como `172.31.0.2 TCP_TUNNEL/200 CONNECT api.provider.com:443` é o
endereço do contêiner do gateway passando pelo proxy — o vínculo funciona.

Depois pare o proxy e gere tráfego de novo. **Se a requisição ainda der certo, o
gateway caiu para a saída direta.**

## O que foi medido aqui

Contra o 9Router 0.6.5 (medido em 25/12/2026). A bancada desta página não foi
usada: o gateway, um proxy de encaminhamento e um provedor falso como árbitro
rodaram em redes Docker sem saída, uma vez numa faixa privada (`10.78.34.0/24`)
e outra numa não privada (`203.0.113.0/24`), e os resultados foram os mesmos
nas duas. Os dois pedidos do passo 2 foram enviados por um script, não pelo
`curl`.

- cadastro do pool: o `/api/proxy-pools` do gateway respondeu `401` sem sessão
  e `201` com sessão, para o corpo mostrado acima;
- o vínculo do pool funciona: com o proxy no ar, o árbitro viu o endereço do
  proxy e o proxy registrou um `CONNECT` vindo do contêiner do gateway;
- **`strictProxy` true, proxy parado**: o chat respondeu `503`,
  `Proxy required but failed (strictProxy=true)`, depois de 21 a 51 segundos,
  nas quatro rodadas, e o árbitro não viu pedido nenhum;
- **`strictProxy` false, proxy parado**: o chat respondeu `200` depois de 3 a
  11 segundos, nas quatro rodadas, e o árbitro viu o endereço do próprio
  gateway. Nada na resposta diz que ela saiu direto; o único rastro é uma linha
  no log do gateway (`[ProxyFetch] Proxy failed, falling back to direct`);
- o **caminho de teste do pool** detecta um proxy morto:
  `"ok":false`, `"error":"Proxy test timed out"`. Ele pede ao proxy o
  `google.com:443`, não o seu provedor, então numa bancada sem saída ele falha
  também com o proxy no ar. Um teste que falhou deixou o pool com
  `isActive: false`. Dali em diante, também com o proxy de volta, a conexão
  vinculada ao pool estrito respondeu `503`,
  `Proxy required but none resolved (strictProxy=true)`, e a vinculada ao pool
  não estrito foi atendida direto.

Ou seja: **teste o caminho que carrega o seu tráfego, não o que o painel
oferece.** Os dois não fazem a mesma pergunta.
