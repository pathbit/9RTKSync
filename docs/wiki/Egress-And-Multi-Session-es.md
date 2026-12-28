# Varias sesiones en una cuenta: desde dónde sale el tráfico

[English](Egress-And-Multi-Session.md) | [Português (Brasil)](Egress-And-Multi-Session-pt-BR.md) | Español

Los proveedores permiten que una cuenta mantenga varias sesiones simultáneas. Lo que causa
problemas no es el número de sesiones, sino **cómo se ven desde fuera**. Cuando un gateway reparte
muchas cuentas a través de una sola máquina, todas muestran la misma dirección de origen, y ese
patrón es lo que llama la atención.

Esta página documenta lo que **9Router** ya le da para controlarlo y lo que el sincronizador muestra
al respecto. Cada campo de abajo se leyó de la imagen `decolua/9router` en ejecución y de su código:
`src/lib/network/connectionProxy.js` y `open-sse/utils/proxyFetch.js`. Nada de esto es una
afirmación sobre la política de ningún proveedor, que no podemos verificar y no repetimos.

---

## Qué modela 9Router

Los endpoints de salida están en la tabla **`proxyPools`** y la vinculación está **dentro de la
conexión**, bajo `providerSpecificData`:

| Campo | Qué hace |
| --- | --- |
| `proxyPoolId` | Por qué pool sale esta conexión. El literal `"__none__"` significa *desactivado explícitamente*. |
| `connectionProxyEnabled` | El interruptor heredado por conexión. |
| `connectionProxyUrl` | La dirección heredada por conexión, usada cuando no se resuelve ningún pool. |
| `connectionNoProxy` | Hosts a los que se llega directamente, sin pasar por el proxy. |

### Cómo se elige realmente la dirección

`resolveConnectionProxyConfig()` decide en este orden:

1. **`proxyPoolId` definido y el pool es utilizable**: la fila del pool debe tener
   `isActive === true` *y* un `proxyUrl` no vacío. Gana la URL del pool.
2. **En caso contrario recurre a los campos heredados** de la conexión
   (`connectionProxyEnabled` + `connectionProxyUrl`).
3. **En caso contrario, ningún proxy**: la petición sale por la dirección del propio host.

Dos consecuencias que conviene conocer antes de confiar en esto:

> **Un pool inactivo, eliminado o con `proxyUrl` vacío no se usa.**
> Sin `strictProxy`, la conexión recurre en silencio a los campos heredados, y si están vacíos, esa
> cuenta vuelve a compartir la dirección del host. En 9Router 0.6.5, una conexión vinculada a un pool
> inactivo con `strictProxy` activado respondió `503`, `Proxy required but none resolved`. Vincular
> un pool no basta: el pool tiene que ser utilizable.

> **Los pools de tipo `vercel`, `cloudflare` o `deno` no son proxies HTTP.** Son relés que se aplican
> reescribiendo la URL base, y el resolutor devuelve a propósito `connectionProxyEnabled: false` para
> ellos, exponiendo la dirección como `vercelRelayUrl`. En el momento de la petición tiene prioridad
> sobre la vía del proxy.

### `strictProxy`: la diferencia entre aislamiento y mejor esfuerzo

Cada pool tiene una marca `strictProxy`, que decide qué pasa cuando el proxy falla:

- **`strictProxy: true`**: la petición falla: `Proxy required but failed`.
- **`strictProxy` sin definir o false**: `proxyFetch` registra un aviso y **reintenta la petición
  directamente**, sin el proxy.

Ese recurso es el que deshace todo el arreglo: la cuenta que usted aisló sale por la dirección del
host ante el primer tropiezo de red, y el único rastro es un `console.warn` en el log del gateway.
**Si el objetivo de la vinculación es mantener las cuentas separadas, active `strictProxy` en el
pool.**

Medido en 9Router 0.6.5, se cumplieron las dos cosas: con la marca activada y el proxy detenido, el
chat respondió `503` y el proveedor no vio ninguna petición; con ella desactivada, el chat se sirvió
en directo. Un pool cuya prueba falló quedó inactivo, y desde entonces un pool sin la marca salía en
directo aun con el proxy otra vez sano. La medición está en
[Pruebas de salida de red](Egress-Testing-es.md).

### Cómo configurarlo

Con las pantallas y la API del propio 9Router; el sincronizador nunca escribe aquí:

1. Registre cada salida como un pool, con su `proxyUrl` e `isActive` activado.
2. Active `strictProxy` en el pool, salvo que prefiera filtrar antes que fallar.
3. En la conexión, defina `providerSpecificData.proxyPoolId` con ese pool.
4. Dé a cada cuenta su **propio** pool. Dos cuentas en un pool comparten dirección, que es la
   situación de la que intenta salir.

Verificación, sin salir de la máquina:

```sql
SELECT c.name AS account,
       CASE
         WHEN COALESCE(NULLIF(json_extract(c.data,'$.providerSpecificData.proxyPoolId'),''),'__none__') = '__none__'
           THEN CASE WHEN json_extract(c.data,'$.providerSpecificData.connectionProxyEnabled') = 1
                      AND NULLIF(json_extract(c.data,'$.providerSpecificData.connectionProxyUrl'),'') IS NOT NULL
                     THEN 'legacy (URL on the connection)'
                     ELSE 'SHARED (leaves through the host)' END
         WHEN p.id IS NULL   THEN 'pool missing -> SHARED'
         WHEN p.isActive = 0 THEN 'pool inactive -> not used'
         WHEN NULLIF(json_extract(p.data,'$.proxyUrl'),'') IS NULL
                             THEN 'pool has no URL -> not used'
         ELSE 'bound'
       END AS situation
FROM providerConnections c
LEFT JOIN proxyPools p
       ON p.id = json_extract(c.data,'$.providerSpecificData.proxyPoolId')
ORDER BY c.name;
```

Toda fila que diga `SHARED` sale por la misma dirección que las demás.

---

## Qué muestra el sincronizador

El panel muestra la vinculación en **solo lectura**, por conexión:

- **salida propia**: la cuenta tiene su propio pool, y el panel lo nombra;
- **comparte la dirección del gateway con N cuentas**: no hay vinculación utilizable. El aviso solo
  aparece a partir de la **segunda** cuenta en esa situación: una cuenta sola es la única dueña de
  esa dirección, y no hay nada que señalar;
- **salida desconocida**: la instalación es anterior a los campos de proxy.

El sincronizador nunca crea, edita ni elimina un pool o una vinculación. Lee y le dice lo que
encontró. El enrutamiento sigue siendo del gateway, el único componente que puede aplicarlo de
verdad a una petición.

---

## El gateway hermano, para comparar

[OmniRTKSync](https://github.com/pathbit/OmniRTKSync) documenta la misma idea para OmniRoute, que la
guarda de otra forma: un `proxy_registry` de endpoints, una tabla `proxy_assignments` que los vincula
por `scope` (`global`, `provider`, `account`) y una fila `proxy_scope_rotation` por scope. Allí, un
único proxy en `scope='account'` fija la dirección de esa cuenta. Mismo principio, otro
almacenamiento: vea la copia de esta página en ese repositorio.

---

## Tailscale: qué resuelve y qué no

Tailscale es una forma de *obtener* direcciones de salida; no sustituye a la vinculación anterior.

- Un **exit node** da al host del gateway una dirección de salida estable, la del nodo. Útil cuando
  quiere una dirección conocida y estable en lugar de la que le asigne su proveedor de internet. Pero
  es **una sola dirección para todo el host**: con varias cuentas en un gateway, todas la siguen
  compartiendo. Un exit node por sí solo no separa cuentas.
- **Varios exit nodes** sí las separan, pero solo si cada cuenta está vinculada a uno distinto, y esa
  vinculación es exactamente el `proxyPoolId` de arriba. Tailscale aporta las direcciones; 9Router
  decide qué cuenta usa cuál.
- `--advertise-exit-node` y `--exit-node` son ajustes por host. Para enrutar por cuenta sigue
  haciendo falta un endpoint HTTP/SOCKS por nodo, registrado como su propio pool igual que cualquier
  otra salida.

Lo mismo vale para cualquier proveedor de direcciones: un VPS, un proxy residencial, un segundo
enlace. Lo que separa las cuentas es la vinculación por cuenta, no la tecnología que produjo la
dirección.

### Valores razonables por defecto

- Una salida por cuenta cuando varias cuentas del mismo proveedor viven en un mismo gateway.
- `strictProxy` activado, para que un proxy caído falle a la vista en lugar de filtrar.
- Prefiera **la estabilidad a la rotación** en una cuenta con nombre: una cuenta cuya dirección
  cambia cada pocos minutos parece menos una persona, no más.
- Mantenga la salida y la cuenta en la misma región cuando el proveedor sea sensible a la región.
