# Acesso remoto: túnel, Tailscale e o que vem antes

[English](Remote-Access.md) | Português (Brasil) | [Español](Remote-Access-es.md)

Alcançar o gateway de outra máquina — o seu notebook fora de casa, um colega de
time, um celular — tem três respostas usuais. Elas diferem em quem consegue
chegar até você, e a ordem em que você liga as coisas decide se isso é seguro.

> **Esta página é sobre ENTRAR.** Fazer o tráfego SAIR por um endereço
> escolhido, para que cada conta tenha o próprio IP de origem, é outro problema,
> com outra resposta — veja [Saída de rede e várias sessões](Egress-And-Multi-Session-pt-BR.md).
> O Tailscale aparece nas duas páginas fazendo dois trabalhos sem relação.

---

## Leia antes de ligar qualquer coisa

As stacks deste repositório não definem `REQUIRE_API_KEY` nem `REQUIRE_LOGIN`:
no 9Router 0.6.5 elas **não mudam nada**. O gateway foi iniciado com elas em
`false`, em `true`, misturadas e ausentes, e respondeu a todos os pedidos do
mesmo jeito; nenhum dos dois nomes aparece em arquivo algum da imagem dele.
Quem decide é um par de ajustes do próprio gateway, `requireLogin` e
`requireApiKey`, guardados no banco dele e ligados os dois num volume novo: o
gateway destas stacks sobe exigindo login e chave.

O que segue foi medido nessa versão, de um segundo contêiner na rede do
gateway, que é onde ficam os perfis `tunnel` e `tailnet` do compose de exemplo,
e de dentro do namespace de rede do próprio gateway:

1. **Deixe o `requireApiKey` ligado.** Os endpoints de inferência (`/v1`,
   `/v1beta`, `/codex`, `/responses` e as formas com `/api`) são chamados pelas
   suas ferramentas de código sem sessão do painel, então a chave é a fechadura
   deles. Ao segundo contêiner eles responderam `401`,
   `API key required for remote API access`, sem uma chave válida; com o
   `requireApiKey` desligado, o loopback do próprio gateway foi atendido sem
   chave. Antes de expor o endereço, ponha também na frente do gateway algo que
   autentique antes (uma tailnet, o Cloudflare Access, o proxy reverso da
   Opção 3; nenhum deles foi ligado aqui): **quem alcançar um gateway sem
   proteção pode gastar as suas contas**.
2. **Com `requireLogin` desligado, a superfície administrativa do gateway fica
   aberta.** As rotas `/api/settings`, `/api/keys`, `/api/providers` e o resto
   das rotas administrativas do gateway responderam `401` sem sessão *só
   enquanto `requireLogin` estava ligado*. Com ele desligado, responderam `200`
   ao segundo contêiner, e o `POST /api/keys` do gateway entregou a ele uma
   chave que o chat aceitou em seguida: **quem alcançar o endereço pode gastar
   as suas contas**.
3. **`INITIAL_PASSWORD` vale até o gateway ter senha própria.** Um gateway novo
   aceitou o valor de `INITIAL_PASSWORD` no login dele e continuou informando
   `hasPassword: false`. A página Profile do painel dele grava uma senha pelo
   `PATCH /api/settings` do gateway; depois que essa chamada gravou uma, o valor
   de `INITIAL_PASSWORD` foi recusado, também depois de o contêiner ser
   recriado.

O painel do 9Router avisa do terceiro ponto na página Endpoint & Key dele.
Enquanto não há senha gravada, que é como estas stacks sobem, a build da 0.6.5
mostra este texto num aviso âmbar, e os botões `Enable` das linhas de túnel
respondem `Security required:` mais o mesmo texto em vez de iniciar qualquer
coisa (lido nos arquivos da imagem; a página não foi renderizada aqui):

> *Change the default dashboard password before activating the tunnel.*

Com `requireLogin` desligado o texto passa a ser *Enable "Require login" and set
a custom password before activating the tunnel.*

A ordem, portanto, não é preferência:

```
1. uma senha gravada na página Profile do gateway
2. Require login (Profile) e Require API key (Endpoint & Key) ligados os dois
3. uma chave para as suas ferramentas (Endpoint & Key, API Keys)
4. só então, o túnel ou o Tailscale
```

O passo 2 é uma conferência num volume novo, onde os dois já vêm ligados; um
volume já usado mantém o que foi salvo nele. Os mesmos dois interruptores são o
`PATCH /api/settings` do gateway com sessão (`{"requireLogin":true}`,
`{"requireApiKey":true}`): uma mudança valeu no pedido seguinte e sobreviveu a
uma reinicialização.

---

## Rodar como perfis do Compose

Os botões `Enable` das linhas `Tunnel` e `Tailscale` no painel do gateway agem
dentro do contêiner do gateway, e nada no arquivo do compose registra isso. A
imagem do 9Router 0.6.5 não traz `cloudflared` nem `tailscale`: ela baixa o
`cloudflared` para a pasta de dados, e a instalação do Tailscale chama `curl` e
`sudo`, que a imagem também não tem (lido nos arquivos da imagem; nenhum dos
botões foi acionado). O compose de exemplo declara os dois como serviços
opcionais:

```bash
docker compose -f docker-compose.example.yml --profile tunnel up -d    # URL pública via Cloudflare
docker compose -f docker-compose.example.yml --profile tailnet up -d   # só a sua tailnet
```

Sem `--profile`, nenhum dos dois sobe. Siga antes a ordem acima. Nenhum dos
perfis foi executado para esta página.

**Cloudflare.** Sem `TUNNEL_TOKEN` no `.env`, o serviço inicia um quick tunnel
para o gateway, e o endereço sai no log:

```bash
docker logs 9rtk-tunnel 2>&1 | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com'
```

Esse endereço é novo a cada subida e público para quem o tiver: serve para uma
demonstração, não para o dia a dia. Com `TUNNEL_TOKEN` (um túnel nomeado criado
na Cloudflare) o endereço é estável, o destino é o configurado no túnel, e você
pode pôr o Cloudflare Access na frente, que autentica antes de o pedido chegar
ao gateway.

**Tailscale.** Crie uma chave efêmera em
<https://login.tailscale.com/admin/settings/keys>, para que o nó saia da sua
tailnet quando o contêiner morrer, ponha-a no `.env` como `TS_AUTHKEY`, suba o
perfil e leia o nome do nó:

```bash
docker exec 9rtk-tailnet tailscale status
```

O nó entra na tailnet e não publica nem o gateway nem o painel. Para ter um
endereço nela, use a
[Opção 2](#opção-2--tailscale-o-que-preferir).

---

## Opção 1 — túnel Cloudflare (embutido no 9Router)

O cartão **API Endpoint** do painel, na página Endpoint & Key, tem uma linha
`Tunnel` com um botão `Enable`. No código do 9Router 0.6.5 ele baixa o
`cloudflared` para a pasta de dados do gateway, inicia um quick tunnel da
Cloudflare e mostra um endereço público `https://…trycloudflare.com` que alcança
o seu gateway sem abrir porta nenhuma no seu roteador. Ele não foi iniciado
aqui. O que se mediu é a trava na frente dele: o `/api/tunnel/enable` do gateway
respondeu `403`, `Local only: CLI token required`, a um segundo contêiner mesmo
com uma sessão válida, e só deixou passar um pedido vindo de dentro do namespace
de rede do próprio gateway. Um navegador que chega ao contêiner pela porta
publicada não foi medido. O perfil `tunnel` do compose de exemplo não depende
desse botão.

**Quando serve:** você precisa de uma URL alcançável de qualquer lugar,
inclusive de aparelhos que você não controla, e aceita que o endereço seja
público para quem o tiver.

**O que saber:**

- A URL é **pública**. Não há lista de permissão — entre a internet e as suas
  contas só existem o login do próprio gateway e as chaves de API dele.
- O endereço muda cada vez que o túnel é religado, a menos que você traga o seu
  próprio túnel nomeado da Cloudflare.
- O painel se recusa a ligar o túnel enquanto o login está desligado ou não há
  senha gravada — mas essa trava vive na tela. No 9Router 0.6.5 o
  `/api/tunnel/enable` do gateway deixou passar, com `requireLogin` desligado,
  um pedido de loopback sem sessão nenhuma (medido com `GET`, que respondeu
  `405` em vez de `403`; o túnel nunca foi ligado). Cumpra antes os passos 1 e 2
  da ordem acima e a questão não se coloca.

---

## Opção 2 — Tailscale (o que preferir)

O mesmo cartão tem uma linha `Tailscale`, e ela **não** é esta opção. No 9Router
0.6.5 o diálogo dela se chama *Tailscale Funnel* e o código por trás executa
`tailscale funnel`, que publica o gateway na internet. Ele não foi executado
aqui: a imagem não tem `tailscale`, `curl` nem `sudo`, e as rotas do gateway por
trás dessa linha responderam `403` a um segundo contêiner, como as do túnel.
Esta opção é o Tailscale configurado à mão, abaixo: a sua máquina entra na sua
tailnet privada e o gateway passa a ser alcançável num endereço `100.x.y.z`, ou
num nome MagicDNS, na porta que você publicar na interface da tailnet (`8081` na
receita).

**Quando serve:** quase sempre. Só os aparelhos que você cadastrou na sua
tailnet alcançam o gateway — o endereço não é público, e não há nada para um
estranho encontrar.

**Configurando à mão**, que é também como se faz no OmniRoute e no LiteLLM:

```bash
# 1. No host que roda o gateway
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up

# 2. Descubra o endereço que ele recebeu
tailscale ip -4        # ex.: 100.101.102.103

# 3. Publique o gateway na interface da tailnet em vez do loopback
#    (no compose, troque 127.0.0.1 pelo endereço da tailnet)
ports:
  - "100.101.102.103:8081:20128"

# 4. De outro aparelho já na tailnet
curl http://100.101.102.103:8081/v1/models
```

Prender ao endereço da tailnet em vez de `0.0.0.0` importa: `0.0.0.0` também
expõe o gateway à rede local — o Wi-Fi do café, a VLAN do escritório — que é
justamente o que você queria evitar.

O **MagicDNS** deixa isso legível: com ele ligado, `http://your-host:8081`
funciona de qualquer aparelho da tailnet, e o endereço sobrevive a uma troca de
IP.

---

## Opção 3 — o seu próprio proxy reverso

Um VPS com Caddy ou nginx na frente, o TLS terminado ali, Basic Auth ou mTLS por
cima. Dá mais trabalho, e é a única opção que permite pôr a sua própria camada de
autenticação na frente do gateway em vez de depender do login e das chaves dele.

Compensa quando várias pessoas dividem um gateway e você quer logs de acesso e
revogação por pessoa — nenhum dos dois o login do próprio gateway oferece.

---

## Qual deles

| | Tunnel | Tailscale | Proxy reverso |
| :--- | :--- | :--- | :--- |
| Quem alcança | qualquer um com a URL | só a sua tailnet | quem você deixar passar |
| Montagem | um comando (o perfil `tunnel`) | 3 comandos | trabalho de verdade |
| Endereço estável | não (a menos que nomeado) | sim (MagicDNS) | sim |
| Controle no painel do gateway (9Router 0.6.5) | linha `Tunnel`: não iniciada aqui, e a rota dela recusou um cliente de fora do contêiner do gateway | linha `Tailscale`: roda `tailscale funnel`, que não é a montagem da Opção 2 | — |
| Funciona com OmniRoute / LiteLLM | o OmniRoute 3.8.56 tem os próprios controles de túnel; o LiteLLM 1.115.0 não tem nenhum | **sim**, mesma receita | sim |
| Padrão sensato | para uma demonstração pontual | **para o dia a dia** | montagens compartilhadas ou auditadas |

---

## Depois de expor, confira o que você expôs

```bash
# De outro aparelho, SEM credenciais — os dois têm de recusar
curl -si https://<seu-endereco>/v1/models     | head -1     # espera-se 401
curl -si https://<seu-endereco>/api/settings  | head -1     # espera-se 401

# O painel do sincronizador não deve ficar exposto de forma nenhuma
curl -si https://<seu-endereco>:9091/       | head -1     # espera-se conexão recusada
```

No 9Router 0.6.5 a primeira linha respondeu `401` a um segundo contêiner em
todos os estados dos dois ajustes do gateway: ela mostra que o gateway trata o
pedido como remoto, e nada sobre nenhum dos dois ajustes. A segunda linha
distingue o `requireLogin`: o `/api/settings` do gateway respondeu `401`
enquanto ele estava ligado, e `200` com os ajustes no corpo enquanto estava
desligado. Nenhuma das duas distingue o `requireApiKey`: confira no painel do
gateway que o `Require API key` está ligado (página Endpoint & Key) antes de
expor qualquer coisa. `/` respondeu `307` em todos os estados e não prova nada.
Isso foi medido entre contêineres, com os pedidos enviados por um script e não
pelo `curl`; nenhum túnel e nenhuma tailnet foram iniciados nos testes.

O painel deste sincronizador não tem motivo para sair da máquina: ele lê o banco
do gateway e mostra a saúde das credenciais. Mantenha a porta dele em
`127.0.0.1`. O perfil `tunnel`, sem `TUNNEL_TOKEN`, aponta para o gateway e não
para o painel; o painel só precisa de um endereço público estável para a
[entrada federada](Single-Sign-On-pt-BR.md).

Se você o expuser assim mesmo, o login está preparado para isso: formulário
próprio com cookie de sessão, teto de dez tentativas por endereço a cada cinco
minutos (**429** com `Retry-After`), uma espera que dobra a cada falha e um
desafio de clique no formulário, que depois de três falhas nenhum cliente
consegue deixar de fora. O formulário, o Basic Auth que os scripts usam e a
entrada federada têm cada um a própria janela de dez. Cada credencial recusada
deixa uma linha `[LOGIN]` no log com o endereço, nunca o usuário nem a senha.

Quando um endereço enche uma janela, aquela porta responde **429** a tudo o que
vem dele, inclusive a senha certa e a credencial de recuperação, até que menos
de dez tentativas dele tenham menos de cinco minutos. Uma tentativa recusada não
é contada. Uma sessão já aberta continua funcionando. Atrás de um proxy reverso,
todo visitante chega com o endereço do proxy: liste o proxy em
`TRUSTED_PROXIES` e o painel passa a contar o endereço que o proxy declara em
`X-Forwarded-For`.

Um proxy tem mais duas tarefas. Se ele termina o TLS, faça-o enviar
`X-Forwarded-Proto: https`: sem isso o cookie de sessão sai sem `Secure`, a não
ser que a entrada federada esteja ligada e o pedido chegue com o `Host` do
endereço público dela. E o painel só atende a nomes que conhece: ponha o nome
público em `ALLOWED_HOSTS`, ou ele responde **421** (endereços IP, nomes sem
ponto e o endereço público da entrada federada já são aceitos).
