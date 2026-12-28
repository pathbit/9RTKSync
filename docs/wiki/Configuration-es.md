# Configuración

[English](Configuration.md) | [Português (Brasil)](Configuration-pt-BR.md) | Español

Todo se define con variables de entorno; nunca hace falta el panel para configurar el servicio.

Los valores se leen primero del entorno del proceso y después de un archivo `.env` en el directorio
de trabajo (`load_dotenv` nunca sobrescribe una variable ya definida).

Los interruptores (`CRON_ENABLED`, `COMBOS_SYNC_ENABLED`, `CREDENTIAL_CHECK_ENABLED`,
`ENABLE_WEB_DASHBOARD`) se activan con `1`, `true`, `yes` u `on`, en cualquier combinación de
mayúsculas; cualquier otra palabra desactiva la función, y un valor vacío mantiene el valor por
defecto. Un ajuste numérico (`SYNC_INTERVAL`, `CRON_INTERVAL`, `REFRESH_MARGIN`, `WEB_PORT`,
`CREDENTIAL_CHECK_TIMEOUT`) que no sea un número detiene el arranque con código de salida `2` y un
mensaje que nombra la variable.

---

## Base de datos y descubrimiento en el host

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `DB_PATH` | detección automática | Ruta del archivo SQLite de 9Router. Si no está definida, gana el primer candidato que exista: `/app/data/db/data.sqlite`, `/app/data/data.sqlite`, `/app/data/storage.sqlite`, `~/.9router/data/db/data.sqlite`, `~/.9router/data.sqlite`, `~/.9router/db/data.sqlite`, `/data/db/data.sqlite` (`~` es `HOST_HOME`). |
| `HOST_HOME` | detección automática | Directorio home del host montado en el contenedor. Sin definir, recurre a `/root/host`, luego a `/host` y luego al home del proceso. Definida, se usa tal cual: si la carpeta no existe o el usuario del contenedor no puede entrar en ella, no se descubre ninguna credencial del host y un `WARNING` la nombra. El ejemplo lo monta en `/host`: un usuario del contenedor distinto de root no puede entrar en `/root`, así que un home montado debajo nunca se lee. Los archivos se leen como el usuario del contenedor (la línea `user:`): un archivo de credenciales que ese uid no puede leer (suele tener modo `0600` y pertenecer a su usuario en el host) se omite sin ninguna línea de log. En un host cuyo usuario no es ese uid no se descubre nada hasta que se dé a ese uid acceso de lectura a los archivos y a las carpetas superiores. |
| `DATA_DIR` | — | Directorio base para los archivos de estado del propio panel (`ui_prefs.sqlite`, `.dashboard_recovery`, `.sso_client_secret`). Por defecto, el directorio que contiene `DB_PATH`. |
| `ANTIGRAVITY_TOKEN_PATH` | — | Ruta adicional a un archivo de credenciales de Antigravity/Gemini. Se prueba después de las ubicaciones integradas del token independiente y antes de `oauth_creds.json`. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | — | Cliente OAuth usado para renovar cuentas de Google, cuando ni la conexión ni el login del host traen uno. |
| `ANTIGRAVITY_CLIENT_ID`/`_SECRET`, `GEMINI_CLI_CLIENT_ID`/`_SECRET` | — | Un par por herramienta, que prevalece sobre `GOOGLE_CLIENT_*`. En 9Router 0.6.5 los valores están en `open-sse/providers/registry/{antigravity,gemini-cli}.js`. |
| `MODULE` | `all` | Qué combos sincronizar: `all` (o `0003`) gestiona `arsenal-supreme`, `arsenal-fast`, `arsenal-offline`, `claudegravity-fallback` y `claudegravity-thinking`, más `arsenal-supremo` y `arsenal-rapido`, que se conservan para los clientes que todavía los piden; cualquier otro valor gestiona solo los dos `claudegravity-*`. Un combo suyo que ya se llame `arsenal-supreme` o `arsenal-fast` no se toca. Un modelo se conserva solo cuando su proveedor tiene una cuenta activa y aceptada (`ag` = Antigravity); `arsenal-offline` toma un modelo de la conexión local de Ollama (`ollama-local`). |

---

## Conectividad con el gateway

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `ROUTER_URL` | `http://127.0.0.1:20128` | URL base del gateway 9Router, usada por `/healthz` y por el botón **Probar conexión**. |
| `ROUTER_API_KEY` | *(vacía)* | Una clave del gateway, en claro, que se envía como bearer cuando el panel lee el catálogo de modelos (`/v1/models`). Si está definida, se usa en lugar de la clave leída de la base de datos del gateway, y nunca se registra ni se dibuja. Hace falta cuando el gateway guarda sus claves solo como hash o máscara: vea [Variantes del gateway](Gateway-Variants-es.md). |

---

## Sincronización y programación

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `SYNC_INTERVAL` | `300` | Segundos entre pasadas de sincronización. |
| `REFRESH_MARGIN` | `900` | Segundos de validez restante por debajo de los cuales se renueva un token. |
| `CRON_INTERVAL` | hereda `SYNC_INTERVAL` | Intervalo propio del programador, cuando quiere que difiera de la pasada de sincronización. |
| `CRON_ENABLED` | `1` | `0` desactiva por completo el programador automático. La sincronización solo ocurre entonces con un disparo manual (`--once`, el botón **Sincronizar ahora** o `POST /api/sync`). |
| `COMBOS_SYNC_ENABLED` | `1` | `0` deja los combos del gateway como están: el ciclo no inserta, actualiza ni elimina ninguno. Con `1`, un combo gestionado se escribe solo cuando cambian sus modelos o su tipo. |
| `CREDENTIAL_CHECK_ENABLED` | `1` | Pregunta a cada proveedor si todavía acepta la credencial guardada. `0` desactiva la comprobación en vivo y el panel pasa a informar `Sin verificar`. Una credencial que el gateway cifró en reposo nunca se envía, así que tampoco se comprueba. La credencial va solo a la dirección para la que está guardada: cuando esa dirección redirige, incluso a sí misma (`http` a `https`, una barra final), la clave no la sigue y la comprobación informa `unreachable` con `Redirected: the credential is not sent to another address`. Guarde la dirección final en la conexión. |
| `CREDENTIAL_CHECK_TIMEOUT` | `8` | Segundos permitidos por sonda de credencial. |

> **Un token solo se renueva dentro del margen.** Con los valores por defecto, un token al que le
> quedan 24 minutos *no* se renueva, porque 24 min > 15 min. Es el comportamiento correcto, no un
> fallo: el panel indica el motivo por conexión. Vea [Solución de problemas](Troubleshooting-es.md).

---

## Panel web

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `ENABLE_WEB_DASHBOARD` | `1` | `0` ejecuta el sincronizador headless, sin ningún servidor HTTP. |
| `WEB_HOST` | `0.0.0.0` | Interfaz de escucha **dentro** del contenedor. Mantenga el puerto publicado ligado a `127.0.0.1` en el host. |
| `WEB_PORT` | `9090` | Puerto interno. Idéntico en los tres sincronizadores; lo que cambia es el puerto publicado en el host (`9091` aquí, `9092` para OmniRTKSync, `9093` para LiteLlmRTKSync). |
| `ALLOWED_HOSTS` | *(vacía)* | Nombres adicionales a los que responde el panel, separados por comas (`*` acepta cualquiera). Las direcciones IP, los nombres sin punto y la dirección pública del inicio de sesión federado se aceptan siempre; cualquier otro `Host` recibe `421`. |
| `TRUSTED_PROXIES` | *(vacía)* | Proxies inversos cuyo `X-Forwarded-For` se cree, como direcciones o redes (`172.18.0.0/16`), para que el tope de intentos cuente al visitante y no al proxy. |

---

## Autenticación

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `DASHBOARD_USER` | `admin` | Usuario del panel. |
| `DASHBOARD_PASSWORD` | *(vacía)* | Contraseña del panel. Si se deja vacía, el primer inicio de sesión usa la credencial de recuperación generada en el primer arranque. |
| `DASHBOARD_RECOVERY_HASH` | generada | Credencial de emergencia: entre como `admin` con este valor como contraseña. Si no está definida, se genera un valor aleatorio en el primer arranque, se guarda con modo `0600` en `.dashboard_recovery` y nunca se registra. |

**Modo headless.** Definir `DASHBOARD_PASSWORD` convierte al entorno en la fuente de verdad
(`DASHBOARD_USER` por sí sola no): las credenciales guardadas desde la pantalla se ignoran, y cambiar
la contraseña desde el panel responde `409 Conflict`. Comente la variable para devolver el control
al panel.

Las reglas completas en [Autenticación](Authentication-es.md).

**Inicio de sesión federado.** Dos variables, y todo lo demás se configura desde la pantalla:

| Variable | Valor por defecto | Significado |
| :--- | :--- | :--- |
| `OIDC_CLIENT_SECRET` | *(vacía)* | Secreto de cliente de la aplicación OIDC. Si se define aquí, el entorno prevalece sobre el archivo que escribe la pantalla, y la pantalla bloquea el campo. Si se deja vacía, el panel guarda el secreto en `.sso_client_secret` con modo `0600`, junto a la credencial de recuperación. |
| `SSO_DISABLED` | `0` | `1` apaga el inicio de sesión federado sin tocar la base de datos: la vía de emergencia para volver a entrar cuando el proveedor de identidad está caído. |

Las reglas completas en [Inicio de sesión federado](Single-Sign-On-es.md).

---

## Logs

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `LOG_DIR` | `<DB_PATH dir>/logs` | Directorio de los archivos de log. Recurre a `~/.9rtksync/logs`. |
| `LOG_RETENTION_DAYS` | `30` | Días antes de purgar los archivos rotados. Mínimo `1`. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` o `ERROR`. |
| `LOG_TO_STDOUT` | `1` | `0` deja de replicar los eventos en el stdout del contenedor. |

Detalles en [Logs](Logging-es.md).

---

## Opciones de la línea de comandos

Las opciones de la línea de comandos tienen prioridad sobre el entorno en una ejecución:

```bash
9RTKSync --status  --db-path /path/to/data.sqlite
9RTKSync --once    --db-path /path/to/data.sqlite
9RTKSync --daemon  --db-path /path/to/data.sqlite --interval 60 --margin 1200 --port 9090
9RTKSync --daemon  --no-web
```

---

## Ejemplo totalmente headless

Sin panel, sin configuración interactiva, programador cada minuto, logs conservados 90 días:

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
# La imagen trae un HEALTHCHECK que sondea /healthz, que solo sirve el panel.
# Con el panel apagado, esa sonda nunca puede tener éxito y el contenedor se
# marca como unhealthy para siempre, lo que además impide que se cumpla
# cualquier `depends_on: service_healthy`. Desactive la comprobación junto con
# el panel:
healthcheck:
  disable: true
```
