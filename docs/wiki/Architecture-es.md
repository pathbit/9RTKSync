# Arquitectura

[English](Architecture.md) | [Português (Brasil)](Architecture-pt-BR.md) | Español

9RTKSync es un sidecar. Comparte el archivo SQLite de 9Router a través de un volumen Docker y repara
el estado que el gateway guarda sobre sus propias conexiones.

```
        ┌───────────────────────────────┐
        │  home del host (solo lectura) │
        │  ~/.gemini, ~/.config/…       │
        └───────────────┬───────────────┘
                        │ descubrimiento
                        ▼
 ┌────────────┐   ┌───────────┐  vol. compartido  ┌──────────────┐
 │  navegador │──►│ 9RTKSync  │◄─────────────────►│ data.sqlite  │
 │  :9091     │   │  :9090    │                   │ providerConn │
 └────────────┘   └─────┬─────┘                   └──────▲───────┘
                        │ sonda HTTP                     │
                        ▼                                │
                  ┌───────────┐                          │
                  │  9Router  │──────────────────────────┘
                  │  :20128   │
                  └───────────┘
```

---

## Módulos

| Módulo | Responsabilidad |
| :--- | :--- |
| `cli.py` | Lectura de argumentos, arranque del logging y de la credencial de recuperación, puntos de entrada. |
| `daemon.py` | `SyncEngine.sync_all()`: una pasada completa por todas las conexiones. |
| `cron.py` | Programador en segundo plano; guarda el historial de cada ciclo con las acciones que produjo. |
| `gateway.py` | Todo lo que sabe qué guarda ESTE gateway y dónde: lecturas y escrituras SQLite sobre `providerConnections` y `combos`, el catálogo de modelos por HTTP y la función `load_dashboard_data()`. |
| `identity.py` | El único archivo que puede diferir de los paneles hermanos: nombre, gateway, paleta, icono, puertos, nombres de cookies. |
| `models.py` | `ConnectionRecord` y sus propiedades derivadas (`is_oauth`, `is_local`, `remaining_seconds`, `health_status`). |
| `normalizer.py` | Autorreparación del formato de las credenciales y limpieza de bloqueos vencidos. |
| `discovery.py` | Busca credenciales de proveedores en el sistema de archivos del host. |
| `providers/` | Un handler por familia de credenciales: Google, OAuth genérico, clave de API, local. |
| `combos.py` | Mantiene registrados los combos de respaldo; un combo se escribe solo cuando cambió, y `COMBOS_SYNC_ENABLED=0` lo desactiva. |
| `web.py` | Servidor HTTP, rutas, acciones. |
| `render.py` | Generación del HTML en el servidor. |
| `i18n.py`, `prefs.py` | Idioma de la interfaz y su persistencia en SQLite. |
| `auth.py`, `logs.py` | Reglas de credenciales y el log persistente en archivo. |
| `legacy.py` | Rutas, campos de formulario, parámetros de consulta y etiquetas de log antiguos que todavía se aceptan. |

---

## Una pasada de sincronización

`SyncEngine.sync_all()` primero rechaza una base de datos que no puede usar (vea
[Variantes del gateway](Gateway-Variants-es.md#gateways-no-compatibles-o-que-no-se-pueden-usar)).
Después, por cada conexión:

1. **Autorreparar el formato.** `normalize_connection_data()` reescribe como texto ISO 8601 con
   milisegundos y `Z` un `expiresAt` guardado como número, cadena numérica o texto sin zona horaria,
   lo deriva de `expiresIn` cuando falta, descarta un `rateLimitedUntil` vencido (y pone
   `backoffLevel` a cero) y elimina las entradas `modelLock_*` vencidas. Un bloqueo en curso no se
   toca.
2. **Elegir un handler.** Gana el primer provider cuyo `can_handle()` coincida. Una conexión cuya
   credencial el gateway cifró en reposo no recibe ninguno: solo se supervisa.

   | Handler | Coincide con |
   | :--- | :--- |
   | `GoogleProvider` | Antigravity, Gemini CLI |
   | `GenericOAuthProvider` | Claude, Copilot, Codex, Kiro, Windsurf y otras familias OAuth |
   | `ApiKeyProvider` | Claves de API estáticas |
   | `LocalProvider` | Ollama, vLLM, LM Studio, compatibles con OpenAI, cualquier `baseUrl` local |

3. **Renovar o sondear.** `GoogleProvider` renueva cuando la validez restante baja de
   `REFRESH_MARGIN`, cuando la conexión trae un error o cuando hay un bloqueo por límite de tasa en
   curso; en ese último caso como mucho una vez por hora, y la renovación deja el bloqueo en su
   sitio. `GenericOAuthProvider` renueva dentro del margen cuando la conexión trae un `clientId` y se
   conoce el endpoint de token; si no, sigue al mando la renovación del propio gateway.
   `LocalProvider` consulta el catálogo de modelos de la instancia. `ApiKeyProvider` pregunta al
   proveedor si la clave todavía se acepta.
4. **Escribir de vuelta.** Solo cuando algo cambió, y solo mientras la fila siga conteniendo lo que
   se leyó al inicio del ciclo: una fila que el gateway reescribió entretanto queda para el
   siguiente.

Una fila que no se puede leer o tratar se notifica y no detiene el ciclo para las demás.

Los combos de respaldo se sincronizan dos veces: antes de la primera conexión, a partir de lo que la
base de datos contiene en ese momento, y después de la última, de modo que una cuenta rechazada en un
ciclo sale de los combos en ese mismo ciclo.

Cada acción se registra dos veces: en el log en archivo y en la entrada del ciclo que muestra el
botón **Logs** del panel.

---

## Descubrimiento de credenciales en el host

`HostDiscoveryEngine` recorre el montaje de solo lectura del host en busca de archivos de
credenciales de proveedores: tokens de Antigravity y Gemini CLI en `~/.gemini/` y
`~/.config/antigravity/`, más cualquier ruta indicada en `ANTIGRAVITY_TOKEN_PATH`. Un refresh token
más reciente encontrado en el host se promueve a la conexión del gateway de la misma cuenta (mismo
correo o mismo refresh token), que es lo que permite que un `gemini auth login` local repare una
cuenta desactualizada del gateway. Un login de Antigravity no se usa para una cuenta de Gemini CLI,
ni al revés. Una clave de API del host se compara y se notifica, nunca se escribe.

---

## Compatibilidad con el formato del gateway

El sincronizador y el gateway comparten una base de datos, así que deben coincidir en la forma de los
valores. Importan dos convenciones:

- **`expiresAt`.** 9Router guarda el estado de la conexión en una columna JSON `data`. 9RTKSync
  escribe texto ISO 8601 con milisegundos y `Z`, la forma que leen todas las variantes probadas: las
  reescrituras en Go y Rust solo leen texto RFC 3339 y dejan de renovar una fila cuya expiración es
  un número.
- **`testStatus`.** `"ok"` y `"active"` se leen ambos como sanos; `"active"` es el que dispara el
  restablecimiento del estado de salud del propio gateway. Una clave que el proveedor rechazó se
  escribe como `error`, la palabra que escribe la prueba de conexión del propio gateway; una
  instancia local que no respondió se escribe como `unreachable`; lo que encontró la sonda va en
  `credentialState`, que solo lee el sincronizador. Medido en 9Router 0.6.5: las peticiones de chat
  siguen llegando a una cuenta en `error`, pero sus modelos salen de la parte activa de
  `/v1/models`, y por eso la sonda local, que se ejecuta desde la red del sincronizador, no lo
  escribe. Leído en el código, no medido: 9RouterX y 9router-rs no eligen cuentas por `testStatus`;
  9router-go aparta solo el valor exacto `reauth_required`.

El proyecto hermano apunta a un esquema relacional donde el mismo campo es una columna TEXT, y las
reglas son distintas. Equivocarse aquí desactiva en silencio la renovación proactiva del gateway:
vea [Correcciones upstream](Upstream-Fixes-es.md).

---

## Capa web

- `ThreadingHTTPServer` con `daemon_threads`, para que una petición lenta no bloquee la sonda de
  salud.
- La sonda del gateway se guarda en caché 30 s, así que `/healthz` no cuesta una llamada HTTP saliente
  cada vez.
- Las desconexiones del cliente (`BrokenPipe`, `ConnectionReset`, `ConnectionAborted`) se ignoran;
  los errores reales siguen llegando al handler por defecto.
- `render.py` construye cada página con los datos ya incrustados: la base de datos nunca sale del
  proceso del servidor.
- Las acciones son POST-Redirect-GET bajo `/actions/*`.

---

## Estado que pertenece al sincronizador

Se escribe junto a la base de datos (o en `DATA_DIR`), nunca dentro del esquema del gateway:

| Archivo | Contenido |
| :--- | :--- |
| `ui_prefs.sqlite` | Idioma de la interfaz, credenciales definidas desde la pantalla (con hash), configuración del inicio de sesión federado. |
| `.dashboard_recovery` | Hash de emergencia, modo `0600`. |
| `.sso_client_secret` | Secreto de cliente OIDC escrito en la pantalla, modo `0600`. |
| `.dashboard_auth.json` | Lo dejaron versiones anteriores; se lee hasta el siguiente cambio de contraseña y entonces se elimina. |
| `logs/9rtksync.log` | Log persistente con rotación. |
