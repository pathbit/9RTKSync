# 9RTKSync · 9Router Universal Token & Connection Synchronizer

[English](README.md) | Português (Brasil) | [Español](README.es.md)

[![CI](https://github.com/pathbit/9RTKSync/actions/workflows/ci.yml/badge.svg)](https://github.com/pathbit/9RTKSync/actions/workflows/ci.yml)
[![Release and Docker Package](https://github.com/pathbit/9RTKSync/actions/workflows/release.yml/badge.svg)](https://github.com/pathbit/9RTKSync/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Docker Package](https://img.shields.io/badge/docker-ghcr.io%2Fpathbit%2F9rtksync-blue)](https://github.com/pathbit/9RTKSync/pkgs/container/9rtksync)

O **9RTKSync** mantém funcionando as contas de um gateway [9Router](https://github.com/decolua/9router).
Ele renova tokens OAuth antes do vencimento, reescreve datas de validade que o gateway não
consegue ler, remove travas de rate limit já vencidas e mostra por que cada conta foi ou não
renovada.

Projetos irmãos: [OmniRTKSync](https://github.com/pathbit/OmniRTKSync) para o OmniRoute e
[LiteLlmRTKSync](https://github.com/pathbit/LiteLlmRTKSync) para o LiteLLM.

## Recursos

- **Conserto de validade.** Um valor que o gateway não lê interrompe a renovação que ele faz. O
  9RTKSync o reescreve em ISO 8601 e não toca em um valor que já traz fuso.
- **Renovação OAuth.** Contas Google Antigravity e Gemini CLI são renovadas 15 minutos antes do
  vencimento (`REFRESH_MARGIN`). Contas Claude, GitHub Copilot, Codex, Kiro e Kimi são renovadas
  quando a conexão traz o próprio `clientId`; uma conta sem endpoint de token conhecido (Windsurf)
  só é monitorada. Chaves de API do host são comparadas, nunca gravadas.
- **Travas de rate limit.** Travas `rateLimitedUntil` e `modelLock_*` vencidas são removidas e o
  `backoffLevel` é zerado. Uma trava em curso não é mexida.
- **Combos.** `arsenal-supreme`, `arsenal-fast`, `arsenal-offline`, `claudegravity-fallback` e
  `claudegravity-thinking`, além de `arsenal-supremo` e `arsenal-rapido` para clientes que ainda os
  pedem. Um combo lista só modelos de contas ativas e aceitas. `COMBOS_SYNC_ENABLED=0` deixa os
  combos do gateway como estão.
- **Painel.** Renderizado no servidor, na porta `9090` do contêiner, publicado em
  `127.0.0.1:9091`.

## Início rápido

Você precisa do [Docker com Compose](https://docs.docker.com/compose/install/) e do [Git](https://git-scm.com/downloads).

```bash
git clone https://github.com/pathbit/9RTKSync.git
cd 9RTKSync
cp .env.example .env    # preencha INITIAL_PASSWORD e JWT_SECRET
docker network create rtk-inference-net    # uma vez; pule se já existir
docker compose --env-file .env -f docker-compose.example.yml up -d
```

Abra `http://127.0.0.1:9091`. `/healthz` responde 200 quando o 9Router está pronto e acessível.

Usa um fork ou uma reescrita do 9Router? Veja [Variantes de gateway](docs/wiki/Gateway-Variants-pt-BR.md).

## Como entrar

Usuário `admin` (ou `DASHBOARD_USER`), senha `DASHBOARD_PASSWORD` do `.env`. Não existe senha de
fábrica: com ela vazia, leia a credencial de recuperação e defina uma senha na tela
([Autenticação](docs/wiki/Authentication-pt-BR.md)):

```bash
docker exec 9rtk-sync cat /app/data/db/.dashboard_recovery
```

## Imagens

```bash
docker pull ghcr.io/pathbit/9rtksync:1.2.2
docker pull ghcr.io/pathbit/9rtksync:latest
```

Uma tag numérica fixa uma versão; `:latest` acompanha a versão estável mais nova. A
[última release no GitHub](https://github.com/pathbit/9RTKSync/releases/latest) lista a versão e o
digest. O [`docker-compose.example.yml`](docker-compose.example.yml) é a stack para copiar. Para
acrescentar o sincronizador a um gateway que você já roda, copie o serviço `9rtk-sync`: mesmo volume de dados e `user:`, `DB_PATH`, `ROUTER_URL`.

## Documentação

Comece pela [página inicial da wiki](docs/wiki/Home-pt-BR.md): instalação, todas as variáveis de
ambiente, o painel, o login, os logs e a solução de problemas. Vindo da 1.1.0: baixe a imagem nova
(`pull`) antes do `up -d --remove-orphans` e leia
[Atualizando para a 1.2.0](docs/wiki/Docker-Deployment-pt-BR.md#atualizando-para-a-120).

## Desenvolvimento

Requer Python 3.10 ou posterior. O CI testa automaticamente as duas versões menores estáveis mais recentes do Python ainda com suporte.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
make test    # ou, só com Docker: make test-container
```

Para rodar localmente, aponte `ROUTER_URL` para o seu gateway, defina `WEB_HOST=127.0.0.1` e remova `DB_PATH`, `HOST_HOME` e `LOG_DIR`. Depois:

```bash
9RTKSync --status --db-path /path/to/data.sqlite
9RTKSync --once --db-path /path/to/data.sqlite
9RTKSync --daemon --db-path /path/to/data.sqlite
```

O `docker-compose.test.yml` é uma bancada viva (um gateway real mais o sincronizador). Para conferir uma imagem construída: `pip install ".[test]"`, `docker build -t 9rtksync:test .` e
`TEST_DOCKER_IMAGE=9rtksync:test python3 -m unittest tests/test_container.py`.

Ferramentas de agente: [recursos do AgentDevKit](.pbai4devs/README.md),
[seleção do projeto](.pbai4devs/project.json), [guia](docs/agent-tools.pt-BR.md).

## Como contribuir

- `main` é o único branch e é protegido: abra um pull request a partir de um fork e aguarde o CI.
- Os commits levam a identidade da pessoa que contribui. Agentes de código nunca assinam commits nem
  acrescentam atribuição de agente.
- Relate bugs e peça provedores nas [Issues do GitHub](https://github.com/pathbit/9RTKSync/issues).
- Gateway original: [9Router no GitHub](https://github.com/decolua/9router).

## Licença

MIT. Veja [LICENSE](https://github.com/pathbit/9RTKSync/blob/main/LICENSE).

Feito com ❤️ pela [Pathbit](https://www.pathbit.com.br/)
