# Licenciamento e capacidade: quantas assinaturas para quantas pessoas

[English](Licensing-And-Capacity.md) | Português (Brasil) | [Español](Licensing-And-Capacity-es.md)

"Somos doze devs — quantas assinaturas Max eu compro?" é a primeira pergunta que
qualquer um faz depois que o gateway sobe, e é a que esta wiki não consegue fechar
com uma tabela. Não porque ninguém fez a conta: porque **nenhuma assinatura de
consumo publica a capacidade absoluta dela**. A Anthropic publica um
multiplicador e uma janela; a OpenAI publica faixas e em seguida diz que não são
fixas; o Google remete a um painel. Um único número do quadro inteiro vem
carimbado com valor absoluto, e vem carimbado *por usuário*.

Então esta página dá três coisas no lugar de uma tabela de licenças: a fórmula, o
lado da demanda resolvido com números que foram de fato medidos, e o comando que
encontra o termo que falta no seu ambiente. E começa pela parte que não precisa de
medição nenhuma.

---

## A parte que não depende de medir nada

Para Claude Pro/Max, `L = N`. Doze devs, doze assinaturas, cada uma comprada e
autenticada pelo próprio titular. Isso não é um achado de capacidade — é o texto
da licença
`[FONTE: https://code.claude.com/docs/en/legal-and-compliance — lido em 12/09/2026]`:

> "Advertised usage limits for Pro and Max plans assume **ordinary, individual
> usage** of Claude Code and the Agent SDK."

> "**OAuth authentication is intended exclusively for purchasers** of Claude
> Free, Pro, Max, Team, and Enterprise subscription plans (…)"

> "**Customers may not pay for, resell, or intermediate Claude usage on their end
> users' behalf.** Each end user must authenticate with their own Anthropic API
> key, Claude subscription plan credentials, or 3P inference provider
> credential."

Um gateway não reduz esse número, e este aqui não tenta. O que ele faz é manter
vivas, legíveis e observáveis contas que **já são individuais**: renova tokens
antes que morram, conserta formatos de credencial que o gateway não consegue
interpretar, limpa travas que já venceram e mostra qual conta está de fato
bloqueada. É aí que ele se paga — não em comprar menos assentos.

Para o Google AI Pro / Antigravity e para os planos da OpenAI, os termos
equivalentes **não foram lidos aqui**: `[A VERIFICAR: ler os termos de assinatura
de cada fornecedor e citar URL + data, como foi feito com a Anthropic acima]`. Não
presuma simetria entre os fornecedores.

---

## O que é publicado, e onde está o buraco

| Provedor | O que é publicado | Número absoluto? |
| :--- | :--- | :--- |
| Anthropic Pro/Max | "Your session-based usage limit will reset every five hours." · "Max 5x provides five times more usage per session than the Pro plan." · "Max plans also have a weekly usage limit that applies across all models." | **Não** — um multiplicador relativo e uma janela. |
| OpenAI Codex | Estimativas de mensagens "per five-hour period", em faixas por plano (Plus 10–100 / 25–200 / 250–2.000 conforme o modelo) | **Não** — "These estimates are not fixed message limits; check your usage dashboard for current limits and reset times." |
| Google Gemini API | "Rate limits depend on a variety of factors (such as your usage tier) and can be viewed in Google AI Studio." | **Não** — remete ao painel. |
| Google Gemini Code Assist | Standard: **1.500** requisições **por usuário por dia** · Enterprise: **2.000** requisições **por usuário por dia** · **2** requisições por segundo **por usuário** | **Sim — e por usuário.** |

`[FONTE: https://support.claude.com/en/articles/11049741-what-is-the-max-plan — lido em 12/09/2026]`
`[FONTE: https://learn.chatgpt.com/docs/pricing — lido em 12/09/2026]`
`[FONTE: https://ai.google.dev/gemini-api/docs/rate-limits — lido em 12/09/2026]`
`[FONTE: https://docs.cloud.google.com/gemini/docs/quotas — lido em 12/09/2026]`

A última linha é a instrutiva. No momento em que um provedor publica um número
duro, ele chega fatiado *por usuário*. Não existe um pote de 1.500 requisições que
doze devs dividem; existem doze potes de 1.500. Isso não é detalhe de redação — é
a forma da resposta, e é a mesma forma que o texto da licença impõe acima.

Então um termo fica vazio de propósito:

`[A MEDIR]` **`C_window` — a capacidade de uma assinatura dentro da janela de
reset.** Ninguém publica. O procedimento para obtê-la está abaixo; enquanto você
não o executar, qualquer tabela do tipo "1 licença = 4 devs" é invenção.

---

## A fórmula

| Símbolo | Significado | De onde vem |
| :--- | :--- | :--- |
| `N` | devs no time | contagem de pessoas |
| `c` | fator de concorrência, 0–1 | `[A MEDIR]` — a fração de `N` pedindo no mesmo instante |
| `U_sim` | sessões ativas simultâneas | `U_sim = N × c` |
| `R_h` | requisições por hora por sessão ativa | medido — abaixo |
| `T_tot` | tokens de entrada **totais** por requisição (leituras de cache inclusas) | medido — abaixo |
| `T_out` | tokens de saída por requisição | medido — abaixo |
| `W_h` | janela de reset da cota, em horas | 5 h publicadas pela Anthropic `[FONTE: artigo 11049741 de support.claude.com — lido em 12/09/2026]`; as 2 h vistas no Antigravity são uma **observação de log**, não uma janela publicada `[FONTE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L839 — lido em 25/12/2026]` |
| `F` | folga | uma decisão operacional; 0,30 nos exemplos abaixo |
| `C_window` | capacidade de **uma** assinatura dentro de `W_h` | `[A MEDIR]` |

```
U_sim = N × c
D     = U_sim × R_h × (T_tot + T_out) × W_h × (1 + F)
L     = ceil( D / C_window )
```

**A unidade de `D` e a unidade de `C_window` têm de ser a mesma.** Neste gateway o
caminho é uma assinatura, e o medidor de uma assinatura não publica o que conta —
então os dois lados ficam em tokens **totais**, leituras de cache inclusas. A
regra "só a entrada não cacheada conta para o ITPM" é da página de rate limits
**da API**, não do medidor de um Pro/Max, e não é uma diferença de
arredondamento: no histórico medido abaixo, a mediana da entrada total é **22,6×**
a mediana da entrada que contaria para o ITPM (88.442 ÷ 3.914 — uma razão entre
duas medianas, boa para a ordem de grandeza e não para contabilidade). Importar
essa regra para cá dimensionaria o time por um vigésimo da demanda dele, que é o
erro silencioso mais provável do método inteiro. Se o seu time usa chaves de API
em vez de assinaturas, isso é a página do gateway irmão, não esta — veja
[Onde este gateway difere](#onde-este-gateway-difere).

---

## O lado da demanda, medido

Isto é um **instantâneo de uma máquina, congelado num instante** — não uma
constante. O histórico em `~/.claude/projects` cresce a cada sessão, então uma
execução sem recorte dá uma resposta diferente a cada dia. O recorte é o que torna
o bloco abaixo reproduzível em vez de apenas plausível:

```bash
python3 tools/measure_agent_usage.py --until 2026-09-13T02:00:00Z
```

`[FONTE: o comando acima, executado em 12/09/2026 na máquina do autor — o
recorte 2026-09-13T02:00:00Z é 23:00 no horário local, UTC−3. Ele
reproduz bit a bit naquela máquina enquanto o Claude Code guardar os arquivos de
sessão daquele período; na sua ele vai imprimir os seus números, não estes.]`

```
window start (--since)                      : none (from the beginning)
window end (--until)                        : 2026-09-13T02:00:00Z
sessions analyzed                           : 131
assistant lines with usage (before dedup)   : 17382
unique turns (dedup by message.id)          : 7332
inflation from counting lines, not ids      : 2.37x
T_in  input counted for ITPM     median     : 3914
T_in  input counted for ITPM     p90        : 7668
T_out output                     median     : 723
T_out output                     p90        : 1351
T_cache cache read               median     : 83463
T_tot total input (counted+cache) median    : 88442
T_tot total input (counted+cache) p90       : 205437
R_h   requests per active hour   median     : 206
R_h   requests per active hour   p90        : 342
cache read share of total                   : 98.2%
total input / counted input ratio           : 22.6x
peak concurrent sessions                    : 13

GRAND TOTAL total input (counted+cache)     : 1967956629
GRAND TOTAL output                          : 5817008
GRAND TOTAL total tokens in the period      : 1973773637
```

Três ressalvas que precisam viajar com esses números:

1. **Deduplicar não é opcional.** Uma resposta da API é gravada em várias linhas
   `type: "assistant"` — o texto e cada bloco de ferramenta — repetindo o mesmo
   `message.id` e o mesmo objeto de uso. Sobre a população acima — as linhas que
   passam em todos os filtros que o script aplica (`type: "assistant"`, um objeto
   `usage` com contagem de tokens positiva, um timestamp legível, dentro do
   recorte) — contar linhas em vez de ids infla a contagem em **2,37×**: 17.382
   linhas viram 7.332 turnos. Esse fator é impresso pelo próprio script, na linha
   `inflation`, então não é uma afirmação que você precise aceitar de boa fé.
   Qualquer número de consumo tirado do histórico do Claude Code sem essa
   deduplicação está errado por um fator de cerca de dois.
2. **`R_h ≈ 206 req/h` é uma sessão de agente**, mais ou menos uma requisição a
   cada 17 s — não uma pessoa digitando. A máquina medida roda orquestração com
   subagentes, e é também por isso que "13 sessões simultâneas" é o paralelismo de
   um operador, não a concorrência de um time.
3. São os números **desta** máquina, e o ponto de publicá-los é a ordem de
   grandeza e o método, não os dígitos. Rode o script na sua:
   `python3 tools/measure_agent_usage.py` (sem recorte: o seu histórico inteiro).
   Ele lê só os campos numéricos de `usage`, o `message.id` e o timestamp —
   nenhum conteúdo de conversa é lido, agregado ou impresso.

---

## Tabela de dimensionamento

`W_h = 5 h`, em tokens **totais**, a partir do perfil medido acima.

`c = 0,6` e folga `F = 0,30` são **escolhidos, não medidos** — não há medição de
concorrência em lugar nenhum desta página, e `c` continua marcado como `[A MEDIR]`
na tabela de símbolos. São padrões escolhidos dentro de `tools/sizing.py` para que
a fórmula tenha o que resolver; o script é onde eles foram *escolhidos*, não uma
evidência a favor deles. Varie os dois lá e meça os seus.
`[FONTE: tools/sizing.py, executado em 12/09/2026 — ele calcula D a partir do
perfil medido; c e F são constantes fixas dele mesmo]`

| Perfil | Devs | `U_sim` | Demanda `D` dentro da janela de 5 h | Licenças |
| :--- | ---: | ---: | ---: | :--- |
| mediana | 3 | 1,8 | 214.905.483 tokens | `ceil(D / C_window)` |
| mediana | 12 | 7,2 | 859.621.932 tokens | `ceil(D / C_window)` |
| mediana | 40 | 24,0 | 2.865.406.440 tokens | `ceil(D / C_window)` |
| p90 | 3 | 1,8 | 827.441.503 tokens | `ceil(D / C_window)` |
| p90 | 12 | 7,2 | 3.309.766.013 tokens | `ceil(D / C_window)` |
| p90 | 40 | 24,0 | 11.032.553.376 tokens | `ceil(D / C_window)` |

A coluna da direita fica em aberto de propósito. É exatamente aí que um método se
separa de uma tabela inventada: ele diz o que falta, em que unidade e como obter.

Duas leituras sobrevivem ao termo faltante, porque são razões:

- **Toda a incerteza está em `c`, não em `N`.** `D` é um produto, e
  `U_sim = N × c`, então os dois são perfeitamente simétricos: dobrar `N` e dobrar
  `c` movem `D` exatamente na mesma quantidade. É essa simetria que importa. O `N`
  você sabe exatamente — é contar cadeiras — enquanto o `c` é um palpite que erra
  em 2× com facilidade, e um erro de 2× em `c` é um erro de 2× na resposta. Medir
  concorrência é onde o esforço compensa, não porque o termo seja mais forte, mas
  porque é o único ainda desconhecido.
- **O perfil p90 é cerca de 3,85× a mediana** (827.441.503 ÷ 214.905.483 em
  qualquer tamanho de time, já que `N` se cancela). Dimensionar pela mediana e
  descobrir o p90 em produção é o jeito mais comum de isso dar errado.

### Como preencher `C_window`

O único lugar onde a capacidade de uma assinatura é visível é a tela de uso da
própria conta no provedor, que mostra as barras de progresso das janelas de 5 h e
semanal `[FONTE: https://support.claude.com/en/articles/11049741-what-is-the-max-plan — lido em 12/09/2026]`.

1. Espere a janela zerar e anote o horário.
2. Trabalhe um turno típico dentro da janela.
3. Leia a fração `p` consumida na barra e recorte o histórico exatamente naquele
   período. `D_measured` é a linha `GRAND TOTAL total tokens in the period`:

   ```bash
   python3 tools/measure_agent_usage.py --since 2026-09-12T21:00:00Z --until 2026-09-13T02:00:00Z
   ```

   Na máquina medida acima, essa janela de 5 h soma `433,749,323` tokens.
4. `C_window ≈ D_measured / p`, em tokens totais.

Repare que o passo 3 precisa da **soma** da janela, não das medianas — as
medianas acima descrevem uma requisição média, e multiplicá-las de volta não dá o
mesmo número. É por isso que o script imprime as duas coisas.

Isso é uma medição com procedimento declarado, não um palpite — e vale para
*aquele* plano, *aquele* modelo e *aquele* nível de esforço, porque a própria
página do provedor diz que os quatro fatores mexem no resultado.

---

## O que este sincronizador mostra sobre isso

É aqui que a página deixa de ser aritmética. O gateway não sabe nada de
requisições por minuto nem de tokens por mês; o que ele registra é **o fato de um
teto ter sido atingido**, e esse registro é a única evidência que fecha o ciclo.

### O único campo que responde à pergunta de capacidade

`rateLimitedUntil`, dentro da coluna JSON `data` de `providerConnections`. Ele é
**um prazo, não uma flag** — guarda o instante em que a janela do provedor reabre
`[FONTE: src/nine_rtksync/models.py, ConnectionRecord.rate_limit_active]`. Ao lado dele ficam as chaves
`modelLock_*`: travas restritas a **uma família de modelos, não à conta inteira**
`[FONTE: src/nine_rtksync/normalizer.py, normalize_connection_data]`.

Essa distinção é toda a história da capacidade neste gateway. Raramente uma conta
está "fora"; uma família é que está. Medido durante um bloqueio, modelo a modelo:
as entradas `ag/gemini-*` respondiam 503 enquanto `ag/claude-opus-4-6-thinking`
(3,8 s), `ag/claude-sonnet-4-6` (1,4 s) e `ag/gpt-oss-120b-medium` (0,8 s)
seguiam respondendo na mesma conta
`[FONTE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L834-L870 — lido em 25/12/2026]`.

### E a armadilha na tela

O selo **Status** não responde à pergunta de capacidade, e vale dizer isso com
todas as letras em vez de deixar alguém descobrir numa queda. O `health_status`
consulta `rate_limit_active` só no ramo de chave de API; uma conexão OAuth é
classificada pelo tempo de vida que resta no token
`[FONTE: src/nine_rtksync/models.py, ConnectionRecord.health_status]`. Então uma conta Antigravity
com um prazo de rate limit 90 minutos à frente, mais uma trava de família,
informa:

```
is_oauth          : True
rate_limit_active : True
health_status     : active
```

O selo diz **Ativo**, e não está mentindo: a credencial está saudável. Ele
responde outra pergunta. A sondagem ao vivo também não salva — para uma conexão
OAuth, a sondagem pergunta ao `tokeninfo` do Google sobre o *token*
`[FONTE: src/nine_rtksync/credential_check.py, check_oauth_token]`, e o estado
`rate_limited` só existe para o HTTP 429 que uma sondagem de chave de API pode
receber `[FONTE: src/nine_rtksync/credential_check.py, _classify]`. Uma conta sem
cota tem um token perfeitamente vivo.

Veja em [Painel](Dashboard-pt-BR.md) o que cada selo de fato significa.

### Onde a resposta está de fato

**1. O banco.** Validado contra um banco sintético com o esquema real
`[FONTE: src/nine_rtksync/gateway.py, get_all_connections — as colunas de providerConnections]`,
executado em 12/09/2026:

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

`dev-a` está travada no nível da conta. `dev-c` não está travada — só perdeu duas
famílias de modelos e continua atendendo todo o resto. Ler isso como "duas contas
fora" compraria uma licença que nunca foi necessária.

**2. O log do agendador.** Toda vez que um prazo vence, a varredura o limpa e diz
isso numa nota que chega tanto ao modal **Logs** no cartão do agendador quanto ao
log persistente em arquivo `[FONTE: src/nine_rtksync/daemon.py, SyncEngine._sync_all_locked]`. As duas
notas saem literalmente do normalizador
`[FONTE: src/nine_rtksync/normalizer.py, normalize_connection_data]`, o prefixo `[HEAL]` é o que
o `log_msg` põe na frente delas `[FONTE: src/nine_rtksync/daemon.py]`, e o
timestamp e o nível antes disso vêm do formatador do handler,
`"[%(asctime)s] [%(levelname)s] %(message)s"`
`[FONTE: src/nine_rtksync/logs.py, setup_logging]`. É esse texto exato que faz os
greps abaixo casarem:

```
[2026-09-12 18:04:11] [INFO] [HEAL] [antigravity · dev-a] Expired rateLimitedUntil lock successfully cleared
[2026-09-12 18:04:11] [INFO] [HEAL] [antigravity · dev-a] Temporary model lock modelLock_gemini-3.8-flash-high expired and removed
```

O que transforma o log em arquivo no contador que mais ninguém guarda. O arquivo é
o `9rtksync.log` e a retenção é de 30 dias por padrão —
`DEFAULT_RETENTION_DAYS = 30`, ajustável por `LOG_RETENTION_DAYS`
`[FONTE: src/nine_rtksync/logs.py]` — então a semana de histórico que a regra
abaixo precisa está sempre lá (veja [Logs](Logging-pt-BR.md); a stack que
acompanha o repositório aponta `LOG_DIR` para `/app/logs`):

```bash
grep -c "rateLimitedUntil lock successfully cleared" /app/logs/9rtksync.log
grep -o "modelLock_[a-z0-9.-]*" /app/logs/9rtksync.log | sort | uniq -c | sort -rn
```

**3. O estado, sem SQL.** `9rtksync --status` imprime cada conexão com provedor,
tipo, saúde e validade restante, mais os combos registrados e as cascatas deles, e
`/api/status` devolve o estado em JSON — com `healthStatus`, `expiresAtMs` e
`remainingSeconds` por conexão
`[FONTE: src/nine_rtksync/web.py, DashboardHandler.serve_api_status]`. Repare no que **não** está
nesse corpo: nem `rateLimitedUntil` nem `modelLock_*` são exportados. Para a
pergunta de capacidade, use o SQL acima ou o log.

**A regra de decisão.** Conte travas por conta por dia durante uma semana. Uma
conta que trava todo dia está subdimensionada; uma conta que nunca trava é folga
que absorve mais uma pessoa. Essa é a única evidência que fecha o
dimensionamento; tudo antes dela é projeção.

---

## A alavanca mais barata: uma cascata que atravessa famílias

Como uma trava vale para uma família de modelos, uma cascata de fallback que
**muda de família** compra capacidade sem comprar licença. O sincronizador
registra dois combos assim por padrão, visíveis no painel em **Combos de
resiliência**, com a **Cascata de modelos** deles
`[FONTE: src/nine_rtksync/combos.py, get_default_combos; os dois rótulos são combos.title e
table.cascade em src/nine_rtksync/locales/en.json]`:

```
claudegravity-fallback   ag/gemini-3.8-flash-high → ag/gemini-3.7-flash-high →
                         ag/gemini-3.6-flash-high → ag/claude-sonnet-4-6 →
                         ag/gpt-oss-120b-medium
```

Leia essa cascata contra a medição acima e a leitura honesta incomoda: os **três
primeiros degraus caem juntos** — todos deram 503 durante o mesmo bloqueio — então
a capacidade é comprada pelos degraus quatro e cinco, os que saem da família
Gemini. Uma cascata de cinco modelos dentro de uma família é um modelo com passos
a mais.

E a ilusão que custa mais dinheiro, medida e não argumentada: **cadastrar a mesma
conta duas vezes não dobra nada.** Duas entradas no gateway, um teto só
`[FONTE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L866-L870 — lido em 25/12/2026]`.
`L` conta **contas distintas com assinatura própria**, que é o mesmo número que o
texto da licença já impunha.

---

## Renovação não é cota

São dois relógios diferentes, e confundi-los produz o diagnóstico errado — a
compra errada, neste caso.

| | Validade da credencial | Cota |
| :--- | :--- | :--- |
| Duração | ~1 h — a renovação usa o `expires_in` do provedor, padrão 3599 s `[FONTE: src/nine_rtksync/providers/google.py, GoogleProvider.check_and_refresh]` | 5 h / semanal, publicado; 2 h por família é uma observação de log `[FONTE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L839 — lido em 25/12/2026]` |
| Sintoma | 401, desconexão "espontânea" | 429 / 503 |
| Campo | `expiresAt` | `rateLimitedUntil`, `modelLock_*` |
| Quem resolve | renovação automática — o que este serviço faz | esperar a janela, ou mais uma licença |
| Escala com o time? | **Não** | **Sim** |

O "desloga sozinho depois de uma hora" que manda gente comprar mais contas é um
formato de gravação, não uma cota que falta: um `expiresAt` num formato que o
gateway não consegue ler interrompe a renovação do próprio gateway, e o
normalizador o reescreve como texto ISO 8601 a cada varredura
`[FONTE: src/nine_rtksync/normalizer.py, normalize_connection_data]`. Nenhum dos dois relógios
entra na fórmula, mas só um deles se resolve com dinheiro.

---

## Onde este gateway difere

| | 9Router (este repositório) | Um proxy LiteLLM |
| :--- | :--- | :--- |
| O que é multiplexado | contas de assinatura via OAuth | chaves virtuais sobre uma credencial de API que já é sua |
| O que "licença" quer dizer | uma assinatura, um titular | nada — quer dizer tier e orçamento |
| Onde o teto vive | dentro da conta do provedor, invisível | declarado em três níveis, verificável |
| `C_window` | `[A MEDIR]` — não publicado | a pergunta não se coloca: a API publica um teto **por minuto** (RPM / ITPM / OTPM por tier), não uma capacidade de janela `[FONTE: https://platform.claude.com/docs/en/api/rate-limits — lido em 12/09/2026]` |
| Granularidade | por conta **e por família de modelos** | por chave / time / padrão da plataforma |
| Unidade de `D` | tokens totais | tokens de entrada não cacheados |
| Como cresce | comprar uma conta, com um titular novo | subir de tier, redistribuir orçamento |
| Sinal de saturação | `rateLimitedUntil`, `modelLock_*` no SQLite | 429 mais o log de gasto do próprio proxy |

O irmão [OmniRTKSync](https://github.com/pathbit/OmniRTKSync) dimensiona
exatamente como esta coluna — mesma forma, mesmo `[A MEDIR]`, formato de gravação
diferente para a validade. O irmão voltado ao LiteLLM é aquele em que a pergunta
muda de forma por inteiro: lá o teto é declarado em **três** níveis e a regra é
`key ≤ team ≤ platform default`, verificável campo a campo — que é exatamente o
assunto do irmão, porque o LiteLLM aceita uma chave que declara mais que o time
dela e depois aplica em silêncio o número menor
`[FONTE: https://github.com/pathbit/LiteLlmRTKSync/blob/main/docs/wiki/Rate-Limit-Coherence.md — lido em 13/09/2026]`. Não leve um
número de uma coluna para a outra.

---

## Mais uma restrição que não é de capacidade

Várias sessões numa conta não chamam atenção. O que chama é o inverso — várias
**contas** saindo por um endereço só, que é a forma natural de um gateway com a
conta de todo mundo cadastrada. Aumentar o time cai direto nisso, então leia
[Saída de rede e várias sessões](Egress-And-Multi-Session-pt-BR.md) antes de
cadastrar a décima conta, e repare na armadilha: um pool inativo, ou sem
endereço, não gera erro nenhum — a conexão cai em silêncio para o endereço do
host.

---

## Reproduzir tudo desta página

```bash
python3 tools/measure_agent_usage.py     # o lado da demanda, na sua máquina
python3 tools/sizing.py                  # as tabelas
9rtksync --status                        # estado atual de cada conta
```

Para reproduzir o bloco exato publicado acima em vez de medir o seu, acrescente o
recorte com que ele foi tirado — sem isso o histórico, que cresce, dá um número
maior a cada dia:

```bash
python3 tools/measure_agent_usage.py --until 2026-09-13T02:00:00Z
```

Números sem um script reproduzível viram, com o tempo, números inventados. É por
isso que os dois scripts estão versionados neste repositório, ao lado desta página
— `tools/measure_agent_usage.py` e `tools/sizing.py` — e é por isso que o bloco
medido acima carrega o recorte `--until` exato com que foi produzido.
