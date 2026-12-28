# Guia de Implantação via Docker e Docker Compose

[English](Docker-Deployment.md) | Português (Brasil)

Como rodar o **9RTKSync** e o **9Router** com Docker e Docker Compose.

## 1. Pacotes oficiais e versões de imagem

As imagens oficiais para `linux/amd64` e `linux/arm64` são publicadas no GitHub Container Registry. Use a tag numérica para fixar uma release ou `:latest` para acompanhar a versão estável mais recente. Consulte a [última release no GitHub](https://github.com/pathbit/9RTKSync/releases/latest) para ver a tag atual. No Compose, fixe a mesma tag no campo `image`.

```bash
docker pull ghcr.io/pathbit/9rtksync:1.1.0
docker pull ghcr.io/pathbit/9rtksync:latest
docker buildx imagetools inspect ghcr.io/pathbit/9rtksync:1.1.0
```

O manifesto lista `linux/amd64` e `linux/arm64`. O campo `Digest` deve coincidir com o valor nas notas da release no GitHub.

Para reverter, use a tag numérica que estava em produção.

## Atualizando para a 1.2.0

A 1.2.0 passa nomes de arquivos, identificadores, rotas e ferramentas para o inglês. As rotas,
campos de formulário e parâmetros antigos e o perfil `tunel` do compose continuam funcionando. O
que pode pedir uma ação sua:

- **Rode uma vez:** `docker compose -f docker-compose.example.yml up -d --remove-orphans` (com `--profile tunnel` se você usa o túnel).
  O serviço do túnel agora é `9rtk-tunnel`. Um túnel iniciado com o nome antigo continua rodando,
  e mantém o gateway público, até ser removido.
- **Entre de novo.** As sessões abertas terminam quando o contêiner reinicia.
- **Uma marca do log mudou.** `[PAINEL]` agora é `[DASHBOARD]`. Atualize alertas que a procurem.
- **Ferramentas renomeadas, sem atalho:** `tools/testa_saida_de_rede` virou `tools/check_egress.sh`
  e `tools/valida_docs` virou `tools/validate_docs.py`.
- **Combos novos:** `arsenal-supreme` e `arsenal-fast`. `arsenal-supremo` e `arsenal-rapido`
  continuam para os clientes que os pedem.

## Atualizando para a 1.1.0

O que pode pedir uma ação sua:

- **Logins do host** só chegam à conexão do 9Router da mesma conta (mesmo e-mail ou mesmo refresh token), e chaves de API do host não são mais gravadas: cadastre-as no 9Router.
- **Instalação nativa**: o `HOST_HOME` passa a ser usado como está. Remova `HOST_HOME=/host` de um ambiente copiado do `.env.example`.
- **`--status`** sai com 1 quando o banco pode ser lido mas não gravado.
- **Imagens fixadas**: o compose de exemplo usa `decolua/9router:0.6.5` e `headroom:0.46.0` em vez de `latest`. Se a sua instalação já roda uma versão mais nova, mantenha a sua tag.
- **Nome de host do painel.** Um painel acessado por um nome com ponto (`painel.exemplo.com`) precisa desse nome em `ALLOWED_HOSTS`. Endereços IP, nomes sem ponto e o endereço público do login único continuam aceitos.
- **Scripts que reaproveitam o cookie de sessão** precisam enviar `Origin` nos POSTs, e a troca de senha feita com sessão pede a senha atual. Scripts com Basic Auth não precisam de nada.
- **Login local desligado** (login único): o Basic Auth aceita somente a credencial de recuperação, não mais a senha local.

## 2. Implantação Rápida com Docker Run

Para executar o sincronizador apontando para um 9Router já existente:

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

`9router_data` é o volume ou a pasta que guarda o `db/data.sqlite` do seu 9Router; a stack de
exemplo o chama de `9rtksync-stack_9router_data`.

## 3. Implantação Completa com Docker Compose

```bash
# 1. Prepare as variáveis de ambiente
cp .env.example .env

# 2. Inicie a stack
docker compose -f docker-compose.example.yml up -d
```

Acesse o painel web em: **http://localhost:9091**

O exemplo usa a imagem do gateway original e `user: "1000:1000"` no sincronizador; para um fork ou uma reescrita, [Variantes de gateway](Gateway-Variants-pt-BR.md) traz a `image`, o `user:` e os caminhos a trocar.

## 4. Headroom (opcional)

O Headroom é um proxy que compacta o que a sua ferramenta envia ao 9Router. Suba o perfil e aponte a
ferramenta para `http://127.0.0.1:8787/v1` com a sua chave do 9Router:

```bash
docker compose -f docker-compose.example.yml --profile headroom up -d
```

## 5. Acesso remoto

As portas ficam em `127.0.0.1`. Leia [Acesso remoto](Remote-Access-pt-BR.md) antes de ligar
qualquer um dos perfis: na ordem errada, quem alcançar o endereço gasta as suas contas.

```bash
# Cloudflare: sem TUNNEL_TOKEN é um quick tunnel; `docker logs 9rtk-tunnel` mostra o endereço
docker compose -f docker-compose.example.yml --profile tunnel up -d

# Tailscale: entra na sua tailnet com o TS_AUTHKEY e não publica nada nela
docker compose -f docker-compose.example.yml --profile tailnet up -d
```
