# Guia de implantação com Docker e Docker Compose

[English](Docker-Deployment.md) | Português (Brasil) | [Español](Docker-Deployment-es.md)

Como rodar o **9RTKSync** e o **9Router** com Docker e Docker Compose.

---

## 1. Pacotes oficiais e versões de imagem

As imagens Docker oficiais multiarquitetura (`linux/amd64` e `linux/arm64`) são publicadas no GitHub Container Registry (GHCR).

Use uma tag numérica para fixar uma release ou `:latest` para acompanhar a release estável mais nova. A tag atual está na [última release no GitHub](https://github.com/pathbit/9RTKSync/releases/latest). Para fixar no Compose, use a mesma tag numérica no campo `image`.

```bash
docker pull ghcr.io/pathbit/9rtksync:1.2.1
docker pull ghcr.io/pathbit/9rtksync:latest
docker buildx imagetools inspect ghcr.io/pathbit/9rtksync:1.2.1
```

O manifesto lista `linux/amd64` e `linux/arm64`. O `Digest` dele deve coincidir com o valor nas notas da release no GitHub.

Para reverter, baixe a tag numérica que estava implantada antes.

---

## Atualizando para a 1.2.1

A versão 1.2.1 atualiza as ações do GitHub que executam os testes e publicam as imagens Docker.
O arquivo `uv.lock` agora fixa `certifi` em 2026.11.20 no ambiente de testes.

Se você usa a 1.2.0, mantenha a configuração e os volumes de dados. Se usa uma tag numérica,
troque-a por `1.2.1`. Depois, baixe a nova imagem e recrie o sincronizador.

---

## Atualizando para a 1.2.0

A 1.2.0 passa nomes de arquivos, identificadores, rotas e ferramentas para o inglês. As rotas,
os campos de formulário e os parâmetros de consulta antigos e o perfil `tunel` do compose
continuam funcionando. O que pode pedir uma ação sua:

- **Rode uma vez, nesta ordem:** baixe a imagem nova e depois recrie. Com o túnel, acrescente
  `--profile tunnel` ao segundo comando.

  ```bash
  docker compose -f docker-compose.example.yml pull 9rtk-sync
  docker compose -f docker-compose.example.yml up -d --remove-orphans
  ```

  Sem o `pull`, o Compose continua rodando o `:latest` em cache, ainda a 1.1.0. Se você fixou uma
  tag numérica, troque antes para `1.2.0`. O serviço do túnel agora é `9rtk-tunnel`:
  `--remove-orphans` remove o que foi iniciado com o nome antigo, que de outro modo manteria o
  gateway público.
- **Entre de novo.** As sessões abertas terminam quando o contêiner reinicia.
- **Uma marca do log mudou.** `[PAINEL]` agora é `[DASHBOARD]`. Atualize qualquer alerta que a
  procure.
- **Ferramentas renomeadas, sem atalho:** `tools/testa_saida_de_rede` agora é
  `tools/check_egress.sh`, e `tools/valida_docs` agora é `tools/validate_docs.py`.
- **Combos novos:** `arsenal-supreme` e `arsenal-fast`. `arsenal-supremo` e `arsenal-rapido`
  continuam para os clientes que os pedem.
- **As mensagens de log estão em inglês.** A 1.1.0 as escrevia em português: atualize alertas que
  casem com o texto.
- **Logins que falham são registrados duas vezes,** nas palavras novas e nas da 1.1.0
  (`[LOGIN] credential refused on the form, from …` e
  `[LOGIN] credencial recusada no formulário, de …`), para que filtros como o do fail2ban continuem
  casando. Um filtro que case com qualquer linha `[LOGIN]` conta cada falha duas vezes.
- **Idioma.** Instalações novas começam em inglês. Uma instalação existente em que ninguém escolheu
  um idioma continua em português. A atualização é reconhecida pelos arquivos que
  a 1.1.0 deixou, que podem ser só o log: mantenha as pastas de dados e de logs, ou ela pode
  começar em inglês.

---

## Atualizando para a 1.1.0

O que pode pedir uma ação sua:

- **Logins do host** só chegam à conexão do 9Router da mesma conta (mesmo e-mail ou mesmo refresh token), e chaves de API do host não são mais gravadas: cadastre-as no 9Router.
- **Instalações nativas**: o `HOST_HOME` passa a ser usado como está. Remova `HOST_HOME=/host` de um ambiente copiado do `.env.example`.
- **`--status`** sai com 1 quando o banco pode ser lido mas não escrito.
- **Imagens fixadas**: o compose de exemplo roda `decolua/9router:0.6.5` e `headroom:0.46.0` em vez de `latest`. Se o seu já roda uma release mais nova, mantenha a sua tag.
- **Nome de host do painel.** Um painel acessado por um nome com ponto (`panel.example.com`) precisa desse nome em `ALLOWED_HOSTS`. Endereços IP, nomes sem ponto e o endereço público da entrada federada continuam aceitos.
- **Scripts que reaproveitam o cookie de sessão** precisam enviar `Origin` nos POSTs, e uma troca de senha feita com sessão pede a senha atual. Scripts que usam Basic Auth não precisam de nada.
- **Login local desligado** (entrada federada): o Basic Auth aceita somente a credencial de recuperação, não mais a senha local.

---

## 2. Início rápido com Docker avulso

Se você já tem uma instância do 9Router rodando no host ou na rede:

```bash
docker run -d \
  --name 9rtk-sync \
  --restart unless-stopped \
  --user 1000:1000 \
  -p 127.0.0.1:9091:9090 \
  -v 9router_data:/app/data \
  -v "${HOME}:/host:ro" \
  -v 9rtksync_logs:/app/logs \
  -e DB_PATH=/app/data/db/data.sqlite \
  -e LOG_DIR=/app/logs \
  -e ROUTER_URL=http://host.docker.internal:20128 \
  -e DASHBOARD_USER=admin \
  -e DASHBOARD_PASSWORD=sua-senha-segura \
  ghcr.io/pathbit/9rtksync:latest
```

`9router_data` representa o volume ou a pasta que guarda o `db/data.sqlite` do seu 9Router; a stack
de exemplo o chama de `9rtksync-stack_9router_data`.

---

## 3. Implantação em produção com Docker Compose

A montagem padrão de produção roda o 9Router (gateway) e o 9RTKSync (sincronizador) numa rede de gerenciamento interna e isolada (`9rtksync-net`), e na rede de inferência compartilhada `rtk-inference-net`, que precisa existir antes de a stack subir (`docker network create rtk-inference-net`). O exemplo roda a imagem do gateway original com `user: "1000:1000"` no sincronizador; para um fork ou uma reescrita, [Variantes de gateway](Gateway-Variants-pt-BR.md) traz a `image`, o `user:` e os caminhos a trocar.

### Passo 1: preparar a configuração

```bash
cp .env.example .env
# Edite o .env e preencha INITIAL_PASSWORD, JWT_SECRET e DASHBOARD_PASSWORD
```

### Passo 2: subir a stack

```bash
docker compose -f docker-compose.example.yml up -d
```

### Serviços e portas

| Serviço | Nome do contêiner | Porta interna | Porta publicada no host | Função |
| :--- | :--- | :--- | :--- | :--- |
| **9Router** | `9rtk-router` | `20128` | `127.0.0.1:8081` | API e administração do gateway |
| **9RTKSync** | `9rtk-sync` | `9090` | `127.0.0.1:9091` | Painel do guardião e healthz |
| **Headroom** *(opcional)* | `9rtk-headroom` | `8787` | `127.0.0.1:8787` | Proxy de compressão de tokens |

Acesso ao painel: **http://localhost:9091**

---

## 4. Headroom (opcional)

O Headroom é um proxy que comprime o que a sua ferramenta de código envia ao 9Router. Suba o perfil
dele e aponte a ferramenta para `http://127.0.0.1:8787/v1` com a sua chave do 9Router:

```bash
docker compose -f docker-compose.example.yml --profile headroom up -d
```

---

## 5. Acesso remoto

As portas ficam presas em `127.0.0.1`. Leia [Acesso remoto](Remote-Access-pt-BR.md) antes de ligar
qualquer um dos perfis: na ordem errada, quem alcançar o endereço gasta os seus saldos de LLM.

```bash
# Cloudflare: sem TUNNEL_TOKEN é um quick tunnel; `docker logs 9rtk-tunnel` mostra o endereço
docker compose -f docker-compose.example.yml --profile tunnel up -d

# Tailscale: entra na sua tailnet com o TS_AUTHKEY e não publica nada nela
docker compose -f docker-compose.example.yml --profile tailnet up -d
```

---

## 6. Healthchecks e monitoramento dos contêineres

Confira o estado de todos os serviços:

```bash
docker compose -f docker-compose.example.yml ps
```

O sincronizador expõe `/healthz` na porta 9090 (9091 no host): `200 OK`, `503 DATABASE_NOT_READY`
ou `503 ROUTER_SERVICE_UNREACHABLE`. O significado de cada um está em
[Solução de problemas](Troubleshooting-pt-BR.md#healthz-responde-503).
