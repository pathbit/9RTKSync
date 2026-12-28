# Licensing and capacity: how many subscriptions for how many developers

English | [Português (Brasil)](Licensing-And-Capacity-pt-BR.md) | [Español](Licensing-And-Capacity-es.md)

"We are twelve developers — how many Max subscriptions do I buy?" is the first
question anyone asks after the gateway is up, and it is the one this wiki cannot
close with a table. Not because nobody did the arithmetic: because **no consumer
subscription publishes its absolute capacity**. Anthropic publishes a multiplier
and a window; OpenAI publishes ranges and then says they are not fixed; Google
points at a dashboard. One number in the whole landscape comes stamped with an
absolute value, and it is stamped *per user*.

So this page gives three things instead of a table of licences: the formula, the
demand side solved with numbers that were actually measured, and the command that
finds the missing term in your environment. And it starts with the part that
needs no measurement at all.

---

## The part that needs no measuring

For Claude Pro/Max, `L = N`. Twelve developers, twelve subscriptions, each one
bought and authenticated by its own holder. That is not a capacity finding — it
is the licence text
`[SOURCE: https://code.claude.com/docs/en/legal-and-compliance — read on 2026-09-12]`:

> "Advertised usage limits for Pro and Max plans assume **ordinary, individual
> usage** of Claude Code and the Agent SDK."

> "**OAuth authentication is intended exclusively for purchasers** of Claude
> Free, Pro, Max, Team, and Enterprise subscription plans (…)"

> "**Customers may not pay for, resell, or intermediate Claude usage on their end
> users' behalf.** Each end user must authenticate with their own Anthropic API
> key, Claude subscription plan credentials, or 3P inference provider
> credential."

A gateway does not reduce that number, and this one does not try to. What it
does is keep accounts that **are already individual** alive, readable and
observable: renewing tokens before they die, healing credential formats the
gateway cannot parse, clearing locks that have already expired, and showing which
account is actually blocked. That is where it pays for itself — not in buying
fewer seats.

For Google AI Pro / Antigravity and for OpenAI plans the equivalent terms
**were not read here**: `[TO VERIFY: read each provider's subscription terms and
cite URL + date, as was done for Anthropic above]`. Do not assume symmetry
between providers.

---

## What is published, and what is a hole

| Provider | What is published | Absolute number? |
| :--- | :--- | :--- |
| Anthropic Pro/Max | "Your session-based usage limit will reset every five hours." · "Max 5x provides five times more usage per session than the Pro plan." · "Max plans also have a weekly usage limit that applies across all models." | **No** — a relative multiplier and a window. |
| OpenAI Codex | Message estimates "per five-hour period", as plan ranges (Plus 10–100 / 25–200 / 250–2,000 depending on the model) | **No** — "These estimates are not fixed message limits; check your usage dashboard for current limits and reset times." |
| Google Gemini API | "Rate limits depend on a variety of factors (such as your usage tier) and can be viewed in Google AI Studio." | **No** — it defers to the dashboard. |
| Google Gemini Code Assist | Standard: **1,500** requests **per user per day** · Enterprise: **2,000** requests **per user per day** · **2** requests per second **per user** | **Yes — and per user.** |

`[SOURCE: https://support.claude.com/en/articles/11049741-what-is-the-max-plan — read on 2026-09-12]`
`[SOURCE: https://learn.chatgpt.com/docs/pricing — read on 2026-09-12]`
`[SOURCE: https://ai.google.dev/gemini-api/docs/rate-limits — read on 2026-09-12]`
`[SOURCE: https://docs.cloud.google.com/gemini/docs/quotas — read on 2026-09-12]`

The last row is the instructive one. The moment a provider does publish a hard
number, it arrives carved *per user*. There is no pot of 1,500 requests that
twelve developers share; there are twelve pots of 1,500. That is not a detail of
wording — it is the shape of the answer, and it is the same shape the licence
text imposes above.

So one term stays empty on purpose:

`[TO MEASURE]` **`C_window` — the capacity of one subscription inside its reset
window.** Nobody publishes it. The procedure to obtain it is below; until you
run it, any table of the form "1 licence = 4 devs" is invention.

---

## The formula

| Symbol | Meaning | Where it comes from |
| :--- | :--- | :--- |
| `N` | developers on the team | headcount |
| `c` | concurrency factor, 0–1 | `[TO MEASURE]` — the fraction of `N` requesting at the same moment |
| `U_sim` | simultaneous active sessions | `U_sim = N × c` |
| `R_h` | requests per hour per active session | measured — below |
| `T_tot` | **total** input tokens per request (cache reads included) | measured — below |
| `T_out` | output tokens per request | measured — below |
| `W_h` | quota reset window, in hours | 5 h published for Anthropic `[SOURCE: support.claude.com article 11049741 — read on 2026-09-12]`; the 2 h seen on Antigravity is a **log observation**, not a published window `[SOURCE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L839 — read on 2026-12-25]` |
| `F` | slack | an operating decision; 0.30 in the examples below |
| `C_window` | capacity of **one** subscription inside `W_h` | `[TO MEASURE]` |

```
U_sim = N × c
D     = U_sim × R_h × (T_tot + T_out) × W_h × (1 + F)
L     = ceil( D / C_window )
```

**The unit of `D` and the unit of `C_window` must be the same.** On this gateway
the path is a subscription, and a subscription's meter does not publish what it
counts — so both sides are kept in **total** tokens, cache reads included. The
"only uncached input counts toward ITPM" rule belongs to the **API** rate-limit
page, not to a Pro/Max meter, and it is not a rounding difference: on the history
measured below the total input median is **22.6×** the median of the input that
would count for ITPM (88,442 ÷ 3,914 — a ratio between two medians, good for the
order of magnitude and not for accounting). Importing that rule here would size
the team at a twentieth of its demand, which is the most likely silent error in
the whole method. If your team is on API keys instead of
subscriptions, that is the sibling gateway's page, not this one — see
[Where this gateway differs](#where-this-gateway-differs).

---

## The demand side, measured

This is a **snapshot of one machine, frozen at an instant** — not a constant.
The history under `~/.claude/projects` grows with every session, so a run
without a cutoff gives a different answer every day. The cutoff is what makes
the block below reproducible rather than merely plausible:

```bash
python3 tools/measure_agent_usage.py --until 2026-09-13T02:00:00Z
```

`[SOURCE: the command above, run on 2026-09-12 on the author's machine — the
cutoff 2026-09-13T02:00:00Z is 23:00 local time, UTC−3. It
reproduces bit for bit on that machine for as long as Claude Code keeps the
session files of that period; on yours it will print your numbers, not these.]`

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

Three caveats that have to travel with those numbers:

1. **Deduplication is not optional.** One API response is written to several
   `type: "assistant"` lines — the text and each tool block — repeating the same
   `message.id` and the same usage object. Over the population above — the lines
   that pass every filter the script applies (`type: "assistant"`, a `usage`
   object with a positive token count, a parsable timestamp, inside the cutoff) —
   counting lines instead of ids inflates the count by **2.37×**: 17,382 lines
   collapse to 7,332 turns. That factor is printed by the script itself, on the
   `inflation` line, so it is not a claim you have to take on faith. Any
   consumption figure derived from Claude Code history without that dedup is
   wrong by roughly a factor of two.
2. **`R_h ≈ 206 req/h` is an agent session**, roughly one request every 17 s —
   not a person typing. The machine measured runs orchestration with subagents,
   which is also why "13 simultaneous sessions" is one operator's parallelism and
   not a team's concurrency.
3. These are **this** machine's numbers, and the point of publishing them is the
   order of magnitude and the method, not the digits. Run the script on yours:
   `python3 tools/measure_agent_usage.py` (no cutoff: your whole history). It
   reads only the numeric fields of `usage`, the `message.id` and the timestamp —
   no conversation content is read, aggregated or printed.

---

## Sizing table

`W_h = 5 h`, in **total** tokens, from the measured profile above.

`c = 0.6` and slack `F = 0.30` are **chosen, not measured** — there is no
measurement of concurrency anywhere on this page, and `c` is still marked
`[TO MEASURE]` in the table of symbols. They are defaults picked inside
`tools/sizing.py` so the formula has something to resolve; the script is the
place where they were *chosen*, not evidence for them. Vary them there and
measure your own.
`[SOURCE: tools/sizing.py, run on 2026-09-12 — it computes D from the
measured profile; c and F are its own hardcoded constants]`

| Profile | Developers | `U_sim` | Demand `D` inside the 5 h window | Licences |
| :--- | ---: | ---: | ---: | :--- |
| median | 3 | 1.8 | 214,905,483 tokens | `ceil(D / C_window)` |
| median | 12 | 7.2 | 859,621,932 tokens | `ceil(D / C_window)` |
| median | 40 | 24.0 | 2,865,406,440 tokens | `ceil(D / C_window)` |
| p90 | 3 | 1.8 | 827,441,503 tokens | `ceil(D / C_window)` |
| p90 | 12 | 7.2 | 3,309,766,013 tokens | `ceil(D / C_window)` |
| p90 | 40 | 24.0 | 11,032,553,376 tokens | `ceil(D / C_window)` |

The right-hand column is deliberately unresolved. This is exactly where a method
differs from an invented table: it names what is missing, in which unit, and how
to get it.

Two readings that survive the missing term, because they are ratios:

- **All the uncertainty lives in `c`, not in `N`.** `D` is a product, and
  `U_sim = N × c`, so the two are perfectly symmetric: doubling `N` and doubling
  `c` move `D` by exactly the same amount. That symmetry is the point. `N` you
  know exactly — you count chairs — while `c` is a guess that can easily be off
  by 2×, and a 2× error in `c` is a 2× error in the answer. Measuring
  concurrency is where the effort pays, not because the term is stronger, but
  because it is the only one still unknown.
- **The p90 profile is about 3.85× the median** (827,441,503 ÷ 214,905,483 at any
  team size, since `N` cancels). Sizing for the median and discovering the p90 in
  production is the usual way this goes wrong.

### Filling in `C_window`

The only place a subscription's capacity is visible is the usage screen of the
provider's own account, which shows the progress bars for the 5 h and weekly
windows `[SOURCE: https://support.claude.com/en/articles/11049741-what-is-the-max-plan — read on 2026-09-12]`.

1. Wait for the window to reset and note the time.
2. Work a typical shift inside the window.
3. Read the fraction `p` consumed on the bar, and cut the history to exactly that
   period. `D_measured` is the `GRAND TOTAL total tokens in the period` line:

   ```bash
   python3 tools/measure_agent_usage.py --since 2026-09-12T21:00:00Z --until 2026-09-13T02:00:00Z
   ```

   On the machine measured above, that 5 h window totals `433,749,323` tokens.
4. `C_window ≈ D_measured / p`, in total tokens.

Note that step 3 needs the **sum** over the window, not the medians — the medians
above describe one average request, and multiplying them back out is not the same
number. That is why the script prints both.

That is a measurement with a stated procedure, not a guess — and it is valid for
*that* plan, *that* model and *that* effort level, because the provider's own
page says all four factors move the result.

---

## What this synchronizer shows you about it

This is where the page stops being arithmetic. The gateway knows nothing about
requests per minute or tokens per month; what it records is **the fact that a
cap was reached**, and that record is the only evidence that closes the loop.

### The one field that answers the capacity question

`rateLimitedUntil`, inside the JSON `data` column of `providerConnections`. It is
**a deadline, not a flag** — it holds the instant the provider's window reopens
`[SOURCE: src/nine_rtksync/models.py, ConnectionRecord.rate_limit_active]`. Beside it live the
`modelLock_*` keys: locks scoped to **one model family, not the whole account**
`[SOURCE: src/nine_rtksync/normalizer.py, normalize_connection_data]`.

That distinction is the whole capacity story on this gateway. An account is
rarely "out"; one family is. Measured during a block, model by model: the
`ag/gemini-*` entries answered 503 while `ag/claude-opus-4-6-thinking` (3.8 s),
`ag/claude-sonnet-4-6` (1.4 s) and `ag/gpt-oss-120b-medium` (0.8 s) kept
answering on the same account
`[SOURCE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L834-L870 — read on 2026-12-25]`.

### And the trap on the screen

The **Status** badge does not answer the capacity question, and it is worth being
explicit about that rather than letting someone discover it during an outage.
`health_status` consults `rate_limit_active` only on the API-key branch; an OAuth
connection is classified by how much life is left in its token
`[SOURCE: src/nine_rtksync/models.py, ConnectionRecord.health_status]`. So an Antigravity account
holding a rate-limit deadline 90 minutes into the future, plus a family lock,
reports:

```
is_oauth          : True
rate_limit_active : True
health_status     : active
```

The badge reads **Active**, and it is not lying: the credential is healthy. It
is answering a different question. The live probe cannot rescue it either — for
an OAuth connection the probe asks Google's `tokeninfo` about the *token*
`[SOURCE: src/nine_rtksync/credential_check.py, check_oauth_token]`, and the `rate_limited`
state exists only for the HTTP 429 an API-key probe can receive
`[SOURCE: src/nine_rtksync/credential_check.py, _classify]`. A quota-exhausted
account has a perfectly live token.

See [Dashboard](Dashboard.md) for what each badge does mean.

### Where the answer actually is

**1. The database.** Validated against a synthetic database with the real schema
`[SOURCE: src/nine_rtksync/gateway.py, get_all_connections — the providerConnections columns]`,
run on 2026-09-12:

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

`dev-a` is held at the account level. `dev-c` is not held at all — it simply lost
two model families and is still serving everything else. Reading that as "two
accounts down" would buy a licence that was never needed.

**2. The scheduler log.** Every time a deadline expires, the sweep clears it and
says so in a note that reaches both the **Logs** modal on the scheduler card and
the persistent file log `[SOURCE: src/nine_rtksync/daemon.py, SyncEngine._sync_all_locked]`. The two
notes are emitted verbatim by the normalizer
`[SOURCE: src/nine_rtksync/normalizer.py, normalize_connection_data]`, the `[HEAL]` prefix is what
`log_msg` puts in front of them `[SOURCE: src/nine_rtksync/daemon.py]`, and the
timestamp and level in front of that come from the handler's formatter,
`"[%(asctime)s] [%(levelname)s] %(message)s"`
`[SOURCE: src/nine_rtksync/logs.py, setup_logging]`. That exact text is what makes the
greps below match at all:

```
[2026-09-12 18:04:11] [INFO] [HEAL] [antigravity · dev-a] Expired rateLimitedUntil lock successfully cleared
[2026-09-12 18:04:11] [INFO] [HEAL] [antigravity · dev-a] Temporary model lock modelLock_gemini-3.8-flash-high expired and removed
```

Which turns the file log into the counter nobody else keeps. The file is
`9rtksync.log` and retention is 30 days by default — `DEFAULT_RETENTION_DAYS = 30`,
overridable by `LOG_RETENTION_DAYS`
`[SOURCE: src/nine_rtksync/logs.py]` — so the week of history the
rule below needs is always there (see [Logging](Logging.md); the shipped stack points
`LOG_DIR` at `/app/logs`):

```bash
grep -c "rateLimitedUntil lock successfully cleared" /app/logs/9rtksync.log
grep -o "modelLock_[a-z0-9.-]*" /app/logs/9rtksync.log | sort | uniq -c | sort -rn
```

**3. The state, without SQL.** `9rtksync --status` prints every connection with
its provider, type, health and remaining validity, plus the registered combos and
their cascades, and `/api/status` returns the state as JSON — with `healthStatus`,
`expiresAtMs` and `remainingSeconds` per connection
`[SOURCE: src/nine_rtksync/web.py, DashboardHandler.serve_api_status]`. Note what is **not** in that
payload: neither `rateLimitedUntil` nor `modelLock_*` is exported. For the
capacity question, use the SQL above or the log.

**The decision rule.** Count locks per account per day for a week. An account
that locks every day is under-provisioned; an account that never locks is slack
that can absorb another person. That is the only evidence that closes the
sizing; everything before it is projection.

---

## The cheapest lever: a cascade that crosses families

Because a lock is scoped to a model family, a fallback cascade that **changes
family** buys capacity without buying a licence. The synchronizer registers two
such combos by default, visible on the dashboard under **Resilience combos** with
their **Model cascade** `[SOURCE: src/nine_rtksync/combos.py, get_default_combos; the two labels are combos.title and
table.cascade in src/nine_rtksync/locales/en.json]`:

```
claudegravity-fallback   ag/gemini-3.8-flash-high → ag/gemini-3.7-flash-high →
                         ag/gemini-3.6-flash-high → ag/claude-sonnet-4-6 →
                         ag/gpt-oss-120b-medium
```

Read that cascade against the measurement above and the honest reading is
uncomfortable: the **first three rungs fall together** — they were all 503 during
the same block — so the capacity is bought by rungs four and five, the ones that
leave the Gemini family. A cascade of five models inside one family is one model
with extra steps.

And the illusion that costs the most money, measured rather than argued:
**registering the same account twice does not double anything.** Two entries in
the gateway, one cap
`[SOURCE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L866-L870 — read on 2026-12-25]`.
`L` counts **distinct accounts with their own subscription**, which is the same
number the licence text already forced.

---

## Renewal is not quota

Two different clocks, and confusing them produces the wrong diagnosis — the
wrong purchase, in this case.

| | Credential validity | Quota |
| :--- | :--- | :--- |
| Duration | ~1 h — the renewal takes the provider's `expires_in`, default 3599 s `[SOURCE: src/nine_rtksync/providers/google.py, GoogleProvider.check_and_refresh]` | 5 h / weekly published; 2 h per family is a log observation `[SOURCE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L839 — read on 2026-12-25]` |
| Symptom | 401, "spontaneous" disconnection | 429 / 503 |
| Field | `expiresAt` | `rateLimitedUntil`, `modelLock_*` |
| Who fixes it | automatic renewal — what this service does | wait for the window, or one more licence |
| Scales with the team? | **No** | **Yes** |

The "it logs itself out after an hour" that sends people shopping for more
accounts is a storage format, not a missing quota: an `expiresAt` in a shape the
gateway cannot read stops the gateway's own refresh, and the normalizer rewrites
it as ISO 8601 text on every sweep
`[SOURCE: src/nine_rtksync/normalizer.py, normalize_connection_data]`. Neither clock belongs in the
formula, but only one of them is solved by money.

---

## Where this gateway differs

| | 9Router (this repo) | A LiteLLM proxy |
| :--- | :--- | :--- |
| What is multiplexed | subscription accounts over OAuth | virtual keys over an API credential you already own |
| What "licence" means | one subscription, one holder | nothing — it means tier and budget |
| Where the cap lives | inside the provider's account, invisible | declared at three levels, verifiable |
| `C_window` | `[TO MEASURE]` — not published | the question does not arise: the API publishes a **per-minute** cap (RPM / ITPM / OTPM per tier), not a window capacity `[SOURCE: https://platform.claude.com/docs/en/api/rate-limits — read on 2026-09-12]` |
| Granularity | per account **and per model family** | per key / team / platform default |
| Unit of `D` | total tokens | uncached input tokens |
| How it grows | buy an account, with a new holder | move up a tier, redistribute budget |
| Saturation signal | `rateLimitedUntil`, `modelLock_*` in SQLite | 429 plus the proxy's own spend log |

The sibling [OmniRTKSync](https://github.com/pathbit/OmniRTKSync) sizes exactly
like this column — same shape, same `[TO MEASURE]`, different storage format for
the expiry. The LiteLLM-facing sibling is the one where the question changes
shape entirely: there the cap is declared at **three** levels and the rule is
`key ≤ team ≤ platform default`, checkable field by field — which is exactly the
sibling's subject, because LiteLLM accepts a key that declares more than its
team and then silently enforces the smaller number
`[SOURCE: https://github.com/pathbit/LiteLlmRTKSync/blob/main/docs/wiki/Rate-Limit-Coherence.md — read on 2026-09-13]`. Do not carry a
number from one column to the other.

---

## One more constraint that is not about capacity

Several sessions on one account are unremarkable. What draws attention is the
inverse — several **accounts** leaving through one address, which is the natural
shape of a gateway with everyone's account registered in it. Sizing a team up
walks straight into that, so read
[Egress and Multi-Session](Egress-And-Multi-Session.md) before you add the tenth
account, and note its trap: an inactive pool, or one with no address, raises no
error — the connection silently falls back to the host's address.

---

## Reproducing everything on this page

```bash
python3 tools/measure_agent_usage.py     # the demand side, on your machine
python3 tools/sizing.py                  # the tables
9rtksync --status                        # current state of every account
```

To reproduce the exact block published above rather than measure your own, add
the cutoff it was taken at — otherwise the growing history gives a larger number
every day:

```bash
python3 tools/measure_agent_usage.py --until 2026-09-13T02:00:00Z
```

Numbers without a reproducible script become, given enough time, invented
numbers. That is why both scripts are versioned in this repository, next to this
page — `tools/measure_agent_usage.py` and `tools/sizing.py` — and why the
measured block above carries the exact `--until` cutoff it was produced with.
