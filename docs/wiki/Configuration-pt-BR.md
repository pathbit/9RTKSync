# Configuração

[English](Configuration.md) | Português (Brasil) | [Español](Configuration-es.md)

Tudo é definido por variável de ambiente; o painel nunca é necessário para configurar o serviço.

Os valores são lidos primeiro do ambiente do processo e depois de um arquivo `.env` no diretório de
trabalho (o `load_dotenv` nunca sobrescreve uma variável já definida).

As chaves de liga e desliga (`CRON_ENABLED`, `COMBOS_SYNC_ENABLED`, `CREDENTIAL_CHECK_ENABLED`,
`ENABLE_WEB_DASHBOARD`) ficam ligadas com `1`, `true`, `yes` ou `on`, em maiúsculas ou minúsculas;
qualquer outra palavra desliga o recurso, e um valor vazio mantém o padrão. Um ajuste numérico
(`SYNC_INTERVAL`, `CRON_INTERVAL`, `REFRESH_MARGIN`, `WEB_PORT`, `CREDENTIAL_CHECK_TIMEOUT`) que
não seja um número interrompe a inicialização com código de saída `2` e uma mensagem que nomeia a
variável.

---

## Banco de dados e descoberta no host

| Variável | Padrão | Descrição |
| :--- | :--- | :--- |
| `DB_PATH` | autodetectado | Caminho do arquivo SQLite do 9Router. Sem definir, vence o primeiro candidato que existir: `/app/data/db/data.sqlite`, `/app/data/data.sqlite`, `/app/data/storage.sqlite`, `~/.9router/data/db/data.sqlite`, `~/.9router/data.sqlite`, `~/.9router/db/data.sqlite`, `/data/db/data.sqlite` (`~` é o `HOST_HOME`). |
| `HOST_HOME` | autodetectado | Pasta do usuário do host montada no contêiner. Sem definir, cai em `/root/host`, depois em `/host`, depois na pasta do próprio processo. Definida, é usada como está: se a pasta não existir ou o usuário do contêiner não puder entrar nela, nenhuma credencial do host é descoberta e um `WARNING` a nomeia. O exemplo a monta em `/host`: um usuário de contêiner diferente de root não consegue entrar em `/root`, então uma pasta montada dentro dele nunca é lida. Os arquivos são lidos como o usuário do contêiner (a linha `user:`): um arquivo de credencial que esse uid não pode ler (esse tipo de arquivo costuma ter modo `0600` e pertencer ao seu usuário no host) é pulado sem nenhuma linha de log. Num host cujo usuário não é esse uid, nada é descoberto até o uid receber acesso de leitura aos arquivos e às pastas acima deles. |
| `DATA_DIR` | — | Diretório base dos arquivos de estado do próprio painel (`ui_prefs.sqlite`, `.dashboard_recovery`, `.sso_client_secret`). O padrão é o diretório que contém o `DB_PATH`. |
| `ANTIGRAVITY_TOKEN_PATH` | — | Caminho extra para um arquivo de credencial do Antigravity/Gemini. É tentado depois dos locais embutidos do token avulso e antes do `oauth_creds.json`. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | — | Cliente OAuth usado para renovar contas Google, quando nem a conexão nem o login do host trazem um. |
| `ANTIGRAVITY_CLIENT_ID`/`_SECRET`, `GEMINI_CLI_CLIENT_ID`/`_SECRET` | — | Um par por ferramenta, que vence `GOOGLE_CLIENT_*`. No 9Router 0.6.5 os valores estão em `open-sse/providers/registry/{antigravity,gemini-cli}.js`. |
| `MODULE` | `all` | Quais combos sincronizar: `all` (ou `0003`) gerencia `arsenal-supreme`, `arsenal-fast`, `arsenal-offline`, `claudegravity-fallback` e `claudegravity-thinking`, além de `arsenal-supremo` e `arsenal-rapido`, mantidos para clientes que ainda os pedem; qualquer outro valor gerencia só os dois `claudegravity-*`. Um combo seu que já se chame `arsenal-supreme` ou `arsenal-fast` não é mexido. Um modelo só é mantido quando o provedor dele tem uma conta ativa e aceita (`ag` = Antigravity); `arsenal-offline` usa um modelo da conexão Ollama local (`ollama-local`). |

---

## Conectividade com o gateway

| Variável | Padrão | Descrição |
| :--- | :--- | :--- |
| `ROUTER_URL` | `http://127.0.0.1:20128` | URL base do gateway 9Router, usada pelo `/healthz` e pelo botão **Testar conexão**. |
| `ROUTER_API_KEY` | *(vazio)* | Uma chave do gateway, em claro, enviada como bearer quando o painel lê o catálogo de modelos (`/v1/models`). Definida, é usada no lugar da chave lida do banco do gateway, e nunca é registrada em log nem desenhada na tela. É necessária quando o gateway guarda as próprias chaves só como hash ou máscara: veja [Variantes de gateway](Gateway-Variants-pt-BR.md). |

---

## Sincronização e agendamento

| Variável | Padrão | Descrição |
| :--- | :--- | :--- |
| `SYNC_INTERVAL` | `300` | Segundos entre passadas de sincronização. |
| `REFRESH_MARGIN` | `900` | Segundos de validade restante abaixo dos quais um token é renovado. |
| `CRON_INTERVAL` | herda `SYNC_INTERVAL` | Intervalo próprio do agendador, quando você quer que ele difira da passada de sincronização. |
| `CRON_ENABLED` | `1` | `0` desliga por completo o agendador automático. A sincronização passa a acontecer só por acionamento manual (`--once`, o botão **Sincronizar agora** ou `POST /api/sync`). |
| `COMBOS_SYNC_ENABLED` | `1` | `0` deixa os combos do gateway como estão: o ciclo não insere, atualiza nem remove nenhum. Com `1`, um combo gerenciado só é gravado quando os modelos ou o tipo dele mudaram. |
| `CREDENTIAL_CHECK_ENABLED` | `1` | Pergunta a cada provedor se a credencial guardada ainda é aceita. `0` desliga a verificação ao vivo e o painel passa a informar `Não verificada`. Uma credencial que o gateway cifrou em repouso nunca é enviada, então também não é verificada. A credencial vai só para o endereço para o qual foi guardada: quando esse endereço redireciona, mesmo para ele próprio (`http` para `https`, uma barra no fim), a chave não acompanha e a verificação informa `unreachable` com `Redirected: the credential is not sent to another address`. Grave o endereço final na conexão. |
| `CREDENTIAL_CHECK_TIMEOUT` | `8` | Segundos permitidos para cada sondagem de credencial. |

> **Um token só é renovado dentro da margem.** Com os padrões, um token com 24 minutos restantes
> *não* é renovado, porque 24 min > 15 min. Esse é o comportamento correto, não uma falha — o
> painel informa o motivo conexão por conexão. Veja [Solução de problemas](Troubleshooting-pt-BR.md).

---

## Painel web

| Variável | Padrão | Descrição |
| :--- | :--- | :--- |
| `ENABLE_WEB_DASHBOARD` | `1` | `0` roda o sincronizador em modo headless, sem nenhum servidor HTTP. |
| `WEB_HOST` | `0.0.0.0` | Interface de escuta **dentro** do contêiner. Mantenha a porta publicada presa em `127.0.0.1` no host. |
| `WEB_PORT` | `9090` | Porta interna. Igual nos três sincronizadores; o que muda é a porta publicada no host (`9091` aqui, `9092` no OmniRTKSync, `9093` no LiteLlmRTKSync). |
| `ALLOWED_HOSTS` | *(vazio)* | Nomes extras pelos quais o painel atende, separados por vírgula (`*` aceita qualquer um). Endereços IP, nomes sem ponto e o endereço público da entrada federada são sempre aceitos; qualquer outro `Host` recebe `421`. |
| `TRUSTED_PROXIES` | *(vazio)* | Proxies reversos cujo `X-Forwarded-For` é considerado verdadeiro, como endereços ou redes (`172.18.0.0/16`), para que o teto de tentativas conte o visitante e não o proxy. |

---

## Autenticação

| Variável | Padrão | Descrição |
| :--- | :--- | :--- |
| `DASHBOARD_USER` | `admin` | Usuário do painel. |
| `DASHBOARD_PASSWORD` | *(vazio)* | Senha do painel. Se ficar vazia, o primeiro acesso usa a credencial de recuperação gerada na primeira inicialização. |
| `DASHBOARD_RECOVERY_HASH` | gerado | Credencial de emergência: entre como `admin` com este valor como senha. Sem definir, um valor aleatório é gerado na primeira inicialização, guardado com modo `0600` em `.dashboard_recovery` e nunca registrado em log. |

**Modo headless.** Definir `DASHBOARD_PASSWORD` faz do ambiente a fonte da verdade
(`DASHBOARD_USER` sozinho não faz): as credenciais salvas pela tela são ignoradas, e trocar a senha
pelo painel responde `409 Conflict`. Comente a variável para devolver o controle ao painel.

As regras completas estão em [Autenticação](Authentication-pt-BR.md).

**Entrada federada (SSO).** São duas variáveis, e todo o resto é configurado pela tela:

| Variável | Padrão | Significado |
| :--- | :--- | :--- |
| `OIDC_CLIENT_SECRET` | *(vazio)* | Segredo do cliente da aplicação OIDC. Definido aqui, o ambiente vence o arquivo que a tela grava, e a tela trava o campo. Se ficar vazio, o painel guarda o segredo em `.sso_client_secret` com modo `0600`, ao lado da credencial de recuperação. |
| `SSO_DISABLED` | `0` | `1` desliga a entrada federada sem tocar no banco — o caminho de emergência para voltar quando o provedor de identidade está fora do ar. |

As regras completas estão em [Entrada federada (SSO)](Single-Sign-On-pt-BR.md).

---

## Logs

| Variável | Padrão | Descrição |
| :--- | :--- | :--- |
| `LOG_DIR` | `<DB_PATH dir>/logs` | Diretório dos arquivos de log. Cai em `~/.9rtksync/logs`. |
| `LOG_RETENTION_DAYS` | `30` | Dias antes de os arquivos rotacionados serem apagados. Mínimo `1`. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` ou `ERROR`. |
| `LOG_TO_STDOUT` | `1` | `0` para de espelhar os eventos no stdout do contêiner. |

Detalhes em [Logs](Logging-pt-BR.md).

---

## Opções de linha de comando

As opções de linha de comando têm precedência sobre o ambiente em uma única execução:

```bash
9RTKSync --status  --db-path /path/to/data.sqlite
9RTKSync --once    --db-path /path/to/data.sqlite
9RTKSync --daemon  --db-path /path/to/data.sqlite --interval 60 --margin 1200 --port 9090
9RTKSync --daemon  --no-web
```

---

## Exemplo totalmente headless

Sem painel, sem configuração interativa, agendador a cada minuto, logs guardados por 90 dias:

```yaml
environment:
  - DB_PATH=/app/data/db/data.sqlite
  - ROUTER_URL=http://9rtk-router:20128
  - SYNC_INTERVAL=60
  - REFRESH_MARGIN=1200
  - ENABLE_WEB_DASHBOARD=0
  - LOG_DIR=/app/logs
  - LOG_RETENTION_DAYS=90
  - LOG_TO_STDOUT=0
# A imagem traz um HEALTHCHECK que consulta /healthz, que só o painel serve.
# Com o painel desligado, essa consulta nunca tem sucesso e o contêiner fica
# marcado como unhealthy para sempre -- o que também impede que qualquer
# `depends_on: service_healthy` seja satisfeito. Desligue a verificação junto
# com o painel:
healthcheck:
  disable: true
```
