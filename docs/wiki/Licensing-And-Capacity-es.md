# Licencias y capacidad: cuántas suscripciones para cuántos desarrolladores

[English](Licensing-And-Capacity.md) | [Português (Brasil)](Licensing-And-Capacity-pt-BR.md) | Español

«Somos doce desarrolladores, ¿cuántas suscripciones Max compro?» es la primera pregunta que hace
cualquiera cuando el gateway ya está en marcha, y es la que esta wiki no puede cerrar con una tabla.
No porque nadie haya hecho las cuentas: porque **ninguna suscripción de consumo publica su capacidad
absoluta**. Anthropic publica un multiplicador y una ventana; OpenAI publica rangos y a continuación
dice que no son fijos; Google remite a un panel. Un solo número en todo el panorama viene con un
valor absoluto, y viene sellado *por usuario*.

Así que esta página da tres cosas en lugar de una tabla de licencias: la fórmula, el lado de la
demanda resuelto con números medidos de verdad y el comando que encuentra el término que falta en su
entorno. Y empieza por la parte que no necesita ninguna medición.

---

## La parte que no necesita medición

Para Claude Pro/Max, `L = N`. Doce desarrolladores, doce suscripciones, cada una comprada y
autenticada por su propio titular. No es un hallazgo de capacidad: es el texto de la licencia
`[FUENTE: https://code.claude.com/docs/en/legal-and-compliance — leído el 2026-09-12]`:

> "Advertised usage limits for Pro and Max plans assume **ordinary, individual
> usage** of Claude Code and the Agent SDK."

> "**OAuth authentication is intended exclusively for purchasers** of Claude
> Free, Pro, Max, Team, and Enterprise subscription plans (…)"

> "**Customers may not pay for, resell, or intermediate Claude usage on their end
> users' behalf.** Each end user must authenticate with their own Anthropic API
> key, Claude subscription plan credentials, or 3P inference provider
> credential."

Un gateway no reduce ese número, y este no lo intenta. Lo que hace es mantener vivas, legibles y
observables cuentas que **ya son individuales**: renovar los tokens antes de que mueran, reparar
formatos de credenciales que el gateway no puede interpretar, limpiar bloqueos ya vencidos y mostrar
qué cuenta está realmente bloqueada. Ahí es donde se amortiza, no comprando menos plazas.

Para Google AI Pro / Antigravity y para los planes de OpenAI, los términos equivalentes **no se
leyeron aquí**: `[POR VERIFICAR: leer los términos de suscripción de cada proveedor y citar URL +
fecha, como se hizo arriba con Anthropic]`. No dé por hecha la simetría entre proveedores.

---

## Qué está publicado y qué es un hueco

| Proveedor | Qué está publicado | ¿Número absoluto? |
| :--- | :--- | :--- |
| Anthropic Pro/Max | "Your session-based usage limit will reset every five hours." · "Max 5x provides five times more usage per session than the Pro plan." · "Max plans also have a weekly usage limit that applies across all models." | **No**: un multiplicador relativo y una ventana. |
| OpenAI Codex | Estimaciones de mensajes "per five-hour period", como rangos por plan (Plus 10–100 / 25–200 / 250–2,000 según el modelo) | **No**: "These estimates are not fixed message limits; check your usage dashboard for current limits and reset times." |
| Google Gemini API | "Rate limits depend on a variety of factors (such as your usage tier) and can be viewed in Google AI Studio." | **No**: remite al panel. |
| Google Gemini Code Assist | Standard: **1.500** peticiones **por usuario y día** · Enterprise: **2.000** peticiones **por usuario y día** · **2** peticiones por segundo **por usuario** | **Sí, y por usuario.** |

`[FUENTE: https://support.claude.com/en/articles/11049741-what-is-the-max-plan — leído el 2026-09-12]`
`[FUENTE: https://learn.chatgpt.com/docs/pricing — leído el 2026-09-12]`
`[FUENTE: https://ai.google.dev/gemini-api/docs/rate-limits — leído el 2026-09-12]`
`[FUENTE: https://docs.cloud.google.com/gemini/docs/quotas — leído el 2026-09-12]`

La última fila es la instructiva. En cuanto un proveedor publica un número firme, llega repartido
*por usuario*. No hay una bolsa de 1.500 peticiones que compartan doce desarrolladores; hay doce
bolsas de 1.500. No es un detalle de redacción: es la forma de la respuesta, y es la misma forma que
impone arriba el texto de la licencia.

Así que un término queda vacío a propósito:

`[POR MEDIR]` **`C_window`: la capacidad de una suscripción dentro de su ventana de reinicio.** Nadie
la publica. El procedimiento para obtenerla está abajo; hasta que lo ejecute, cualquier tabla del
tipo «1 licencia = 4 devs» es invención.

---

## La fórmula

| Símbolo | Significado | De dónde sale |
| :--- | :--- | :--- |
| `N` | desarrolladores del equipo | plantilla |
| `c` | factor de concurrencia, 0–1 | `[POR MEDIR]`: la fracción de `N` que hace peticiones en el mismo momento |
| `U_sim` | sesiones activas simultáneas | `U_sim = N × c` |
| `R_h` | peticiones por hora y sesión activa | medido, abajo |
| `T_tot` | tokens de entrada **totales** por petición (lecturas de caché incluidas) | medido, abajo |
| `T_out` | tokens de salida por petición | medido, abajo |
| `W_h` | ventana de reinicio de la cuota, en horas | 5 h publicadas para Anthropic `[FUENTE: support.claude.com article 11049741 — leído el 2026-09-12]`; las 2 h vistas en Antigravity son una **observación de logs**, no una ventana publicada `[FUENTE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L839 — leído el 2026-12-25]` |
| `F` | holgura | una decisión operativa; 0,30 en los ejemplos de abajo |
| `C_window` | capacidad de **una** suscripción dentro de `W_h` | `[POR MEDIR]` |

```
U_sim = N × c
D     = U_sim × R_h × (T_tot + T_out) × W_h × (1 + F)
L     = ceil( D / C_window )
```

**La unidad de `D` y la de `C_window` deben ser la misma.** En este gateway la vía es una
suscripción, y el medidor de una suscripción no publica qué cuenta, así que los dos lados se
mantienen en tokens **totales**, lecturas de caché incluidas. La regla de que «solo la entrada no
cacheada cuenta para el ITPM» pertenece a la página de límites de tasa de la **API**, no a un medidor
Pro/Max, y no es una diferencia de redondeo: en el historial medido abajo, la mediana de la entrada
total es **22,6×** la mediana de la entrada que contaría para el ITPM (88.442 ÷ 3.914, una razón
entre dos medianas, buena para el orden de magnitud y no para la contabilidad). Importar aquí esa
regla dimensionaría el equipo en una vigésima parte de su demanda, que es el error silencioso más
probable de todo el método. Si su equipo usa claves de API en lugar de suscripciones, esa es la
página del gateway hermano, no esta: vea [En qué difiere este gateway](#en-qué-difiere-este-gateway).

---

## La demanda, medida

Es una **foto de una máquina, congelada en un instante**, no una constante. El historial de
`~/.claude/projects` crece con cada sesión, así que una ejecución sin corte da una respuesta distinta
cada día. El corte es lo que hace el bloque de abajo reproducible en lugar de meramente verosímil:

```bash
python3 tools/measure_agent_usage.py --until 2026-09-13T02:00:00Z
```

`[FUENTE: el comando de arriba, ejecutado el 2026-09-12 en la máquina del autor; el
corte 2026-09-13T02:00:00Z son las 23:00 hora local, UTC−3. Se
reproduce bit a bit en esa máquina mientras Claude Code conserve los
archivos de sesión de ese periodo; en la suya imprimirá sus números, no estos.]`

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

Tres salvedades que tienen que viajar con esos números:

1. **La deduplicación no es opcional.** Una respuesta de la API se escribe en varias líneas
   `type: "assistant"` (el texto y cada bloque de herramienta), repitiendo el mismo `message.id` y el
   mismo objeto de uso. Sobre la población anterior (las líneas que pasan todos los filtros que aplica
   el script: `type: "assistant"`, un objeto `usage` con recuento de tokens positivo, una marca de
   tiempo interpretable, dentro del corte), contar líneas en lugar de ids infla el recuento en
   **2,37×**: 17.382 líneas se reducen a 7.332 turnos. Ese factor lo imprime el propio script, en la
   línea `inflation`, así que no es una afirmación que tenga que aceptar por fe. Cualquier cifra de
   consumo derivada del historial de Claude Code sin esa deduplicación está mal por un factor de
   aproximadamente dos.
2. **`R_h ≈ 206 req/h` es una sesión de agente**, aproximadamente una petición cada 17 s, no una
   persona tecleando. La máquina medida ejecuta orquestación con subagentes, y por eso mismo «13
   sesiones simultáneas» es el paralelismo de un operador y no la concurrencia de un equipo.
3. Son los números de **esta** máquina, y lo que importa al publicarlos es el orden de magnitud y el
   método, no las cifras. Ejecute el script en la suya: `python3 tools/measure_agent_usage.py` (sin
   corte: todo su historial). Lee solo los campos numéricos de `usage`, el `message.id` y la marca de
   tiempo; no lee, agrega ni imprime ningún contenido de las conversaciones.

---

## Tabla de dimensionamiento

`W_h = 5 h`, en tokens **totales**, a partir del perfil medido arriba.

`c = 0,6` y holgura `F = 0,30` son **elegidos, no medidos**: no hay ninguna medición de concurrencia
en toda esta página, y `c` sigue marcado como `[POR MEDIR]` en la tabla de símbolos. Son valores por
defecto escogidos dentro de `tools/sizing.py` para que la fórmula tenga algo que resolver; el script
es donde se *eligieron*, no una prueba a su favor. Varíelos allí y mida los suyos.
`[FUENTE: tools/sizing.py, ejecutado el 2026-09-12; calcula D a partir del perfil
medido; c y F son constantes fijadas en él]`

| Perfil | Desarrolladores | `U_sim` | Demanda `D` en la ventana de 5 h | Licencias |
| :--- | ---: | ---: | ---: | :--- |
| mediana | 3 | 1,8 | 214.905.483 tokens | `ceil(D / C_window)` |
| mediana | 12 | 7,2 | 859.621.932 tokens | `ceil(D / C_window)` |
| mediana | 40 | 24,0 | 2.865.406.440 tokens | `ceil(D / C_window)` |
| p90 | 3 | 1,8 | 827.441.503 tokens | `ceil(D / C_window)` |
| p90 | 12 | 7,2 | 3.309.766.013 tokens | `ceil(D / C_window)` |
| p90 | 40 | 24,0 | 11.032.553.376 tokens | `ceil(D / C_window)` |

La columna de la derecha queda sin resolver a propósito. Ahí es exactamente donde un método se
distingue de una tabla inventada: nombra lo que falta, en qué unidad y cómo conseguirlo.

Dos lecturas que sobreviven al término que falta, porque son razones:

- **Toda la incertidumbre está en `c`, no en `N`.** `D` es un producto, y `U_sim = N × c`, así que
  los dos son perfectamente simétricos: duplicar `N` y duplicar `c` mueven `D` exactamente lo mismo.
  Esa simetría es la clave. `N` la conoce con exactitud (cuenta sillas), mientras que `c` es una
  conjetura que fácilmente puede estar desviada 2×, y un error de 2× en `c` es un error de 2× en la
  respuesta. Medir la concurrencia es donde rinde el esfuerzo, no porque el término pese más, sino
  porque es el único que sigue siendo desconocido.
- **El perfil p90 es unas 3,85× la mediana** (827.441.503 ÷ 214.905.483 con cualquier tamaño de
  equipo, porque `N` se cancela). Dimensionar para la mediana y descubrir el p90 en producción es la
  forma habitual de que esto salga mal.

### Rellenar `C_window`

El único sitio donde se ve la capacidad de una suscripción es la pantalla de uso de la propia cuenta
del proveedor, que muestra las barras de progreso de las ventanas de 5 h y semanal
`[FUENTE: https://support.claude.com/en/articles/11049741-what-is-the-max-plan — leído el 2026-09-12]`.

1. Espere a que la ventana se reinicie y anote la hora.
2. Trabaje un turno típico dentro de la ventana.
3. Lea en la barra la fracción `p` consumida y corte el historial exactamente a ese periodo.
   `D_measured` es la línea `GRAND TOTAL total tokens in the period`:

   ```bash
   python3 tools/measure_agent_usage.py --since 2026-09-12T21:00:00Z --until 2026-09-13T02:00:00Z
   ```

   En la máquina medida arriba, esa ventana de 5 h suma `433,749,323` tokens.
4. `C_window ≈ D_measured / p`, en tokens totales.

Tenga en cuenta que el paso 3 necesita la **suma** de la ventana, no las medianas: las medianas de
arriba describen una petición media, y volver a multiplicarlas no da el mismo número. Por eso el
script imprime las dos cosas.

Eso es una medición con un procedimiento declarado, no una conjetura, y vale para *ese* plan, *ese*
modelo y *ese* nivel de esfuerzo, porque la propia página del proveedor dice que los cuatro factores
mueven el resultado.

---

## Lo que este sincronizador le muestra al respecto

Aquí la página deja de ser aritmética. El gateway no sabe nada de peticiones por minuto ni de tokens
por mes; lo que registra es **el hecho de que se alcanzó un tope**, y ese registro es la única prueba
que cierra el círculo.

### El único campo que responde a la pregunta de capacidad

`rateLimitedUntil`, dentro de la columna JSON `data` de `providerConnections`. Es **un plazo, no una
marca**: contiene el instante en que se reabre la ventana del proveedor
`[FUENTE: src/nine_rtksync/models.py, ConnectionRecord.rate_limit_active]`. Junto a él viven las
claves `modelLock_*`: bloqueos limitados a **una familia de modelos, no a toda la cuenta**
`[FUENTE: src/nine_rtksync/normalizer.py, normalize_connection_data]`.

Esa distinción es toda la historia de la capacidad en este gateway. Rara vez una cuenta está «fuera»;
lo está una familia. Medido durante un bloqueo, modelo por modelo: las entradas `ag/gemini-*`
respondían 503 mientras `ag/claude-opus-4-6-thinking` (3,8 s), `ag/claude-sonnet-4-6` (1,4 s) y
`ag/gpt-oss-120b-medium` (0,8 s) seguían respondiendo en la misma cuenta
`[FUENTE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L834-L870 — leído el 2026-12-25]`.

### Y la trampa en la pantalla

El distintivo **Estado** no responde a la pregunta de capacidad, y conviene decirlo sin rodeos antes
de que alguien lo descubra durante una caída. `health_status` consulta `rate_limit_active` solo en la
rama de clave de API; una conexión OAuth se clasifica según cuánta vida le queda a su token
`[FUENTE: src/nine_rtksync/models.py, ConnectionRecord.health_status]`. Así que una cuenta de
Antigravity con un plazo de límite de tasa 90 minutos en el futuro, más un bloqueo de familia,
informa:

```
is_oauth          : True
rate_limit_active : True
health_status     : active
```

El distintivo dice **Activo**, y no miente: la credencial está sana. Responde a otra pregunta. La
sonda en vivo tampoco puede salvarlo: en una conexión OAuth la sonda pregunta al `tokeninfo` de
Google por el *token* `[FUENTE: src/nine_rtksync/credential_check.py, check_oauth_token]`, y el
estado `rate_limited` existe solo para el HTTP 429 que puede recibir una sonda de clave de API
`[FUENTE: src/nine_rtksync/credential_check.py, _classify]`. Una cuenta con la cuota agotada tiene un
token perfectamente vivo.

Vea en [Panel](Dashboard-es.md) lo que sí significa cada distintivo.

### Dónde está realmente la respuesta

**1. La base de datos.** Validado contra una base de datos sintética con el esquema real
`[FUENTE: src/nine_rtksync/gateway.py, get_all_connections — las columnas de providerConnections]`,
ejecutado el 2026-09-12:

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

`dev-a` está retenida a nivel de cuenta. `dev-c` no está retenida en absoluto: solo perdió dos
familias de modelos y sigue sirviendo todo lo demás. Leer eso como «dos cuentas caídas» llevaría a
comprar una licencia que nunca hizo falta.

**2. El log del programador.** Cada vez que vence un plazo, el barrido lo limpia y lo dice en una
nota que llega tanto al modal **Logs** de la tarjeta del programador como al log persistente en
archivo `[FUENTE: src/nine_rtksync/daemon.py, SyncEngine._sync_all_locked]`. El normalizador emite las
dos notas literalmente
`[FUENTE: src/nine_rtksync/normalizer.py, normalize_connection_data]`, el prefijo `[HEAL]` es lo que
`log_msg` pone delante `[FUENTE: src/nine_rtksync/daemon.py]`, y la marca de tiempo y el nivel
anteriores vienen del formateador del handler,
`"[%(asctime)s] [%(levelname)s] %(message)s"`
`[FUENTE: src/nine_rtksync/logs.py, setup_logging]`. Ese texto exacto es lo que hace que los grep de
abajo encuentren algo:

```
[2026-09-12 18:04:11] [INFO] [HEAL] [antigravity · dev-a] Expired rateLimitedUntil lock successfully cleared
[2026-09-12 18:04:11] [INFO] [HEAL] [antigravity · dev-a] Temporary model lock modelLock_gemini-3.8-flash-high expired and removed
```

Esto convierte el log en archivo en el contador que nadie más lleva. El archivo es `9rtksync.log` y la
retención es de 30 días por defecto (`DEFAULT_RETENTION_DAYS = 30`, ajustable con
`LOG_RETENTION_DAYS`) `[FUENTE: src/nine_rtksync/logs.py]`, así que la semana de historial que
necesita la regla de abajo siempre está (vea [Logs](Logging-es.md); el stack distribuido apunta
`LOG_DIR` a `/app/logs`):

```bash
grep -c "rateLimitedUntil lock successfully cleared" /app/logs/9rtksync.log
grep -o "modelLock_[a-z0-9.-]*" /app/logs/9rtksync.log | sort | uniq -c | sort -rn
```

**3. El estado, sin SQL.** `9rtksync --status` imprime cada conexión con su proveedor, tipo, salud y
validez restante, más los combos registrados y sus cascadas, y `/api/status` devuelve el estado como
JSON, con `healthStatus`, `expiresAtMs` y `remainingSeconds` por conexión
`[FUENTE: src/nine_rtksync/web.py, DashboardHandler.serve_api_status]`. Observe lo que **no** está en
esa carga: no se exportan ni `rateLimitedUntil` ni `modelLock_*`. Para la pregunta de capacidad, use
el SQL de arriba o el log.

**La regla de decisión.** Cuente los bloqueos por cuenta y día durante una semana. Una cuenta que se
bloquea todos los días está infraaprovisionada; una que nunca se bloquea es holgura que puede
absorber a otra persona. Es la única prueba que cierra el dimensionamiento; todo lo anterior es
proyección.

---

## La palanca más barata: una cascada que cruza familias

Como un bloqueo se limita a una familia de modelos, una cascada de respaldo que **cambia de familia**
compra capacidad sin comprar una licencia. El sincronizador registra por defecto dos combos así,
visibles en el panel en **Combos de resiliencia** con su **Cascada de modelos**
`[FUENTE: src/nine_rtksync/combos.py, get_default_combos; las dos etiquetas son combos.title y
table.cascade en src/nine_rtksync/locales/en.json]`:

```
claudegravity-fallback   ag/gemini-3.8-flash-high → ag/gemini-3.7-flash-high →
                         ag/gemini-3.6-flash-high → ag/claude-sonnet-4-6 →
                         ag/gpt-oss-120b-medium
```

Lea esa cascada a la luz de la medición de arriba y la lectura honesta es incómoda: los **tres
primeros peldaños caen juntos** (todos estaban en 503 durante el mismo bloqueo), así que la capacidad
la compran los peldaños cuatro y cinco, los que salen de la familia Gemini. Una cascada de cinco
modelos dentro de una familia es un solo modelo con pasos de más.

Y la ilusión que más dinero cuesta, medida en lugar de argumentada: **registrar dos veces la misma
cuenta no duplica nada.** Dos entradas en el gateway, un solo tope
`[FUENTE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L866-L870 — leído el 2026-12-25]`.
`L` cuenta **cuentas distintas con su propia suscripción**, que es el mismo número que ya imponía el
texto de la licencia.

---

## La renovación no es cuota

Dos relojes distintos, y confundirlos produce el diagnóstico equivocado, que en este caso es la
compra equivocada.

| | Validez de la credencial | Cuota |
| :--- | :--- | :--- |
| Duración | ~1 h: la renovación toma el `expires_in` del proveedor, 3599 s por defecto `[FUENTE: src/nine_rtksync/providers/google.py, GoogleProvider.check_and_refresh]` | 5 h / semanal publicadas; 2 h por familia es una observación de logs `[FUENTE: https://github.com/pathbit/pathbit-ai-for-devs/blob/2cf1d7c1c9e62547d73cdf3433eb2cbade1ed299/0002_claude_gravity_utilizando_9router/article/ARTICLE.md#L839 — leído el 2026-12-25]` |
| Síntoma | 401, desconexión «espontánea» | 429 / 503 |
| Campo | `expiresAt` | `rateLimitedUntil`, `modelLock_*` |
| Quién lo arregla | la renovación automática: lo que hace este servicio | esperar la ventana, o una licencia más |
| ¿Crece con el equipo? | **No** | **Sí** |

El «se desconecta solo al cabo de una hora» que manda a la gente a comprar más cuentas es un formato
de almacenamiento, no una cuota que falta: un `expiresAt` con una forma que el gateway no puede leer
detiene la renovación del propio gateway, y el normalizador lo reescribe como texto ISO 8601 en cada
barrido `[FUENTE: src/nine_rtksync/normalizer.py, normalize_connection_data]`. Ninguno de los dos
relojes va en la fórmula, pero solo uno se resuelve con dinero.

---

## En qué difiere este gateway

| | 9Router (este repositorio) | Un proxy LiteLLM |
| :--- | :--- | :--- |
| Qué se multiplexa | cuentas de suscripción por OAuth | claves virtuales sobre una credencial de API que ya es suya |
| Qué significa «licencia» | una suscripción, un titular | nada: significa nivel y presupuesto |
| Dónde vive el tope | dentro de la cuenta del proveedor, invisible | declarado en tres niveles, verificable |
| `C_window` | `[POR MEDIR]`: no publicado | la pregunta no se plantea: la API publica un tope **por minuto** (RPM / ITPM / OTPM por nivel), no una capacidad por ventana `[FUENTE: https://platform.claude.com/docs/en/api/rate-limits — leído el 2026-09-12]` |
| Granularidad | por cuenta **y por familia de modelos** | por clave / equipo / valor por defecto de la plataforma |
| Unidad de `D` | tokens totales | tokens de entrada no cacheados |
| Cómo crece | se compra una cuenta, con un nuevo titular | se sube de nivel, se redistribuye el presupuesto |
| Señal de saturación | `rateLimitedUntil`, `modelLock_*` en SQLite | 429 más el log de gasto del propio proxy |

El hermano [OmniRTKSync](https://github.com/pathbit/OmniRTKSync) se dimensiona exactamente como esta
columna: misma forma, mismo `[POR MEDIR]`, otro formato de almacenamiento para la expiración. El
hermano que apunta a LiteLLM es donde la pregunta cambia de forma por completo: allí el tope se
declara en **tres** niveles y la regla es `clave ≤ equipo ≤ valor por defecto de la plataforma`,
comprobable campo por campo, que es justamente el tema del hermano, porque LiteLLM acepta una clave
que declara más que su equipo y luego aplica en silencio el número menor
`[FUENTE: https://github.com/pathbit/LiteLlmRTKSync/blob/main/docs/wiki/Rate-Limit-Coherence.md — leído el 2026-09-13]`.
No traslade un número de una columna a la otra.

---

## Una restricción más que no trata de capacidad

Varias sesiones en una cuenta no llaman la atención. Lo que sí la llama es lo contrario, varias
**cuentas** saliendo por una misma dirección, que es la forma natural de un gateway con la cuenta de
todos registrada en él. Ampliar un equipo lleva directo a eso, así que lea
[Salida de red y multisesión](Egress-And-Multi-Session-es.md) antes de añadir la décima cuenta, y
tenga presente su trampa: un pool inactivo, o uno sin dirección, no produce ningún error; la conexión
recurre en silencio a la dirección del host.

---

## Reproducir todo lo de esta página

```bash
python3 tools/measure_agent_usage.py     # la demanda, en su máquina
python3 tools/sizing.py                  # las tablas
9rtksync --status                        # estado actual de cada cuenta
```

Para reproducir exactamente el bloque publicado arriba en lugar de medir el suyo, añada el corte con
el que se tomó; si no, el historial que crece da un número mayor cada día:

```bash
python3 tools/measure_agent_usage.py --until 2026-09-13T02:00:00Z
```

Los números sin un script reproducible acaban, con el tiempo suficiente, siendo números inventados.
Por eso los dos scripts están versionados en este repositorio, junto a esta página
(`tools/measure_agent_usage.py` y `tools/sizing.py`), y por eso el bloque medido de arriba lleva el
corte `--until` exacto con el que se produjo.
