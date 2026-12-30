# Instalação

[English](Installation.md) | Português (Brasil) | [Español](Installation-es.md)

Há dois caminhos suportados: Docker (recomendado) e um ambiente virtual Python local.
Para um guia completo com Docker run, Compose, Headroom, Tunnel e Tailscale, veja [Implantação com Docker](Docker-Deployment-pt-BR.md).

---

## Início rápido

- Para implantar com Docker, instale o [Docker com Compose](https://docs.docker.com/compose/install/). As imagens oficiais suportam `linux/amd64` e `linux/arm64`.
- Para conectar a um gateway existente, tenha o [9Router](https://github.com/decolua/9router) em execução e acessível ao sincronizador.
- Para desenvolvimento local, instale o [Python 3.10 ou posterior](https://www.python.org/downloads/) e use um ambiente virtual. Instale o [Git](https://git-scm.com/downloads) para clonar o repositório.
- Para as ferramentas de agente opcionais, instale o [Node.js 24 LTS ou posterior](https://nodejs.org/en/download) e siga o [início rápido das ferramentas de agente](https://github.com/pathbit/9RTKSync/blob/main/docs/agent-tools.pt-BR.md).

1. Clone o repositório com `git clone https://github.com/pathbit/9RTKSync.git`.
2. Na raiz do repositório, copie [`.env.example`](https://github.com/pathbit/9RTKSync/blob/main/.env.example) para `.env` e preencha `INITIAL_PASSWORD` e `JWT_SECRET`. Defina `DASHBOARD_PASSWORD` para fixar a senha do painel no `.env`. Se deixar vazio, siga as [instruções do primeiro acesso](Authentication-pt-BR.md).
3. Confira a rede compartilhada com `docker network inspect rtk-inference-net`. Se ela não existir, crie uma vez com `docker network create rtk-inference-net`.
4. Valide a configuração e suba os serviços com o [arquivo do Compose versionado](https://github.com/pathbit/9RTKSync/blob/main/docker-compose.example.yml).

```bash
docker compose --env-file .env -f docker-compose.example.yml config --quiet
docker compose --env-file .env -f docker-compose.example.yml up -d
```

O primeiro comando deve terminar sem erro. Depois de subir, abra o painel em `http://127.0.0.1:9091`. O endpoint `/healthz` deve responder HTTP 200 assim que o 9Router estiver pronto e acessível ao sincronizador.

## Docker Compose

O [`docker-compose.example.yml`](https://github.com/pathbit/9RTKSync/blob/main/docker-compose.example.yml)
é a stack para copiar; o [Início rápido](#início-rápido) a sobe, e o painel responde em
**http://localhost:9091**. Para acrescentar o sincronizador a um gateway que você já roda, copie o
serviço `9rtk-sync` e dê a ele o volume de dados e o endereço do seu gateway;
[Por que esses detalhes importam](#por-que-esses-detalhes-importam) diz o que precisa coincidir.

A imagem oficial é publicada no GHCR pelo GitHub Actions:

```bash
docker pull ghcr.io/pathbit/9rtksync:latest
```

### Por que esses detalhes importam

- **A imagem e o `user: "1000:1000"` são os do gateway original.** Um fork ou uma reescrita pode
  rodar com outro uid ou guardar os dados em outro lugar: [Variantes de gateway](Gateway-Variants-pt-BR.md)
  traz as linhas a trocar.
- **O `9router_data` é compartilhado.** O sincronizador lê e escreve o mesmo arquivo SQLite que o
  gateway usa; sem o volume compartilhado ele não tem o que consertar.
- **O `${HOME}` é montado somente para leitura.** As credenciais do Antigravity e do Gemini CLI
  ficam na pasta do usuário no host (`~/.gemini/`, `~/.config/antigravity/`). Somente leitura basta
  — o sincronizador nunca escreve ali.
- **A porta fica presa em `127.0.0.1`.** O painel lê metadados de credenciais; ele não pode ser
  acessível pela internet.
- **Um volume nomeado para os logs.** Sem ele, os logs morrem junto com o contêiner. Veja [Logs](Logging-pt-BR.md).

---

## Ambiente virtual local

Instale o [Python 3.10 ou posterior](https://www.python.org/downloads/) e o [Git](https://git-scm.com/downloads) para obter o código.
O CI testa automaticamente as duas versões menores estáveis mais recentes do Python ainda com suporte.
A imagem Docker publicada usa a mais antiga das duas. Ao criar a imagem localmente, o padrão é Python 3.14.

```bash
git clone https://github.com/pathbit/9RTKSync.git
cd 9RTKSync

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e .
```

### Comandos

```bash
# Status das conexões e dos combos, sem gravar nada
9RTKSync --status --db-path ~/.9router/db/data.sqlite

# Uma passada de sincronização agora
9RTKSync --once --db-path ~/.9router/db/data.sqlite

# Daemon contínuo com o painel
9RTKSync --daemon --db-path ~/.9router/db/data.sqlite

# Daemon sem o servidor web
9RTKSync --daemon --no-web
```

`--db-path` é opcional: sem ele, o sincronizador procura nos locais usuais. Veja
[Configuração](Configuration-pt-BR.md).

| Comando | Saída `0` | Saída `1` |
| :--- | :--- | :--- |
| `--status` | Conexões e combos listados. | O banco não existe, não é um banco do 9Router ou não pode ser lido e escrito; a causa vem depois de `[ERROR]`. |
| `--once` | O ciclo rodou, ou o gateway ainda não criou o banco. | O banco foi recusado ou não pode ser escrito, ou uma conexão falhou; a causa vem depois de `[ERROR] Synchronization failed:`. |

Todos os modos saem com `2` quando um ajuste numérico não é um número. As mensagens estão em
[Variantes de gateway](Gateway-Variants-pt-BR.md#gateways-não-suportados-ou-que-não-podem-ser-usados).

---

## Rodar os testes

```bash
source .venv/bin/activate
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py"
```

Ou sem instalar nada localmente:

```bash
./run_tests.sh
```

---

## Atualização

```bash
docker compose --env-file .env -f docker-compose.example.yml pull 9rtk-sync
docker compose --env-file .env -f docker-compose.example.yml up -d --remove-orphans
```

O `pull` vem primeiro: sem ele, o Compose continua rodando o `:latest` em cache. Com o túnel,
acrescente `--profile tunnel` ao segundo comando. Vindo da 1.1.0, leia também
[Atualizando para a 1.2.0](Docker-Deployment-pt-BR.md#atualizando-para-a-120).

O estado que sobrevive às atualizações fica no volume de dados: `ui_prefs.sqlite` (idioma da
interface e credenciais definidas na tela) e `.dashboard_recovery` (hash de recuperação de
emergência). Nada disso é guardado no banco do próprio gateway.
