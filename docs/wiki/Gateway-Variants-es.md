# Variantes del gateway

[English](Gateway-Variants.md) | [Português (Brasil)](Gateway-Variants-pt-BR.md) | Español

9RTKSync abre el archivo SQLite del gateway en lectura y escritura (tablas `providerConnections`,
`combos` y `apiKeys`) y llama al gateway por HTTP solo para saber si responde y para leer
`GET /v1/models`. Un fork o una reescritura funciona cuando conserva ese archivo, esas tablas y el
mismo JSON dentro de `providerConnections.data`, y cuando el usuario del contenedor del
sincronizador puede escribir en el archivo.

## Compatibilidad

«Como está documentado» significa [`docker-compose.example.yml`](https://github.com/pathbit/9RTKSync/blob/main/docker-compose.example.yml)
cambiando solo el `image` del gateway.

| Gateway | Tipo | Probado | Resultado | Qué configurar |
| :--- | :--- | :--- | :--- | :--- |
| `decolua/9router` | El original | `decolua/9router:0.6.5` | Funciona como está documentado | Nada. `REQUIRE_API_KEY` y `REQUIRE_LOGIN` no tienen efecto en él: deciden sus propios ajustes `requireLogin` y `requireApiKey`, ambos activados en un volumen nuevo ([Acceso remoto](Remote-Access-es.md)) |
| `mhiqrambg/9router-mibp-version` | Fork en JavaScript | `mhiqrambhrng/9router-mibp-version:2.0.0` | Funciona como está documentado | Nada |
| `Vanszs/VansRouter` | Fork en JavaScript | `ghcr.io/vanszs/vansrouter:latest` (0.93.1) | Funciona como está documentado | Nada. Su `/v1/models` no lista combos |
| `techysy/10router` | Fork en JavaScript que cifra las credenciales en reposo (`enc:v1:`) | `ghcr.io/techysy/10router:latest` (1.8.8) | Funciona como está documentado; las credenciales cifradas [solo se supervisan](#límites-que-ningún-ajuste-cambia) | Nada |
| `vibecoder11200/9router` | Fork en JavaScript que guarda solo una máscara y un hash de sus propias claves | `vibecoder11200/9router:0.6.99` | Funciona como está documentado | `ROUTER_API_KEY`, para el [catálogo de modelos](#el-catálogo-de-modelos-y-router_api_key) |
| `giienew/9router-pro` | Fork en JavaScript: todas las credenciales cifradas, claves guardadas como hash `sha256:` | npm `9router-pro` 0.5.109-pro.41 en una imagen construida en local (no se publica ninguna) | Funciona con configuración; las credenciales solo se supervisan | Vea [Qué configurar](#qué-configurar) |
| `yanstd888/9routerx` (9RouterX) | Reescritura en Go | `ghcr.io/yanstd888/9routerx:1.13.0` | Funciona con configuración | Vea [Qué configurar](#qué-configurar) |
| `luqman-v1/9router-go` | Reescritura en Go | `luqmenul/9router-go:1.9.20` | Funciona con configuración | Vea [Qué configurar](#qué-configurar) |
| `zakirkun/9router-rs` | Reescritura en Rust | `ghcr.io/zakirkun/9router-rs:0.6.4` | Funciona con configuración | Vea [Qué configurar](#qué-configurar) |
| `nightwalker89/n9router` | Fork en JavaScript que guarda su estado en `db.json`, sin SQLite | `nightwalker8x/n9router:0.4.70` | No compatible | Nada: vea [Gateways no compatibles](#gateways-no-compatibles-o-que-no-se-pueden-usar) |

## Qué configurar

Cada bloque tiene solo las líneas que difieren de `docker-compose.example.yml`. Un gateway sin bloque
no necesita ninguna. En cualquier gateway, `COMBOS_SYNC_ENABLED=0` deja los combos del gateway como
están ([Configuración](Configuration-es.md)).

### 9RouterX

```yaml
  9rtk-router:
    image: ghcr.io/yanstd888/9routerx:1.13.0
    environment:
      - DATA_DIR=/data
      - HOST=0.0.0.0
      - PORT=20128
    volumes:
      - 9router_data:/data

  9rtk-sync:
    user: "10001:10001"
    volumes:
      - 9router_data:/data
      - ${HOME}:/host:ro
    environment:
      - DB_PATH=/data/db/data.sqlite
      - DATA_DIR=/data/9rtksync
      - LOG_DIR=/data/9rtksync/logs
```

- El gateway se ejecuta como `10001:10001` y guarda `/data/db/data.sqlite` con modo 0600 en una
  carpeta 0700.
- Sin `HOST=0.0.0.0` escucha solo en `127.0.0.1` y `/healthz` responde `503 ROUTER_SERVICE_UNREACHABLE`.
- Quite el volumen `9rtksync_logs:/app/logs`: esa carpeta de la imagen pertenece al uid 1000.
- El home montado se lee entonces como uid `10001`: un archivo de credenciales que su usuario guarda
  con modo 0600 no se lee, sin ninguna línea de log ([Configuración](Configuration-es.md),
  `HOST_HOME`). Lo mismo vale para los otros bloques que definen este `user:`.
- `HOSTNAME`, `NEXT_PUBLIC_BASE_URL`, `NODE_ENV`, `REQUIRE_API_KEY` y `REQUIRE_LOGIN` no tienen efecto en este gateway.
- Cambiando solo la imagen, el gateway no arranca: `mkdir /app/data/db: permission denied`.
- Para llegar a un servidor de modelos local como Ollama, defina `ALLOW_PRIVATE_NETWORKING=true` en
  el gateway. Desactiva la comprobación de direcciones privadas del gateway para todos los destinos,
  no solo el suyo.
- Una conexión sin clave sigue necesitando cualquier clave de relleno, o el chat responde
  `502 has no API key`.

### 9router-go

```yaml
  9rtk-router:
    image: luqmenul/9router-go:1.9.20
    command: ["serve"]

  9rtk-sync:
    user: "0:0"
```

- El gateway se ejecuta como root: `db/` es 0700 y `data.sqlite` 0600, ambos `0:0`. La alternativa a
  un sincronizador root es ejecutar los dos servicios con el mismo uid no root en un volumen que ya le
  pertenezca.
- `command: ["serve"]` inicia el servidor sin el menú interactivo de la imagen.
- Mantenga `PORT=20128` (el valor por defecto de la imagen es 20130) y `DATA_DIR=/app/data`.
- Este gateway ignora `REQUIRE_LOGIN=false` y `REQUIRE_API_KEY=false`: los dos siguen siendo
  obligatorios.
- Una conexión sin clave sigue necesitando cualquier clave de relleno, o el chat responde
  `502 has no API key`.

### 9router-rs

```yaml
  9rtk-router:
    image: ghcr.io/zakirkun/9router-rs:0.6.4

  9rtk-sync:
    user: "10001:10001"
    volumes:
      - 9router_data:/app/data
      - ${HOME}:/host:ro
    environment:
      - LOG_DIR=/app/data/9rtksync-logs
```

- El gateway se ejecuta como `10001:10001`; la base de datos tiene modo 0644. El volumen
  `9rtksync_logs:/app/logs` se quita, como en 9RouterX.
- Mantenga `HOSTNAME=0.0.0.0`: este gateway escucha en esa dirección. Deje
  `DISABLE_BACKGROUND_TOKEN_REFRESH` sin definir: desactiva la renovación en segundo plano del propio
  gateway.
- Con el `user: "1000:1000"` documentado la base de datos se puede leer pero no escribir: `--status`
  lista las conexiones y sale con `1` y el motivo, `--once` sale con `1` y `/healthz` responde
  `503 DATABASE_NOT_READY`.

### 9router-pro

```yaml
  9rtk-router:
    image: <your image, built from the npm package 9router-pro>
    environment:
      - PORT=20128
```

```bash
# .env
ROUTER_API_KEY=<a key of the gateway, in clear>
```

- No se publica ninguna imagen. La probada ejecuta el paquete npm como uid 1000, así que `user:`,
  `DB_PATH` y el volumen quedan como en el ejemplo.
- Sin `PORT=20128` el gateway escucha en 20127; si lo prefiere, apunte `ROUTER_URL` a ese puerto.

## El catálogo de modelos y `ROUTER_API_KEY`

El gateway entrega `/v1/models` solo a una clave que él emitió. Por defecto el sincronizador envía la
clave activa más antigua de `apiKeys.key` que se puede enviar: un hash (`argon2id:`, `sha256:`), una
máscara, un valor cifrado en reposo y una clave cuyo `expiresAt` ya pasó se omiten.
vibecoder11200/9router, 9router-pro y las claves creadas en el panel de 9RouterX no dejan nada que
se pueda enviar, y la tarjeta **Modelos registrados** dice `El gateway no tiene ninguna clave activa
emitida, y solo entrega el catálogo de modelos a una clave emitida por él mismo.` Defina
`ROUTER_API_KEY` con una clave del gateway en claro: es la que se envía, la columna no se lee y el
valor nunca se registra ni se dibuja. Solo esa tarjeta depende de ella; la sincronización, los combos
y `/healthz` no.

## Límites que ningún ajuste cambia

- **`[ok] active` en una instancia local significa que la instancia responde.** El sincronizador la
  sondea directamente, así que un gateway que se niegue a reenviarle peticiones sigue mostrando la
  conexión como activa.
- **Bóveda de credenciales de las reescrituras en Go.** Con `ROUTER_MASTER_KEY`, 9RouterX y
  9router-go sacan los secretos de `data` y los pasan a `secretCiphertext`, `tokenCiphertext` y
  `refreshCiphertext`. No se daña nada y el gateway sigue usando las credenciales, pero el
  sincronizador no puede leerlas: cada conexión aparece con su tipo (`OAuth 2.0` o `API Key`) y solo
  se supervisa. No se renueva nada, y ninguna credencial encontrada en el host se escribe en la fila.
  La versión 1.0.4 sí escribía los tokens de Google encontrados en el host en `data` de esas filas,
  en claro, junto a la bóveda. Deje la variable sin definir cuando el sincronizador deba renovar
  tokens.
- **Las credenciales cifradas en reposo solo se supervisan.** 10router (texto `enc:v1:`) y
  9router-pro (un sobre JSON con `v`, `iv`, `tag`, `data`): una credencial así nunca se renueva,
  nunca se sustituye por una encontrada en el host y nunca se envía a ninguna parte; queda idéntica
  byte a byte. La normalización de la expiración y de los bloqueos de los campos en claro, los
  combos, el panel y `/healthz` funcionan. El log dice
  `<n> connection(s) have credentials encrypted at rest by the gateway and are only monitored: no renewal, no host credential, no credential check`.
- **Un volumen creado por el original y abierto por una reescritura.** 9RouterX como `10001` se
  detiene con `attempt to write a readonly database`: ejecute los dos servicios como `1000:1000`, o
  haga antes `chown -R 10001:10001` sobre el volumen; las conexiones, los combos y las claves se
  conservan. 9router-rs necesita el mismo `chown` antes de arrancar. 9router-go arranca y su propia
  migración cambia datos (una fila de conexión en la prueba), con o sin el sincronizador.
- **9router-go con `DATABASE_URL=postgres://...`** no tiene archivo SQLite, así que el sincronizador
  no tiene nada que leer (no medido).

## Gateways no compatibles o que no se pueden usar

La base de datos se rechaza antes de escribir nada, y se imprime el motivo. `<...>` es una ruta o un
número.

Sin archivo SQLite y con un `db.json` en la carpeta de la base de datos o un nivel más arriba
(n9router; 9Router antes de pasar a SQLite): no compatible:

```text
No SQLite database at <DB_PATH>, and <folder>/db.json exists: this gateway keeps its state in a JSON file (n9router does, and so did 9Router before it moved to SQLite). 9RTKSync works only with the SQLite store. If the gateway is still starting or migrating, the next cycle finds the database.
```

El archivo no es la base de datos de este gateway (es de otro proyecto, falta una tabla o una
columna):

```text
<DB_PATH> is not a 9Router database: the providerConnections table is missing
<DB_PATH> is not a 9Router database: providerConnections has no column <names>
<DB_PATH> is a directory, not a database file
```

Un archivo que SQLite no puede leer da el error del propio SQLite seguido de `(<DB_PATH>)`.

El usuario del contenedor no puede usar el archivo:

```text
No access to the gateway database <DB_PATH> (<cause>): this process runs as uid:gid <uid>:<gid> and <path> belongs to <uid>:<gid>. Run the synchronizer with the same uid:gid as the gateway (the user: line of the compose file) and with the gateway's data volume mounted read-write.
```

`<cause>` es `Permission denied` cuando no se puede entrar en la carpeta (9RouterX y 9router-go con
`user: "1000:1000"`), `not readable and writable by this user` cuando el archivo solo se puede leer
(9router-rs con `user: "1000:1000"`), o el error de SQLite cuando se rechaza una escritura durante un
ciclo.

| Dónde | Qué obtiene |
| :--- | :--- |
| `--status` | `[ERROR] <message>`, salida `1`. Una base de datos que se puede leer pero no escribir se lista antes. |
| `--once` | `[ERROR] Synchronization failed: <message>`, salida `1`. |
| Daemon | `[ERROR] <message>` en el log en cada ciclo; el proceso sigue en marcha. |
| `POST /api/sync` | El mensaje en `result.error`. |
| `/healthz` | `503 DATABASE_NOT_READY`. |
| Panel | La tarjeta del gateway dice `Base de datos no encontrada`, también cuando el archivo existe y fue rechazado, y la tarjeta **Modelos registrados** dice `El gateway no respondió al catálogo de modelos.` Una base de datos que se puede leer pero no escribir se dibuja como si no pasara nada. |

A una base de datos que todavía no existe, sin `db.json` al lado, se la espera: `--once` imprime
`[*] Waiting for the gateway to create its database.` y sale con `0`, `--status` imprime
`[ERROR] SQLite database not found at: <DB_PATH>` y sale con `1`, y `/healthz` responde
`503 DATABASE_NOT_READY` hasta que el archivo está.

## Revisar un despliegue

```bash
# Salida 0: conexiones listadas. Salida 1: se imprime la causa
docker exec 9rtk-sync 9RTKSync --status; echo "exit=$?"

# Un ciclo ahora. Salida 1 con una base de datos que se puede leer pero no escribir
docker exec 9rtk-sync 9RTKSync --once; echo "exit=$?"

# 200 OK, 503 DATABASE_NOT_READY o 503 ROUTER_SERVICE_UNREACHABLE
curl -s -w ' %{http_code}\n' http://127.0.0.1:9091/healthz

# La causa detrás de un 503 DATABASE_NOT_READY
docker logs 9rtk-sync 2>&1 | grep -F '[ERROR]' | tail -3
```

## Cómo se probó

En vivo el 2026-12-25, en Docker sobre arm64, con datos falsos y sin salida al exterior, usando
9RTKSync 1.0.4 más los cambios que describe esta página, contra las versiones de la tabla. No se
montó ningún directorio home (`HOST_HOME=/nonexistent`) y la comprobación de credenciales estuvo
desactivada (`CREDENTIAL_CHECK_ENABLED=0`), con dos excepciones: un ciclo en 9router-pro ejecutó la
comprobación de credenciales, y un ciclo en 9RouterX y en 9router-go se ejecutó con la bóveda activada
y un home falso con credenciales falsas de Google (ninguna credencial del host llegó a los archivos de
la base de datos y las columnas cifradas quedaron idénticas). No medido: ningún proveedor real (las
renovaciones solo se ejecutaron contra un endpoint de token falso, en 9RouterX y 9router-go); el
descubrimiento de credenciales del host en los demás gateways (solo pruebas unitarias, incluidas las
de credenciales cifradas); imágenes amd64, otras versiones de cada gateway, los paneles de los propios
gateways leyendo lo que escribió el sincronizador y ejecuciones largas bajo carga. En n9router solo se
midió el rechazo.
