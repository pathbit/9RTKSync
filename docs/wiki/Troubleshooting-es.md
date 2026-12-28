# Solución de problemas

[English](Troubleshooting.md) | [Português (Brasil)](Troubleshooting-pt-BR.md) | Español

Síntomas concretos, qué significan en realidad y qué hacer.

---

## "El cron se ejecutó varias veces y nunca renovó el token de Antigravity"

**Normalmente no es un error.** Un token solo se renueva cuando su validez restante baja de
`REFRESH_MARGIN` (por defecto 900 s = 15 min). Una conexión que muestra *24 min* restantes se deja
correctamente como está: renovar antes quemaría rotaciones de refresh token para nada.

El panel lo indica por conexión, en **Diagnóstico de la renovación** dentro del modal de detalles (el
botón al final de la fila de la conexión):

> Fuera del margen de 15 min: renovación prevista en ~9 min

**Cuándo *sí* es un problema:** el diagnóstico dice otra cosa.

| Diagnóstico | Significado | Acción |
| :--- | :--- | :--- |
| `Sin expiración registrada` | La conexión no tiene `expiresAt`. | Se renovará en el próximo barrido; si persiste, compruebe que el gateway escribió el campo. |
| `La validez guardada no se puede leer` | `expiresAt` contiene un valor que no es una fecha. | Corríjalo en el gateway o vuelva a conectar la cuenta. |
| `Token expirado` | Toca renovar, pero no ha tenido éxito. | Abra **Logs** en la tarjeta del programador: el ciclo que falla lleva el error del proveedor. |
| `La instancia local no respondió al catálogo de modelos` | El Ollama/vLLM local está caído. | Compruebe la instancia y su `baseUrl`. |

Si quiere que la renovación ocurra antes, amplíe el margen en lugar de acortar el intervalo:

```
REFRESH_MARGIN=1800     # renueva durante los últimos 30 minutos
```

---

## El Ollama local aparece, pero sin sus modelos

La conexión se clasifica como **Local** y se sondea en `/api/tags` y `/v1/models`. Si la lista de
modelos está vacía:

- La conexión no tiene `baseUrl`: el gateway lo guarda en el registro del proveedor; compruébelo en la
  interfaz de 9Router.
- El contenedor no llega a la instancia del host. Desde dentro del contenedor, `localhost` es el
  contenedor, no su máquina. Use `host.docker.internal` (Docker Desktop), o el nombre del servicio si
  la instancia se ejecuta en Docker en la misma red. Una dirección IP de la LAN no se reconoce como
  local, así que no se sondea (vea [Proveedores locales](Dashboard-es.md#proveedores-locales)).
- La instancia exige una clave de API que la conexión no lleva.
- La instancia responde con una redirección (`http` a `https`, una barra final) y exige una clave. La
  clave se envía solo a la dirección guardada, nunca al destino de la redirección, y el mensaje
  termina con `after a redirect: the key is not sent to the address the instance pointed at`. Guarde
  la dirección final como `baseUrl`.

Una instancia local que no responde muestra el distintivo **Inaccesible**, a propósito, para que una
instancia muerta no se informe en silencio como sana.

---

## El panel muestra datos antiguos

La página se genera en el servidor y se sirve con `Cache-Control: no-store`, así que recargarla
siempre vuelve a leer la base de datos.

Si los números siguen pareciendo erróneos, puede que el sincronizador no esté escribiendo en
absoluto: revise [`GET /healthz`](#healthz-responde-503).

---

## Olvidé la contraseña del panel

Entre con el usuario `admin` y la **credencial de recuperación** como contraseña. El valor nunca se
escribe en el log; está en disco, en `DATA_DIR` o junto a `DB_PATH` cuando `DATA_DIR` no está
definida:

```bash
docker exec 9rtk-sync cat /app/data/db/.dashboard_recovery
```

Para fijar el suyo en lugar de depender del generado, defina `DASHBOARD_RECOVERY_HASH` en el
`environment` del servicio y recree el contenedor. Vea [Autenticación](Authentication-es.md).

---

## Cambiar la contraseña desde el panel responde `409 Conflict`

El servicio está en modo headless: `DASHBOARD_PASSWORD` está definida en el entorno, lo que convierte
al entorno en la fuente de verdad. Cámbiela allí y reinicie, o coméntela para devolver el control al
panel.

---

## `/healthz` responde 503

| Respuesta | Significado |
| :--- | :--- |
| `200 OK` | El archivo de `DB_PATH` es una base de datos de 9Router, este proceso puede leerla y escribirla, y el gateway responde. |
| `503 DATABASE_NOT_READY` | El archivo todavía no existe, no es una base de datos de 9Router o este usuario no puede leerlo y escribirlo. Se comprueba primero. |
| `503 ROUTER_SERVICE_UNREACHABLE` | La base de datos está bien y `ROUTER_URL` no responde, o responde con un estado HTTP de 500 o superior. La sonda se conserva 30 s. |

El cuerpo no dice cuál es la causa. `docker exec 9rtk-sync 9RTKSync --status` la imprime y sale con
`1`. Cuando se rechazó la base de datos, cada ciclo escribe además la causa en el log como una línea
`[ERROR]`. Un stack recién levantado responde `DATABASE_NOT_READY` hasta que el gateway crea su base
de datos.

---

## `No access to the gateway database ...`

**Causa:** el sincronizador se ejecuta con un uid que no puede leer y escribir el archivo del
gateway. El mensaje nombra ambos: `this process runs as uid:gid 1000:1000 and /app/data/db belongs to 10001:10001`.
**Solución:** ponga el uid:gid del propietario en la línea `user:` del servicio `9rtk-sync` y monte el
volumen de datos en lectura y escritura. Los valores de cada gateway en
[Variantes del gateway](Gateway-Variants-es.md#qué-configurar).

---

## `... is not a 9Router database`

**Causa:** `DB_PATH` apunta a un archivo que no es el del gateway: la base de datos de otro proyecto,
o una sin la tabla `providerConnections` o sin una de sus columnas. No se escribe nada en ella.
**Solución:** apunte `DB_PATH` al `data.sqlite` del gateway (`/app/data/db/data.sqlite` en el ejemplo;
otros gateways en [Variantes del gateway](Gateway-Variants-es.md#qué-configurar)).

---

## `No SQLite database at ..., and .../db.json exists`

**Causa:** el gateway guarda su estado en un archivo JSON: n9router lo hace, y 9Router también lo
hacía antes de pasar a SQLite. **Solución:** ninguna en el sincronizador, que solo funciona con el
almacén SQLite; use un gateway de la tabla de
[Variantes del gateway](Gateway-Variants-es.md#compatibilidad). Un gateway que todavía está migrando
se recoge en el ciclo siguiente.

---

## `Recovery credential generated ..., but it could not be saved`

**Causa:** este proceso no puede escribir en la carpeta de los archivos propios del sincronizador
(`DATA_DIR`, o la carpeta de `DB_PATH`), normalmente junto con `No access to the gateway database`. La
credencial vale solo hasta que termina el proceso y no se puede leer en ninguna parte.
**Solución:** corrija la línea `user:` como arriba, o apunte `DATA_DIR` a una carpeta en la que este
proceso pueda escribir, o fije su propio valor con `DASHBOARD_RECOVERY_HASH`.

---

## La tarjeta Modelos registrados dice que el gateway no tiene ninguna clave activa

**Causa:** el gateway entrega su catálogo de modelos solo a una clave que él emitió, y su base de
datos no tiene ninguna que se pueda enviar: ninguna clave activa, o solo un hash o una máscara de cada
una.
**Solución:** cree una clave en el gateway; cuando el gateway guarda solo el hash, defina
`ROUTER_API_KEY` con una clave en claro. Qué gateways lo necesitan:
[Variantes del gateway](Gateway-Variants-es.md#el-catálogo-de-modelos-y-router_api_key).

---

## No se escriben los archivos de log

El log en archivo es de mejor esfuerzo: el sincronizador nunca se niega a arrancar por él. Al arrancar
verá:

```
[LOG] Log file unavailable in /app/logs: [Errno 13] Permission denied: '/app/logs/9rtksync.log'
```

Corrija los permisos del volumen, o apunte `LOG_DIR` a un sitio en el que se pueda escribir. Los
eventos siguen yendo a stdout mientras `LOG_TO_STDOUT=1`.

---

## Los sincronizadores se pelean por el mismo puerto

Escuchan en el **9090 dentro de su propio contenedor** por diseño. Solo difiere el puerto publicado en
el host: `9091` para 9RTKSync, `9092` para OmniRTKSync, `9093` para LiteLlmRTKSync. Si cambió
`WEB_PORT`, cámbielo solo en un contenedor: no hay motivo para que los puertos internos difieran.

---

## El gateway sigue omitiendo conexiones

Dos causas distintas que conviene distinguir:

- **Bloqueo por límite de tasa vencido.** El sincronizador elimina las entradas `rateLimitedUntil` y
  `modelLock_*` una vez vencidas, y pone `backoffLevel` a cero junto con la primera. Busque en
  **Logs** del programador `Expired rateLimitedUntil lock successfully cleared`. Un bloqueo en curso
  es la espera del gateway: se queda hasta que vence, y renovar el token no lo levanta.
- **Un error de interpretación del lado del gateway.** Los dos gateways upstream tenían un error por
  el que una expiración de credencial con ciertas formas desactivaba en silencio su propia renovación
  proactiva. Vea [Correcciones upstream](Upstream-Fixes-es.md).
