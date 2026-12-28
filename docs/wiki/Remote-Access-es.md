# Acceso remoto: túnel, Tailscale y qué va primero

[English](Remote-Access.md) | [Português (Brasil)](Remote-Access-pt-BR.md) | Español

Llegar al gateway desde otra máquina (su portátil fuera de casa, un compañero, un teléfono) tiene
tres respuestas habituales. Se diferencian en quién puede llegar hasta usted, y el orden en que
activa las cosas decide si eso es seguro.

> **Esta página trata de ENTRAR.** Sacar el tráfico por una dirección elegida, para que cada cuenta
> tenga su propia IP de origen, es otro problema con otra respuesta: vea
> [Salida de red y multisesión](Egress-And-Multi-Session-es.md). Tailscale aparece en las dos páginas
> haciendo dos trabajos sin relación.

---

## Léalo antes de activar nada

Los stacks de este repositorio no definen `REQUIRE_API_KEY` ni `REQUIRE_LOGIN`: en 9Router 0.6.5
**no cambian nada**. El gateway se arrancó con ellas en `false`, en `true`, mezcladas y ausentes, y
respondió igual a todas las peticiones; ninguno de los dos nombres aparece en ningún archivo de su
imagen. Lo que decide es un par de ajustes del propio gateway, `requireLogin` y `requireApiKey`,
guardados en su base de datos y ambos activados en un volumen nuevo: el gateway de estos stacks
arranca exigiendo inicio de sesión y clave.

Lo que sigue se midió en esa versión, desde un segundo contenedor en la red del gateway, que es donde
están los perfiles `tunnel` y `tailnet` del compose de ejemplo, y desde dentro del propio espacio de
red del gateway:

1. **Mantenga `requireApiKey` activado.** Los endpoints de inferencia (`/v1`, `/v1beta`, `/codex`,
   `/responses` y sus formas `/api`) los llaman sus herramientas de programación sin sesión del
   panel, así que la clave es su cerradura. Al segundo contenedor le respondieron `401`,
   `API key required for remote API access`, sin una clave válida; con `requireApiKey` desactivado,
   el loopback del propio gateway se sirvió sin ninguna. Antes de exponer la dirección, ponga además
   delante del gateway algo que autentique primero (una tailnet, Cloudflare Access, el proxy inverso
   de la Opción 3; ninguno se inició aquí): **quien llegue a un gateway sin protección puede gastar
   sus cuentas**.
2. **Con `requireLogin` desactivado, la superficie de administración del gateway queda abierta.** Sus
   `/api/settings`, `/api/keys`, `/api/providers` y el resto de rutas de administración del gateway
   respondieron `401` sin sesión *solo mientras `requireLogin` estaba activado*. Desactivado,
   respondieron `200` al segundo contenedor, y el `POST /api/keys` del gateway le dio una clave que
   el chat luego aceptó: **cualquiera que llegue a la dirección puede gastar sus cuentas**.
3. **`INITIAL_PASSWORD` hace de suplente hasta que el gateway tiene una contraseña propia.** Un
   gateway nuevo aceptó el valor de `INITIAL_PASSWORD` en su inicio de sesión y siguió informando
   `hasPassword: false`. La página Profile de su panel guarda una contraseña mediante el
   `PATCH /api/settings` del gateway; una vez que esa llamada guardó una, el valor de
   `INITIAL_PASSWORD` se rechazó, también después de recrear el contenedor.

El panel de 9Router advierte sobre el tercer punto en su página Endpoint & Key. Mientras no haya
ninguna contraseña guardada, que es como arrancan estos stacks, la compilación de la 0.6.5 muestra
este texto en un aviso ámbar, y los botones `Enable` de sus filas de túnel responden
`Security required:` más el mismo texto en lugar de iniciar nada (leído en los archivos de la imagen;
aquí no se dibujó la página):

> *Change the default dashboard password before activating the tunnel.*

Con `requireLogin` desactivado el texto pasa a ser *Enable "Require login" and set a custom password
before activating the tunnel.*

Así que el orden no es una preferencia:

```
1. una contraseña guardada en la página Profile del gateway
2. Require login (Profile) y Require API key (Endpoint & Key) activados los dos
3. una clave para sus herramientas (Endpoint & Key, API Keys)
4. solo entonces, el túnel o Tailscale
```

El paso 2 es una comprobación en un volumen nuevo, donde ambos ya están activados; un volumen usado
antes conserva lo que se guardó en él. Los mismos dos interruptores son el `PATCH /api/settings` del
gateway con una sesión (`{"requireLogin":true}`, `{"requireApiKey":true}`): un cambio se aplicó a la
petición siguiente y sobrevivió a un reinicio.

---

## Ejecútelos como perfiles de Compose

Los botones `Enable` de las filas `Tunnel` y `Tailscale` del panel del gateway actúan dentro del
contenedor del gateway, y nada en el archivo compose lo registra. La imagen de 9Router 0.6.5 no trae
`cloudflared` ni `tailscale`: descarga `cloudflared` en la carpeta de datos, y la instalación de
Tailscale llama a `curl` y `sudo`, que tampoco están en la imagen (leído en los archivos de la
imagen; no se pulsó ninguno de los dos botones). El compose de ejemplo declara ambos como servicios
opcionales:

```bash
docker compose -f docker-compose.example.yml --profile tunnel up -d    # URL pública a través de Cloudflare
docker compose -f docker-compose.example.yml --profile tailnet up -d   # solo su tailnet
```

Sin `--profile` no arranca ninguno. Siga antes el orden de arriba. Para esta página no se ejecutó
ninguno de los dos perfiles.

**Cloudflare.** Sin `TUNNEL_TOKEN` en `.env`, el servicio inicia un túnel rápido hacia el gateway, y
la dirección está en el log:

```bash
docker logs 9rtk-tunnel 2>&1 | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com'
```

Esa dirección es nueva en cada arranque y pública para quien la tenga: sirve para una demo, no para
el uso diario. Con `TUNNEL_TOKEN` (un túnel con nombre creado en Cloudflare) la dirección es estable,
el destino es el configurado en el túnel y puede poner delante Cloudflare Access, que autentica antes
de que la petición llegue al gateway.

**Tailscale.** Cree una clave efímera en <https://login.tailscale.com/admin/settings/keys>, para que
el nodo salga de su tailnet cuando muera el contenedor, póngala en `.env` como `TS_AUTHKEY`, inicie
el perfil y lea el nombre del nodo:

```bash
docker exec 9rtk-tailnet tailscale status
```

El nodo se une a la tailnet y no publica ni el gateway ni el panel. Para tener en ella una dirección,
use la [Opción 2](#opción-2--tailscale-la-preferible).

---

## Opción 1 — túnel de Cloudflare (integrado en 9Router)

La tarjeta **API Endpoint** del panel, en la página Endpoint & Key, tiene una fila `Tunnel` con un
botón `Enable`. En el código de 9Router 0.6.5 descarga `cloudflared` en la carpeta de datos del
gateway, inicia un túnel rápido de Cloudflare y muestra una dirección pública
`https://…trycloudflare.com` que llega a su gateway sin abrir ningún puerto en su router. Aquí no se
inició. Lo que se midió es la barrera que tiene delante: el `/api/tunnel/enable` del gateway
respondió `403`, `Local only: CLI token required`, a un segundo contenedor incluso con una sesión
válida, y dejó pasar una petición solo desde dentro del propio espacio de red del gateway. No se
midió un navegador que llegue al contenedor por el puerto publicado. El perfil `tunnel` del compose
de ejemplo no depende de ese botón.

**Cuándo encaja:** necesita una URL accesible desde cualquier sitio, incluidos dispositivos que no
controla, y acepta que la dirección sea pública para quien la tenga.

**Qué hay que saber:**

- La URL es **pública**. No hay lista de autorizados: lo único entre internet y sus cuentas es el
  inicio de sesión del propio gateway y sus claves de API.
- La dirección cambia cada vez que se vuelve a activar el túnel, salvo que aporte su propio túnel con
  nombre de Cloudflare.
- El panel se niega a activarlo mientras el inicio de sesión esté desactivado o no haya contraseña
  guardada, pero esa barrera vive en la pantalla. En 9Router 0.6.5, el `/api/tunnel/enable` del
  propio gateway dejó pasar, con `requireLogin` desactivado, una petición de loopback sin ninguna
  sesión (medido con `GET`, respondida `405` en lugar de `403`; el túnel nunca se activó). Haga antes
  los pasos 1 y 2 del orden de arriba y la cuestión no se plantea.

---

## Opción 2 — Tailscale (la preferible)

La misma tarjeta tiene una fila `Tailscale`, y **no** es esta opción. En 9Router 0.6.5 su diálogo se
titula *Tailscale Funnel* y el código que hay detrás ejecuta `tailscale funnel`, que publica el
gateway en internet. Aquí no se ejecutó: la imagen no tiene `tailscale`, `curl` ni `sudo`, y las
rutas del gateway detrás de esa fila respondieron `403` a un segundo contenedor, como las del túnel.
Esta opción es Tailscale configurado a mano, abajo: su máquina se une a su tailnet privada y el
gateway queda accesible en una dirección `100.x.y.z`, o en un nombre MagicDNS, en el puerto que
publique en la interfaz de la tailnet (`8081` en la receta).

**Cuándo encaja:** casi siempre. Solo los dispositivos que dio de alta en su tailnet pueden llegar al
gateway: la dirección no es pública y un extraño no tiene nada que encontrar.

**Configurarlo a mano**, que también es como se hace para OmniRoute y LiteLLM:

```bash
# 1. En el host que ejecuta el gateway
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up

# 2. Averigüe la dirección que recibió
tailscale ip -4        # p. ej. 100.101.102.103

# 3. Publique el gateway en la interfaz de la tailnet en lugar de en loopback
#    (en el compose, sustituya 127.0.0.1 por la dirección de la tailnet)
ports:
  - "100.101.102.103:8081:20128"

# 4. Desde otro dispositivo que ya esté en la tailnet
curl http://100.101.102.103:8081/v1/models
```

Importa ligarlo a la dirección de la tailnet y no a `0.0.0.0`: `0.0.0.0` expone además el gateway a
la red local (la Wi-Fi de la cafetería, la VLAN de la oficina), que es justo lo que quería evitar.

**MagicDNS** lo hace legible: con él activado, `http://your-host:8081` funciona desde cualquier
dispositivo de la tailnet, y la dirección sobrevive a un cambio de IP.

---

## Opción 3 — su propio proxy inverso

Un VPS con Caddy o nginx delante, TLS terminado allí, y encima Basic Auth o mTLS. Más trabajo, y la
única opción que le permite poner su propia capa de autenticación delante del gateway en lugar de
depender de su inicio de sesión y sus claves.

Vale la pena cuando varias personas comparten un gateway y quiere logs de acceso y revocación por
persona, dos cosas que el inicio de sesión del propio gateway no le da.

---

## Cuál elegir

| | Túnel | Tailscale | Proxy inverso |
| :--- | :--- | :--- | :--- |
| Quién puede llegar | cualquiera con la URL | solo su tailnet | quien usted deje pasar |
| Configuración | un comando (el perfil `tunnel`) | 3 comandos | trabajo de verdad |
| Dirección estable | no (salvo con nombre) | sí (MagicDNS) | sí |
| Control en el panel del gateway (9Router 0.6.5) | fila `Tunnel`: aquí no se inició, y su ruta rechazó a un cliente fuera del contenedor del gateway | fila `Tailscale`: ejecuta `tailscale funnel`, que no es la configuración de la Opción 2 | — |
| Sirve para OmniRoute / LiteLLM | OmniRoute 3.8.56 tiene controles de túnel propios; LiteLLM 1.115.0 no tiene ninguno | **sí**, la misma receta | sí |
| Valor por defecto sensato | para una demo puntual | **para el uso diario** | entornos compartidos o auditados |

---

## Después de exponerlo, revise qué expuso

```bash
# Desde otro dispositivo, SIN credenciales: ambos deben rechazar
curl -si https://<your-address>/v1/models     | head -1     # se espera 401
curl -si https://<your-address>/api/settings  | head -1     # se espera 401

# El panel del sincronizador no debe estar expuesto en absoluto
curl -si https://<your-address>:9091/       | head -1     # se espera conexión rechazada
```

En 9Router 0.6.5 la primera línea respondió `401` a un segundo contenedor en todos los estados de los
dos ajustes del gateway: muestra que el gateway considera remota la petición, y nada sobre ninguno de
los dos ajustes. La segunda línea distingue `requireLogin`: el `/api/settings` del gateway respondió
`401` mientras estaba activado, y `200` con sus ajustes en el cuerpo mientras estaba desactivado.
Ninguna de las dos líneas distingue `requireApiKey`: confirme en el panel del gateway que
`Require API key` está activado (página Endpoint & Key) antes de exponer nada. `/` respondió `307` en
todos los estados y no demuestra nada. Esto se midió entre contenedores, con las peticiones enviadas
por un script y no con `curl`; en las pruebas no se inició ningún túnel ni ninguna tailnet.

El panel de este sincronizador no tiene motivo para salir de la máquina: lee la base de datos del
gateway y muestra la salud de las credenciales. Mantenga su puerto en `127.0.0.1`. El perfil
`tunnel`, sin `TUNNEL_TOKEN`, apunta al gateway y no al panel; el panel solo necesita una dirección
pública estable para el [inicio de sesión federado](Single-Sign-On-es.md).

Si aun así lo expone, el inicio de sesión está preparado para ello: su propio formulario con cookie
de sesión, un tope de diez intentos por dirección cada cinco minutos (**429** con `Retry-After`), una
espera que se duplica en cada fallo y un desafío de clic en el formulario, que tras tres fallos
ningún cliente puede omitir. El formulario, el Basic Auth que usan los scripts y el inicio de sesión
federado tienen cada uno su propia ventana de diez. Cada credencial rechazada deja una línea
`[LOGIN]` en el log con la dirección, nunca el usuario ni la contraseña.

Cuando una dirección llena una ventana, esa puerta responde **429** a todo lo que venga de ella,
contraseña correcta y credencial de recuperación incluidas, hasta que menos de diez de sus intentos
tengan menos de cinco minutos. Un intento rechazado no se cuenta. Una sesión ya abierta sigue
funcionando. Detrás de un proxy inverso todos los visitantes llegan con la dirección del proxy:
liste el proxy en `TRUSTED_PROXIES` y el panel contará la dirección que el proxy declara en
`X-Forwarded-For`.

Un proxy tiene que hacer dos cosas más. Si termina TLS, haga que envíe `X-Forwarded-Proto: https`:
sin ello la cookie de sesión sale sin `Secure`, salvo que el inicio de sesión federado esté activado
y la petición llegue con el `Host` de su dirección pública. Y el panel solo responde a nombres que
conoce: ponga el nombre público en `ALLOWED_HOSTS`, o responde **421** (las direcciones IP, los
nombres sin punto y la dirección pública del inicio de sesión federado ya se aceptan).
