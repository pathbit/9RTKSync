# Remote access: tunnel, Tailscale and what must come first

*(Versão em português ao final.)*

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
gateway's network, which is where the `tunel` and `tailnet` profiles of the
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
published port was not measured. The `tunel` profile of the example compose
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
| Setup | one command (the `tunel` profile) | 3 commands | real work |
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

# The synchronizer panel should not be exposed at all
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

The panel of this synchronizer has no reason to leave the machine: it reads the
gateway's database and shows credentials' health. Keep its port on
`127.0.0.1`. The `tunel` profile, without `TUNNEL_TOKEN`, points at the gateway
and not at the panel; the panel only needs a stable public address for
[single sign-on](Single-Sign-On.md).

If you expose it anyway, the login is prepared for it: its own form with a
session cookie, a ceiling of ten attempts per address every five minutes
(**429** with `Retry-After`), a wait that doubles on each failure and a click
challenge on the form, which after three failures no client can leave out. The
form, the Basic Auth that scripts use and single sign-on each have their own window of ten. Each
refused credential leaves a `[LOGIN]` line in the log with the address, never the
user or the password.

Once an address fills a window, that door answers **429** to everything that
comes from it, the right password and the recovery credential included, until
fewer than ten of its attempts are less than five minutes old. A refused attempt is not counted. A session
that is already open keeps working. Behind a reverse proxy every visitor arrives
with the proxy's address: list the proxy in `TRUSTED_PROXIES` and the panel
counts the address the proxy declares in `X-Forwarded-For`.

A proxy has two more things to do. If it terminates TLS, have it send
`X-Forwarded-Proto: https`: without it the session cookie goes out without
`Secure`, unless single sign-on is on and the request arrives with the `Host`
of its public address. And the panel only answers to names it knows: put the
public name in `ALLOWED_HOSTS`, or it answers **421** (IP addresses, names
without a dot and the single sign-on public address are accepted already).

---

## Colocando de pé: os dois perfis do compose

O botão `Enable` das linhas `Tunnel` e `Tailscale` que o painel do gateway
oferece age **dentro do contêiner do gateway**, e nada no compose registra que
aquilo existiu. A imagem do 9Router 0.6.5 não traz `cloudflared` nem
`tailscale`: o código baixa o `cloudflared` para a pasta de dados do gateway, e
a instalação do Tailscale chama `curl` e `sudo`, que a imagem também não tem. O
diálogo do Tailscale diz *"Tailscale is not installed"* enquanto o gateway não
encontra o binário dentro do contêiner, mesmo que o host tenha o Tailscale.
Nenhum dos dois botões foi acionado aqui: isso foi lido nos arquivos da imagem.

Este repositório declara os dois como serviços opcionais, que sobem e descem com
o resto e deixam rastro em arquivo:

```bash
# URL pública, via Cloudflare
docker compose -f docker-compose.example.yml --profile tunel up -d

# só quem está na sua tailnet
docker compose -f docker-compose.example.yml --profile tailnet up -d
```

Sem `--profile`, nenhum dos dois sobe — o padrão continua sendo o painel preso
ao loopback.

### Antes de ligar qualquer um dos dois

Uma senha gravada no gateway, **Require login** e **Require API key** ligados e
uma chave para as suas ferramentas, nessa ordem: sem isso, quem alcançar o
endereço gasta as suas contas. O que foi medido está em
[Leia antes de ligar qualquer coisa](#leia-antes-de-ligar-qualquer-coisa).

### Cloudflare: quick tunnel ou túnel nomeado

Sem `TUNNEL_TOKEN` no `.env`, o serviço sobe um **quick tunnel**: zero
configuração, e o endereço sai no log.

```bash
docker logs 9rtk-tunel 2>&1 | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com'
```

Esse endereço é **novo a cada subida** e é **público para quem o tiver** — não há
lista de permissão. Serve para uma demonstração, não para o dia a dia.

Com `TUNNEL_TOKEN` preenchido (um túnel nomeado, criado no painel da Cloudflare),
o endereço passa a ser estável e você ganha o que interessa de verdade:
**Cloudflare Access na frente**, que autentica antes de a requisição chegar no
gateway. É a única das opções aqui em que a autenticação acontece fora do
produto.

```bash
# .env
TUNNEL_TOKEN=<o token que o painel da Cloudflare mostra ao criar o túnel>
```

### Tailscale: a opção que não publica nada

A diferença que decide a escolha: o túnel dá um endereço que **qualquer um**
alcança; a tailnet só admite dispositivo que você cadastrou. Para um painel que
lê credenciais, a segunda é quase sempre a certa.

```bash
# 1. gere uma chave efêmera em
#    https://login.tailscale.com/admin/settings/keys
# 2. ponha no .env
TS_AUTHKEY=tskey-auth-...

# 3. suba o perfil
docker compose -f docker-compose.example.yml --profile tailnet up -d

# 4. descubra o nome na tailnet
docker exec 9rtk-tailnet tailscale status
```

Chave **efêmera** de propósito: o nó some sozinho da sua tailnet quando o
contêiner morre, em vez de acumular máquinas fantasma na lista.

O nó entra na tailnet sem publicar o painel nem o gateway. Para ter um endereço
nela, use a configuração à mão da [Opção 2](#opção-2--tailscale-o-que-preferir).

### Qual dos dois

| | Cloudflare quick | Cloudflare nomeado | Tailscale |
| :--- | :--- | :--- | :--- |
| Quem alcança | qualquer um com a URL | quem o Access deixar | só a sua tailnet |
| Endereço estável | não | sim | sim |
| Precisa de conta | não | sim (grátis) | sim (grátis) |
| Autenticação fora do produto | não | **sim** (Access) | não (mas a rede já filtra) |
| Bom para | uma demonstração | equipe, uso diário | você e os seus aparelhos |

### O que o sincronizador faz por você aqui

O painel deste sincronizador **não** deve ser exposto: ele lê o banco do gateway
e mostra a saúde das credenciais. O perfil `tunel`, sem `TUNNEL_TOKEN`, aponta
para o **gateway** (`http://9rtk-router:20128`), não para ele; com
`TUNNEL_TOKEN`, o destino é o que estiver configurado no túnel nomeado. O perfil
`tailnet` não publica o painel nem o gateway na tailnet. Nenhum dos dois perfis
foi executado aqui. O painel só precisa de endereço público estável
para o [acesso federado](Single-Sign-On.md). Fora disso, alcance-o por
`127.0.0.1` mesmo.

Se você expuser assim mesmo, o login já está preparado: formulário próprio com
cookie de sessão, teto de dez tentativas por endereço a cada cinco minutos
(**429** com `Retry-After`), espera que dobra a cada falha e um desafio de
clique no formulário, que depois de três falhas nenhum cliente consegue deixar de
fora. O formulário, o Basic Auth dos scripts e o acesso federado têm cada um a sua janela de dez, e
cada credencial recusada deixa uma linha `[LOGIN]` no log com o endereço, nunca
com usuário ou senha.

Quando um endereço enche uma janela, aquela porta responde **429** a tudo o que
vem dele, a senha certa e a credencial de recuperação inclusive, até restarem
menos de dez tentativas dele nos últimos cinco minutos. A tentativa recusada não conta. A sessão que já
está aberta continua valendo. Atrás de um proxy reverso todo visitante chega com
o endereço do proxy: liste o proxy em `TRUSTED_PROXIES` e o painel passa a contar
o endereço que ele declara em `X-Forwarded-For`.

O proxy tem mais duas tarefas. Se termina o TLS, que envie
`X-Forwarded-Proto: https`: sem ele o cookie de sessão sai sem `Secure`, a não
ser que o acesso federado esteja ligado e o pedido chegue com o `Host` do
endereço público dele. E o painel só atende a nomes que conhece: ponha o nome
público em `ALLOWED_HOSTS`, ou ele responde **421** (endereços IP, nomes sem
ponto e o endereço público do SSO já valem).

Depois, [confira o que você expôs](#depois-de-expor-confira-o-que-você-expôs).

# Em português

Alcançar o gateway de outra máquina tem três respostas usuais. Elas diferem em
**quem consegue chegar até você**, e a ordem em que você liga as coisas decide se
isso é seguro.

> **Esta página é sobre entrar.** Fazer o tráfego **sair** por um endereço
> escolhido, para que cada conta tenha o seu IP, é outro problema — veja
> [Egress and Multi-Session](Egress-And-Multi-Session.md). O Tailscale aparece nas
> duas páginas fazendo trabalhos diferentes.

## Leia antes de ligar qualquer coisa

As stacks deste repositório não definem `REQUIRE_API_KEY` nem `REQUIRE_LOGIN`:
no 9Router 0.6.5 elas **não mudam nada**. O gateway foi iniciado com elas em
`false`, em `true`, misturadas e ausentes, e respondeu a todos os pedidos do
mesmo jeito; nenhum dos dois nomes aparece em arquivo algum da imagem dele. Quem decide é um par de ajustes do próprio
gateway, `requireLogin` e `requireApiKey`, guardados no banco dele e ligados os
dois num volume novo: o gateway destas stacks sobe exigindo login e chave.

O que segue foi medido nessa versão, de um segundo contêiner na rede do
gateway, que é onde ficam os perfis `tunel` e `tailnet` do compose de exemplo,
e de dentro do namespace de rede do próprio gateway:

1. **Deixe o `requireApiKey` ligado.** Os endpoints de inferência (`/v1`,
   `/v1beta`, `/codex`, `/responses` e as formas com `/api`) são chamados pelas
   suas ferramentas de código sem sessão do painel, então a chave é a
   fechadura deles. Ao segundo contêiner eles responderam `401`,
   `API key required for remote API access`, sem chave válida; com o
   `requireApiKey` desligado, o loopback do próprio gateway foi atendido sem
   chave. Antes de expor o endereço, ponha também na frente do gateway algo que
   autentique antes (uma tailnet, o Cloudflare Access, o proxy reverso da
   Opção 3; nenhum deles foi ligado aqui): **quem alcançar um gateway sem
   proteção gasta as suas contas**.
2. **Com `requireLogin` desligado, cai a superfície administrativa do
   gateway.** As rotas dele — `/api/settings`, `/api/keys`, `/api/providers`
   e afins do gateway — responderam `401` sem sessão **só enquanto
   `requireLogin` estava ligado**. Com ele desligado responderam `200` ao
   segundo contêiner, e o `POST /api/keys` do gateway entregou a ele uma chave
   que o chat aceitou em seguida: **quem alcançar o endereço gasta as suas
   contas**.
3. **`INITIAL_PASSWORD` vale até o gateway ter senha própria.** O gateway novo
   aceitou o valor de `INITIAL_PASSWORD` no login dele e continuou informando
   `hasPassword: false`. A página Profile do painel dele grava uma senha pelo
   `PATCH /api/settings` do gateway; depois que essa chamada gravou uma, o
   valor de `INITIAL_PASSWORD` foi recusado, também depois de o contêiner ser
   recriado.

O painel do 9Router avisa do terceiro ponto na página Endpoint & Key. Enquanto
não há senha gravada, que é como estas stacks sobem, a build da 0.6.5 mostra
este texto num aviso âmbar, e os botões `Enable` das linhas de túnel respondem
`Security required:` mais o mesmo texto em vez de iniciar qualquer coisa (lido
nos arquivos da imagem; a página não foi renderizada aqui):

> *Change the default dashboard password before activating the tunnel.*

Com `requireLogin` desligado o texto passa a ser *Enable "Require login" and
set a custom password before activating the tunnel.*

A ordem, portanto, não é preferência:

```
1. uma senha gravada na página Profile do gateway
2. Require login (Profile) e Require API key (Endpoint & Key) ligados
3. uma chave para as suas ferramentas (Endpoint & Key, API Keys)
4. só então, o túnel ou o Tailscale
```

O passo 2 é uma conferência num volume novo, onde os dois já vêm ligados; um
volume já usado guarda o que foi salvo nele. Os mesmos dois ajustes são o
`PATCH /api/settings` do gateway com sessão (`{"requireLogin":true}`,
`{"requireApiKey":true}`): a mudança valeu no pedido seguinte e sobreviveu a
uma reinicialização.

## Opção 1 — túnel Cloudflare (nativo do 9Router)

O cartão **API Endpoint**, na página Endpoint & Key, tem a linha `Tunnel` com o
botão `Enable`. No código do 9Router 0.6.5 ele baixa o `cloudflared` para a
pasta de dados do gateway, inicia um quick tunnel da Cloudflare e mostra um
endereço público `https://…trycloudflare.com` que alcança o gateway sem abrir
porta nenhuma no seu roteador. Ele não foi acionado aqui. O que se mediu é a
trava na frente dele: o `/api/tunnel/enable` do gateway respondeu `403`,
`Local only: CLI token required`, a um segundo contêiner mesmo com sessão
válida, e só deixou passar um pedido vindo de dentro do namespace de rede do
próprio gateway. O navegador que chega ao contêiner pela porta publicada não
foi medido. O perfil `tunel` do compose de exemplo não depende desse botão.

**Quando serve:** você precisa de uma URL alcançável de qualquer lugar,
inclusive de dispositivos que você não controla, e aceita que o endereço seja
público para quem o tiver.

**O que saber:** a URL é pública e não há lista de permissão — entre a internet
e as suas contas existem apenas o login do próprio gateway e as chaves de API
dele. O endereço muda a cada reativação, a menos que você use um túnel nomeado
seu. E a recusa do painel em ligar enquanto o login está desligado ou não há
senha gravada vive **na tela**: no 9Router 0.6.5 o `/api/tunnel/enable` do
gateway deixou passar, com `requireLogin` desligado, um pedido de loopback sem
sessão nenhuma (medido com `GET`, que respondeu `405` em vez de `403`; o túnel
nunca foi ligado). Cumpra os passos 1 e 2 da ordem acima antes e a questão não
se coloca.

## Opção 2 — Tailscale (o que preferir)

O mesmo cartão tem a linha `Tailscale`, e ela **não** é esta opção. No 9Router
0.6.5 o diálogo dela se chama *Tailscale Funnel* e o código por trás executa
`tailscale funnel`, que publica o gateway na internet. Ele não foi executado
aqui: a imagem não tem `tailscale`, `curl` nem `sudo`, e as rotas do gateway
por trás dessa linha responderam `403` a um segundo contêiner, como as do
túnel. Esta opção é o Tailscale configurado à mão, abaixo: a sua máquina entra
na sua tailnet e o gateway passa a ser alcançável num endereço `100.x.y.z`, ou
num nome MagicDNS, na porta que você publicar na interface da tailnet (`8081`
na receita).

**Quando serve:** quase sempre. Só os dispositivos que você cadastrou alcançam o
gateway — o endereço não é público e não há o que um estranho descubra.

**Configurando à mão**, que é também como se faz no OmniRoute e no LiteLLM:

```bash
# 1. No host que roda o gateway
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up

# 2. Descubra o endereço recebido
tailscale ip -4        # ex.: 100.101.102.103

# 3. Publique o gateway na interface da tailnet, em vez do loopback
ports:
  - "100.101.102.103:8081:20128"

# 4. De outro dispositivo já na tailnet
curl http://100.101.102.103:8081/v1/models
```

Prender no endereço da tailnet em vez de `0.0.0.0` importa: `0.0.0.0` também
expõe o gateway à rede local — o Wi-Fi do café, a VLAN do escritório — que é
justamente o que se queria evitar.

## Opção 3 — proxy reverso próprio

Um VPS com Caddy ou nginx na frente, TLS terminado ali, Basic Auth ou mTLS por
cima. Dá mais trabalho, e é a única opção que permite colocar a **sua** camada
de autenticação na frente do gateway em vez de depender do login e das chaves
dele.

Compensa quando várias pessoas dividem um gateway e você quer log de acesso e
revogação por pessoa — coisas que o login do gateway não oferece.

## Depois de expor, confira o que você expôs

```bash
# De outro dispositivo, SEM credencial — os dois têm de recusar
curl -si https://<seu-endereco>/v1/models     | head -1     # espera-se 401
curl -si https://<seu-endereco>/api/settings  | head -1     # espera-se 401
```

No 9Router 0.6.5 a primeira linha respondeu `401` a um segundo contêiner em
todos os estados dos dois ajustes do gateway: ela mostra que o gateway trata o
pedido como remoto, e nada sobre nenhum dos dois ajustes. A segunda distingue
o `requireLogin`: o `/api/settings` do gateway respondeu `401` enquanto ele
estava ligado, e `200` com os ajustes dele no corpo enquanto estava desligado.
Nenhuma das duas distingue o `requireApiKey`: confira no painel do gateway que
o `Require API key` está ligado (página Endpoint & Key) antes de expor
qualquer coisa. `/` respondeu `307` em todos os estados e não prova nada. Isso
foi medido entre contêineres, com os pedidos enviados por um script e não pelo
`curl`; nenhum túnel e nenhuma tailnet subiram nos testes.

O painel deste sincronizador não tem motivo para sair da máquina: ele lê o banco
do gateway e mostra a saúde das credenciais. Mantenha a porta dele em
`127.0.0.1`. O perfil `tunel`, sem `TUNNEL_TOKEN`, aponta para o gateway e não
para o painel; o painel só precisa de endereço público estável para o
[acesso federado](Single-Sign-On.md).
