# Panel

[English](Dashboard.md) | [Português (Brasil)](Dashboard-pt-BR.md) | Español

El panel se **genera en el servidor**. El HTML llega con los datos ya incrustados; el navegador nunca
consulta la base de datos SQLite, y la página funciona con JavaScript desactivado. jQuery y
Bootstrap solo aportan comodidad: modales, el desplegable y deshabilitar un botón tras pulsarlo.

Accesible en **http://localhost:9091** (puerto interno 9090), detrás de la pantalla de inicio de
sesión (vea [Autenticación](Authentication-es.md)).

---

## Disposición

| Sección | Qué muestra |
| :--- | :--- |
| Aviso de seguridad | Solo mientras no se haya definido una contraseña, en la pantalla o en `DASHBOARD_PASSWORD`. |
| Tarjetas de métricas | Conexiones totales, cuentas OAuth, claves de API, combos registrados. |
| Tarjeta del gateway | URL del gateway, estado HTTP, latencia, resumen de la base de datos, **Probar conexión**. |
| Tarjeta del programador | Estado, próxima ejecución, tokens renovados, último resultado, **Logs**. |
| Tabla de conexiones | Proveedor, nombre, tipo, salud, validez restante, última renovación y un botón **Detalles** que abre el modal de cada conexión. |
| Claves virtuales | Las claves que emitió el propio gateway (`apiKeys`), con la fecha de emisión y si el gateway todavía las acepta. El material de la clave nunca se lee ni se dibuja. |
| Modelos registrados | El catálogo que el gateway publica en `/v1/models`, sin los combos. El estado, la validez restante y la última renovación se **heredan** de la conexión que sirve cada modelo: un modelo no tiene salud propia. |
| Combos de resiliencia | Los combos registrados y su cascada de modelos. |

Las seis tarjetas debajo de las métricas son las mismas, en el mismo orden, en los tres paneles
RTKSync. Cuando este gateway no tiene datos para una de ellas, la tarjeta se queda y dice por qué.

El catálogo de modelos es la única tarjeta que viene de HTTP y no de SQLite: 9Router arma
`/v1/models` en el momento de la petición, a partir de su registro estático de proveedores más las
conexiones activas, así que no hay tabla que leer. La lectura se autentica con una clave que emitió
el propio gateway; sin ninguna clave activa, la tarjeta lo dice en lugar de afirmar que el catálogo
está vacío. Un gateway que guarda solo un hash de sus claves necesita `ROUTER_API_KEY`: vea
[Variantes del gateway](Gateway-Variants-es.md#el-catálogo-de-modelos-y-router_api_key).

---

## Actualización

Cada control es una petición HTTP real que redirige de vuelta a la página recién generada
(POST-Redirect-GET), así que lo que ve tras una acción es el estado nuevo, nunca uno en caché.

| Control | Efecto |
| :--- | :--- |
| **Sincronizar ahora** | Ejecuta un ciclo completo del programador (`POST /actions/cron`) y después informa qué cambió. |
| **Probar conexión** | Invalida la caché de 30 s de la sonda y llama de verdad al gateway. |
| **Configuración** | Abre la pantalla de inicio de sesión federado (`POST /actions/sso`), que pide la contraseña actual del panel además de la sesión. Vea [Inicio de sesión federado](Single-Sign-On-es.md). |

La página se sirve con `Cache-Control: no-store, must-revalidate`, así que recargar en el navegador
siempre llega al servidor.

---

## Diagnóstico de la renovación

Cada conexión dice por qué se renovó o no, en su modal **Detalles** (el botón al final de la fila):

| Diagnóstico | Significado |
| :--- | :--- |
| `Fuera del margen de 15 min: renovación prevista en ~9 min` | Sano. Al token todavía le falta mucho para expirar. |
| `Dentro del margen de 15 min: se renovará en el próximo barrido` | Toca renovar y se hará. |
| `Token expirado: se intentará renovar en el próximo barrido` | Ya venció: revise los logs del programador si persiste. |
| `Sin expiración registrada: se renovará en el próximo barrido` | El gateway no guardó ninguna expiración. |
| `La validez guardada no se puede leer` | El valor guardado no es una fecha; la fila muestra `Validez ilegible`. |
| `Clave estática: no expira, nada que renovar` | Proveedor de clave de API. |
| `Credencial cifrada por el gateway: solo se supervisa` | Fila con bóveda o cifrada en reposo. |
| `La instancia local respondió con 4 modelo(s)` | Proveedor local, accesible. |
| `La instancia local no respondió al catálogo de modelos` | Proveedor local caído. |

Para una clave estática o una instancia local, la columna **Última renovación** y el modal de
detalles muestran cuándo se registró por última vez el resultado de su comprobación
(`Resultado registrado`). Una clave se registra en cada comprobación. Una instancia local se registra
solo cuando cambia su resultado, así que la hora es la del último cambio, no la del último ciclo.

El margen viene de `REFRESH_MARGIN`.

---

## Logs del programador

**Logs** en la tarjeta del programador abre el historial por ciclo. Cada entrada se despliega en las
acciones que produjo ese ciclo: renovaciones, autorreparaciones, errores del proveedor. Un ciclo que
falló se marca en rojo, tanto en la lista como con un distintivo en el propio botón.

Un ciclo sin nada que hacer se muestra exactamente así, en lugar de una pantalla vacía sobre la que
haya que adivinar.

El historial en memoria guarda los últimos ciclos; el registro duradero es el log en archivo (vea
[Logs](Logging-es.md)).

---

## Idioma

Las instalaciones nuevas empiezan en **inglés**; **Português** y **Español** están en el menú de la
bandera. Una instalación actualizada desde la 1.1.0 en la que nadie había elegido idioma sigue en
portugués. La elección se guarda en `ui_prefs.sqlite`, una base de datos propia del sincronizador,
nunca en la del gateway; el navegador conserva una copia en una cookie y en su propio almacenamiento.
Una traducción que falte recurre al inglés.

---

## Proveedores locales

Una instancia de Ollama, vLLM o LM Studio se reconoce como **Local**, incluso con una clave de API de
fachada, y su fila muestra el `baseUrl` y los modelos que la instancia sirve realmente, descubiertos
mediante `/api/tags` o `/v1/models`.

Una conexión es **Local** cuando su `baseUrl` es uno de estos:

- `localhost`, `127.0.0.1`, `0.0.0.0`, `::1`, `host.docker.internal` o un nombre `.local`;
- un nombre de host de una sola palabra, como un servicio de Docker (`http://ollama:11434`), cuando
  la conexión no lleva clave ni token. Si lleva alguno, la conexión se comprueba como cualquier otra
  clave.

Cualquier otra dirección, incluida una IP de la LAN, no se sondea: la fila queda como `Desconocido`,
a menos que la prueba del propio gateway la haya marcado activa, y el log dice por qué.

Una instancia que deja de responder muestra el distintivo **Inaccesible**, en lugar de darse por
sana.

---

## Seguridad

Nunca se dibuja ningún access token, refresh token ni clave de API. Publique el puerto solo en
`127.0.0.1`; vea [Autenticación](Authentication-es.md#endurecimiento).

---

## Endpoints JSON

Se mantienen para automatización; el propio panel no los usa.

| Endpoint | Método | Propósito |
| :--- | :--- | :--- |
| `/healthz` | GET | Sonda de salud sin autenticación: `200 OK`, `503 DATABASE_NOT_READY` o `503 ROUTER_SERVICE_UNREACHABLE`. [Qué significa cada una](Troubleshooting-es.md#healthz-responde-503). |
| `/api/status` | GET | Estado completo en JSON. `status` es siempre `online`; `gatewayReachable` es `true`, `false`, o `null` cuando no hay ninguna dirección de gateway configurada. |
| `/api/cron-status` | GET | Estado e historial del programador. |
| `/api/sync` | POST | Dispara una pasada de sincronización. |
| `/api/cron-run` | POST | Dispara un ciclo del programador. |
