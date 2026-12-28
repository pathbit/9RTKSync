# Testar de onde o tráfego realmente sai

[English](Egress-Testing.md) | Português (Brasil)

Vincular uma conta a um proxy é fácil de configurar e difícil de verificar. O
painel mostra o vínculo, o teste do pool diz OK, e nada disso responde à pergunta
que importa: **quando o proxy cai, o gateway para — ou sai em silêncio pelo
endereço da própria máquina, carregando o token da conta?**

A diferença entre essas duas respostas é a diferença entre isolamento e aparência
de isolamento. Esta página é uma bancada que responde isso empiricamente.

## A bancada

```bash
docker compose -f docker-compose.egress-test.yml up -d
tools/check_egress.sh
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
  gateway. Nada na resposta diz que ela saiu direto; o único rastro é uma linha no log do gateway
  (`[ProxyFetch] Proxy failed, falling back to direct`);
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
