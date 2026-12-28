# Licenciamento e capacidade: quantas assinaturas para quantas pessoas

[English](Licensing-And-Capacity.md) | Português (Brasil)

"Somos doze devs, quantas assinaturas Max eu compro?" é a primeira pergunta
depois que o gateway sobe, e é a que esta wiki não fecha com uma tabela. Não por
falta de conta: porque **nenhuma assinatura de consumo publica a capacidade
absoluta dela**. A Anthropic publica multiplicador e janela; a OpenAI publica
faixas e em seguida diz que não são fixas; o Google remete ao painel. Um único
número do quadro inteiro vem com valor absoluto — e vem carimbado *por usuário*.

## A parte que não depende de medir nada

Para Claude Pro/Max, `L = N`. Doze devs, doze assinaturas, cada uma comprada e
autenticada pelo próprio titular. Isso não é achado de capacidade, é o texto da
licença
`[FONTE: https://code.claude.com/docs/en/legal-and-compliance — lido em 12/09/2026]`:

> "**Customers may not pay for, resell, or intermediate Claude usage on their end
> users' behalf.** Each end user must authenticate with their own Anthropic API
> key, Claude subscription plan credentials, or 3P inference provider
> credential."

O gateway não reduz esse número, e este aqui não tenta. O que ele faz é manter
vivas, legíveis e observáveis contas que **já são individuais**. É aí que ele se
paga — não em comprar menos assinatura.

Para Google AI Pro / Antigravity e para planos OpenAI, os termos equivalentes
**não foram lidos aqui**: `[A VERIFICAR: ler os termos de cada fornecedor e citar
URL + data, como foi feito com a Anthropic]`. Não presuma simetria.

## O buraco honesto

O Gemini Code Assist é a única linha do quadro com número fechado — **1.500
requisições por usuário por dia** no Standard, **2.000** no Enterprise, **2** por
segundo por usuário
`[FONTE: https://docs.cloud.google.com/gemini/docs/quotas — lido em 12/09/2026]`.
E repare na forma: não existe um pote de 1.500 que doze devs dividem; existem
doze potes de 1.500. É a mesma forma que a licença impõe acima.

Então um termo fica vazio de propósito: `[A MEDIR]` **`C_window`, a capacidade de
uma assinatura dentro da janela de reset.** Ninguém publica. Enquanto ele não for
medido, qualquer tabela "1 licença = 4 devs" é invenção.

## A fórmula e a tabela

```
U_sim = N × c
D     = U_sim × R_h × (T_tot + T_out) × W_h × (1 + F)
L     = ceil( D / C_window )
```

O perfil abaixo é um **instantâneo de uma máquina, congelado num instante** — não
uma constante. O histórico em `~/.claude/projects` cresce a cada sessão, então
rodar sem recorte dá outro número a cada dia; o recorte é o que torna o bloco
reproduzível em vez de apenas plausível:

```bash
python3 tools/measure_agent_usage.py --until 2026-09-13T02:00:00Z
```

`[FONTE: o comando acima, executado em 12/09/2026 na máquina do autor — o
recorte 2026-09-13T02:00:00Z é 23:00 no fuso local, UTC−3. Reproduz
bit a bit naquela máquina enquanto o Claude Code guardar os arquivos daquele
período; na sua ele vai imprimir os seus números, não estes.]`

Dali saem 131 sessões e 7.332 turnos **deduplicados por `message.id`** — contar
linha em vez de `id` infla a contagem em **2,37×** (17.382 linhas viram 7.332
turnos), e é o próprio script que imprime esse fator, na linha `inflacao`, sobre
a mesma população que ele usa no resto do bloco: as linhas `type: "assistant"`
com objeto `usage` de contagem positiva, timestamp legível e dentro do recorte.
`R_h` mediana 206 req/h, `T_tot` mediana 88.442 tokens, `T_out` mediana 723.
Trate `R_h` como **sessão de agente**, uma requisição a cada ~17 s, não como um
dev digitando; rode o script no seu ambiente.

**A unidade dos dois lados da divisão tem que ser a mesma.** Aqui o caminho é
assinatura, e o medidor da assinatura não publica o que conta — então `D` e
`C_window` ficam os dois em **token total**, leitura de cache inclusa. A regra
"só entrada não-cacheada conta para o ITPM" é da página de rate limits **da
API**, não do medidor de um Pro/Max, e importá-la para cá não é diferença de
arredondamento: no histórico medido a mediana da entrada total é **22,6×** a
mediana da entrada que contaria para ITPM (88.442 ÷ 3.914 — razão entre duas
medianas, serve para ordem de grandeza e não para contabilidade). Quem mistura
as duas dimensiona o time por um vigésimo da demanda dele.

`W_h = 5 h`, em **token total**, sobre o perfil medido acima.

`c = 0,6` e folga `F = 0,30` são **arbitrados, não medidos** — não há medição de
concorrência nenhuma nesta página, e `c` continua sendo um `[A MEDIR]` declarado.
São apenas os valores escolhidos dentro de `tools/sizing.py` para
que a fórmula tenha o que resolver: o script é onde eles foram *arbitrados*, não
evidência a favor deles. Varie os dois lá e meça os seus.
`[FONTE: tools/sizing.py, executado em 12/09/2026 — ele calcula D a partir do
perfil medido; c e F são constantes dele mesmo]`

| Perfil | Devs | `U_sim` | Demanda `D` na janela de 5 h | Licenças |
| :--- | ---: | ---: | ---: | :--- |
| mediana | 3 | 1,8 | 214.905.483 tokens | `ceil(D / C_window)` |
| mediana | 12 | 7,2 | 859.621.932 tokens | `ceil(D / C_window)` |
| mediana | 40 | 24,0 | 2.865.406.440 tokens | `ceil(D / C_window)` |
| p90 | 3 | 1,8 | 827.441.503 tokens | `ceil(D / C_window)` |
| p90 | 12 | 7,2 | 3.309.766.013 tokens | `ceil(D / C_window)` |
| p90 | 40 | 24,0 | 11.032.553.376 tokens | `ceil(D / C_window)` |

A coluna da direita fica em aberto de propósito. É exatamente aí que método se
separa de tabela inventada: ele diz o que falta, em que unidade e como obter.

Duas leituras sobrevivem ao termo faltante, porque são razões. A primeira: **toda
a incerteza está em `c`, não em `N`.** `D` é um produto e `U_sim = N × c`, então
os dois são perfeitamente simétricos — dobrar `N` e dobrar `c` deslocam `D`
exatamente igual. É justamente essa simetria que importa: `N` você sabe de cor,
é contar cadeira, enquanto `c` é um palpite que erra 2× com facilidade — e 2× de
erro em `c` é 2× de erro na resposta. Medir concorrência compensa não porque o
termo pese mais, mas porque é o único que ainda está desconhecido. A segunda: o
**p90 é cerca de 3,85× a mediana** (827.441.503 ÷ 214.905.483, em qualquer
tamanho de time, já que `N` se cancela).

Para preencher `C_window`: espere a janela zerar, trabalhe uma jornada típica,
leia a fração `p` consumida na tela de uso do fornecedor e recorte o histórico
exatamente naquele período. `D_medido` é a linha `TOTAL GERAL token total do
periodo`:

```bash
python3 tools/measure_agent_usage.py --since 2026-09-12T21:00:00Z --until 2026-09-13T02:00:00Z
```

Na máquina medida acima essa janela de 5 h soma `433.749.323` tokens. Daí
`C_window ≈ D_medido / p`, em token total. É a **soma** do período que entra
aqui, não as medianas: mediana descreve uma requisição média, e remultiplicá-la
não devolve o mesmo número — por isso o script imprime as duas coisas. Vale para
*aquele* plano, *aquele* modelo e *aquele* nível de esforço.

## O que este sincronizador te mostra sobre isso

O gateway não sabe nada de requisição por minuto. O que ele guarda é **o registro
de que o teto foi atingido**, e esse registro é a única evidência que fecha a
conta.

O campo é `rateLimitedUntil`, dentro da coluna JSON `data` de
`providerConnections`. Ele é **um prazo, não uma bandeira**: guarda o instante em
que a janela do provedor reabre `[FONTE: src/nine_rtksync/models.py, ConnectionRecord.rate_limit_active]`. Ao
lado dele ficam as chaves `modelLock_*`, travas por **família de modelo, não pela
conta inteira** `[FONTE: src/nine_rtksync/normalizer.py, normalize_connection_data]`. Durante um
bloqueio medido, `ag/gemini-*` devolvia 503 enquanto `ag/claude-opus-4-6-thinking`
(3,8 s), `ag/claude-sonnet-4-6` (1,4 s) e `ag/gpt-oss-120b-medium` (0,8 s)
seguiam respondendo na mesma conta
`[FONTE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L834-L870 — lido em 25/12/2026]`.

**E a armadilha da tela.** O badge **Status** não responde à pergunta de
capacidade. `health_status` consulta `rate_limit_active` só no ramo de chave de
API; conexão OAuth é classificada pelo que resta de vida no token
`[FONTE: src/nine_rtksync/models.py, ConnectionRecord.health_status]`. Uma conta Antigravity com prazo de
rate limit 90 minutos à frente e uma trava de família reporta:

```
is_oauth          : True
rate_limit_active : True
health_status     : active
```

O badge diz **Active** e não está mentindo — a credencial está saudável. Ele
responde outra pergunta. A sondagem também não salva: para OAuth ela pergunta ao
`tokeninfo` do Google sobre o *token*
`[FONTE: src/nine_rtksync/credential_check.py, check_oauth_token]`, e o estado
`rate_limited` só existe para o 429 que uma sondagem de chave recebe
`[FONTE: src/nine_rtksync/credential_check.py, _classify]`. Conta sem cota tem token
vivo. Veja [Dashboard](Dashboard.md) para o que cada badge de fato significa.

**Onde a resposta está.** No banco, com a consulta validada contra um banco
sintético de mesmo esquema (12/09/2026):

```bash
sqlite3 -header -column ~/.9router/db/data.sqlite "
SELECT name AS account,
       provider,
       CASE WHEN json_extract(data,'\$.rateLimitedUntil') IS NULL THEN '-'
            ELSE datetime(json_extract(data,'\$.rateLimitedUntil')/1000,'unixepoch') END AS account_hold_until,
       (SELECT count(*) FROM json_each(providerConnections.data)
         WHERE key LIKE 'modelLock_%') AS family_locks
FROM providerConnections ORDER BY provider, name;"
```

```
account  provider     account_hold_until   family_locks
-------  -----------  -------------------  ------------
dev-a    antigravity  2026-09-13 01:05:27  1
dev-b    antigravity  -                    0
dev-c    antigravity  -                    2
```

`dev-a` está travada no nível da conta. `dev-c` não está travada: perdeu duas
famílias e continua servindo o resto. Ler isso como "duas contas fora" compra
licença que não faltava.

E no log: cada prazo vencido é limpo e anunciado numa nota que chega ao modal
**Logs** do agendador e ao log em arquivo
`[FONTE: src/nine_rtksync/daemon.py, SyncEngine._sync_all_locked]`. As duas notas saem literalmente do
normalizador `[FONTE: src/nine_rtksync/normalizer.py, normalize_connection_data]`, o prefixo
`[HEAL]` é o que o `log_msg` põe na frente delas
`[FONTE: src/nine_rtksync/daemon.py]`, e a data e o nível que vêm antes disso
são do formatador do handler, `"[%(asctime)s] [%(levelname)s] %(message)s"`
`[FONTE: src/nine_rtksync/logs.py, setup_logging]`. É esse texto exato que faz os `grep`
abaixo casarem. O arquivo é o `9rtksync.log`, com
retenção de 30 dias por padrão — `DEFAULT_RETENTION_DAYS = 30`, ajustável por
`LOG_RETENTION_DAYS` `[FONTE: src/nine_rtksync/logs.py]` — o que dá
a semana de histórico que a regra abaixo pede (veja [Logging](Logging.md); a stack de
exemplo aponta `LOG_DIR` para `/app/logs`):

```bash
grep -c "rateLimitedUntil lock successfully cleared" /app/logs/9rtksync.log
grep -o "modelLock_[a-z0-9.-]*" /app/logs/9rtksync.log | sort | uniq -c | sort -rn
```

Sem SQL, `9rtksync --status` imprime cada conexão com provedor, tipo, saúde e
validade restante, mais os combos e suas cascatas, e `/api/status` devolve
`healthStatus`, `expiresAtMs` e `remainingSeconds`
`[FONTE: src/nine_rtksync/web.py, DashboardHandler.serve_api_status]` — mas repare no que **não** vai
nesse payload: nem `rateLimitedUntil` nem `modelLock_*`. Para capacidade, use o
SQL ou o log.

**Regra de decisão:** conte travas por conta por dia durante uma semana. Conta
que trava todo dia está subdimensionada; conta que nunca trava é folga que
absorve mais gente. O resto é projeção.

## A alavanca mais barata

Como a trava é por família, uma cascata que **muda de família** compra capacidade
sem comprar licença. O sincronizador registra combos assim por padrão, visíveis
no painel em **Resilience combos** com a **Model cascade**
`[FONTE: src/nine_rtksync/combos.py, get_default_combos; os dois rótulos são combos.title e
table.cascade em src/nine_rtksync/locales/en.json]`:

```
claudegravity-fallback   ag/gemini-3.8-flash-high → ag/gemini-3.7-flash-high →
                         ag/gemini-3.6-flash-high → ag/claude-sonnet-4-6 →
                         ag/gpt-oss-120b-medium
```

Lida contra a medição acima, a leitura honesta incomoda: os **três primeiros
degraus caem juntos** — todos deram 503 no mesmo bloqueio — então quem compra
capacidade é o quarto e o quinto, os que saem da família Gemini. Cascata de cinco
modelos dentro de uma família é um modelo com passos a mais.

E a ilusão mais cara, medida e não argumentada: **cadastrar a mesma conta duas
vezes não dobra nada.** Duas entradas no gateway, um teto só
`[FONTE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L866-L870 — lido em 25/12/2026]`.
`L` conta **contas distintas com assinatura própria** — o mesmo número que a
licença já obrigava.

## Renovação não é cota

| | Validade da credencial | Cota |
| :--- | :--- | :--- |
| Duração | ~1 h — a renovação usa o `expires_in` do provedor, padrão 3599 s `[FONTE: src/nine_rtksync/providers/google.py, GoogleProvider.check_and_refresh]` | 5 h / semanal, publicado; 2 h por família é observação de log `[FONTE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L839 — lido em 25/12/2026]` |
| Sintoma | 401, desconexão "espontânea" | 429 / 503 |
| Campo | `expiresAt` | `rateLimitedUntil`, `modelLock_*` |
| Quem resolve | renovação automática — o que este serviço faz | esperar a janela, ou mais uma licença |
| Escala com o time? | **Não** | **Sim** |

O "desconecta sozinho depois de uma hora" que manda gente comprar conta nova é
formato de gravação, não falta de cota: um `expiresAt` num formato que o gateway
não lê desliga a renovação do próprio gateway, e o normalizador o regrava como
texto ISO 8601 a cada varredura `[FONTE: src/nine_rtksync/normalizer.py, normalize_connection_data]`.
Nenhum dos dois relógios entra na fórmula — mas só um deles se resolve com
dinheiro.

## Onde este gateway difere

Aqui o que se multiplexa é **conta de assinatura**, e "licença" quer dizer uma
assinatura com um titular; o teto vive dentro da conta do fornecedor, invisível,
com granularidade por conta **e por família**; a unidade de `D` é token total; e
cresce comprando conta, com titular novo. Num proxy LiteLLM a pergunta muda de
forma: lá se repartem chaves virtuais sobre uma credencial de API que já é sua e
o teto é declarado em **três** níveis, com a regra `chave ≤ time ≤ padrão da
plataforma`, conferível campo a campo — que é exatamente o assunto do irmão,
porque o LiteLLM aceita uma chave declarando mais que o time dela e depois impõe
o número menor em silêncio
`[FONTE: https://github.com/pathbit/LiteLlmRTKSync/blob/main/docs/wiki/Rate-Limit-Coherence.md — lido em 2026-09-13]`. E `C_window` nem
chega a existir daquele lado: o que a API publica é teto **por minuto**
(RPM / ITPM / OTPM por tier), não capacidade de janela
`[FONTE: https://platform.claude.com/docs/en/api/rate-limits — lido em 12/09/2026]`.
Não carregue número de uma coluna para a outra. O irmão
[OmniRTKSync](https://github.com/pathbit/OmniRTKSync) dimensiona igual a esta
coluna: mesma forma, mesmo `[A MEDIR]`, formato de expiração diferente.

## Uma restrição que não é de capacidade

Várias sessões numa conta não incomodam. O que chama atenção é o inverso: várias
**contas** saindo pelo mesmo endereço, que é a forma natural de um gateway com a
conta de todo mundo cadastrada. Crescer o time cai direto nisso — leia
[Egress and Multi-Session](Egress-And-Multi-Session-pt-BR.md) antes da décima conta, e
note a armadilha: pool inativo, ou sem endereço, não gera erro; a conexão cai em
silêncio para o endereço do host.

## Reproduzindo

```bash
python3 tools/measure_agent_usage.py     # o lado da demanda, na sua máquina
python3 tools/sizing.py                  # as tabelas (ele imprime C_window como C_janela)
9rtksync --status                        # estado corrente de cada conta
```

Para reproduzir o bloco publicado acima em vez de medir o seu, acrescente o
recorte com que ele foi tirado — sem isso o histórico, que cresce, devolve um
número maior a cada dia:

```bash
python3 tools/measure_agent_usage.py --until 2026-09-13T02:00:00Z
```

Número sem script reproduzível vira, com o tempo, número inventado. É por isso
que os dois scripts estão versionados neste repositório, ao lado desta página —
`tools/measure_agent_usage.py` e `tools/sizing.py` — e por isso que o bloco
medido acima carrega o recorte `--until` exato com que foi produzido.
