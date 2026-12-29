# Guía de despliegue con Docker y Docker Compose

[English](Docker-Deployment.md) | [Português (Brasil)](Docker-Deployment-pt-BR.md) | Español

Ejecute **9RTKSync** y **9Router** con Docker y Docker Compose.

---

## 1. Paquetes oficiales y versiones de imagen

Las imágenes Docker multiarquitectura oficiales (`linux/amd64` y `linux/arm64`) se publican en GitHub Container Registry (GHCR).

Use una etiqueta numérica para fijar una release o `:latest` para seguir la release estable más reciente. La etiqueta de la release actual está en la [última release en GitHub](https://github.com/pathbit/9RTKSync/releases/latest). Para fijar la versión en Compose, use la misma etiqueta numérica en su campo `image`.

```bash
docker pull ghcr.io/pathbit/9rtksync:1.2.1
docker pull ghcr.io/pathbit/9rtksync:latest
docker buildx imagetools inspect ghcr.io/pathbit/9rtksync:1.2.1
```

El manifiesto lista `linux/amd64` y `linux/arm64`. Su `Digest` debe coincidir con el valor de las notas de la release en GitHub.

Para volver atrás, descargue la etiqueta numérica desplegada antes.

---

## Actualización a 1.2.1

La versión 1.2.1 actualiza las acciones de GitHub que ejecutan las pruebas y publican las imágenes Docker.
El archivo `uv.lock` ahora fija `certifi` en 2026.11.20 para el entorno de pruebas.

Si usa la 1.2.0, conserve la configuración y los volúmenes de datos. Si usa una etiqueta numérica,
cámbiela por `1.2.1`. Después, descargue la nueva imagen y vuelva a crear el sincronizador.

---

## Actualización a 1.2.0

La 1.2.0 pasa a inglés los nombres de archivos, identificadores, rutas y herramientas. Las rutas, los
campos de formulario, los parámetros de consulta antiguos y el perfil de compose `tunel` siguen
funcionando. Esto puede requerir una acción de su parte:

- **Ejecute esto una vez, en este orden:** descargue la imagen nueva y después recree. Si usa el
  túnel, añada `--profile tunnel` al segundo comando.

  ```bash
  docker compose -f docker-compose.example.yml pull 9rtk-sync
  docker compose -f docker-compose.example.yml up -d --remove-orphans
  ```

  Sin el `pull`, Compose sigue ejecutando el `:latest` en caché, todavía la 1.1.0. Si fijó una
  etiqueta numérica, cámbiela antes a `1.2.0`. El servicio del túnel ahora es `9rtk-tunnel`:
  `--remove-orphans` elimina el que se inició con el nombre antiguo, que si no mantendría el gateway
  público.
- **Vuelva a iniciar sesión.** Las sesiones abiertas terminan cuando se reinicia el contenedor.
- **Cambió la etiqueta de log.** `[PAINEL]` ahora es `[DASHBOARD]`. Actualice cualquier alerta que
  la busque.
- **Herramientas renombradas, sin alias:** `tools/testa_saida_de_rede` ahora es
  `tools/check_egress.sh`, y `tools/valida_docs` ahora es `tools/validate_docs.py`.
- **Combos nuevos:** `arsenal-supreme` y `arsenal-fast`. `arsenal-supremo` y `arsenal-rapido` se
  mantienen para los clientes que los piden.
- **Los mensajes de log están en inglés.** La 1.1.0 los escribía en portugués: actualice las alertas
  que comparan el texto.
- **Los inicios de sesión fallidos se registran dos veces,** con las palabras nuevas y con las de la
  1.1.0 (`[LOGIN] credential refused on the form, from …` y
  `[LOGIN] credencial recusada no formulário, de …`), para que filtros como fail2ban sigan
  coincidiendo. Un filtro que coincida con cualquier línea `[LOGIN]` cuenta cada fallo dos veces.
- **Idioma.** Las instalaciones nuevas empiezan en inglés. Una instalación existente donde nadie
  eligió idioma sigue en portugués. La actualización se reconoce por los archivos
  que dejó la 1.1.0, que pueden ser solo su log: conserve las carpetas de datos y de logs, o
  puede empezar en inglés.

---

## Actualización a 1.1.0

Esto puede requerir una acción de su parte:

- **Los logins del host** llegan solo a la conexión de 9Router de la misma cuenta (mismo correo o refresh token), y las claves de API del host ya no se escriben: añádalas en 9Router.
- **Instalaciones nativas**: ahora `HOST_HOME` se usa tal cual. Quite `HOST_HOME=/host` de un entorno copiado de `.env.example`.
- **`--status`** sale con 1 cuando la base de datos se puede leer pero no escribir.
- **Imágenes fijadas**: el compose de ejemplo ejecuta `decolua/9router:0.6.5` y `headroom:0.46.0` en lugar de `latest`. Si el suyo ya ejecuta una release más nueva, conserve su etiqueta.
- **Nombre de host del panel.** Un panel al que se accede por un nombre con punto (`panel.example.com`) necesita ese nombre en `ALLOWED_HOSTS`. Las direcciones IP, los nombres sin punto y la dirección pública del inicio de sesión federado se siguen aceptando.
- **Los scripts que reutilizan una cookie de sesión** deben enviar `Origin` en sus POST, y un cambio de contraseña hecho con una sesión pide la contraseña actual. Los scripts que usan Basic Auth no necesitan nada.
- **Inicio local desactivado** (inicio de sesión federado): Basic Auth acepta solo la credencial de recuperación, ya no la contraseña local.

---

## 2. Inicio rápido con Docker independiente

Si ya tiene una instancia de 9Router en su máquina o en la red:

```bash
docker run -d \
  --name 9rtk-sync \
  --restart unless-stopped \
  --user 1000:1000 \
  -p 127.0.0.1:9091:9090 \
  -v 9router_data:/app/data \
  -v "${HOME}:/host:ro" \
  -v 9rtksync_logs:/app/logs \
  -e DB_PATH=/app/data/db/data.sqlite \
  -e LOG_DIR=/app/logs \
  -e ROUTER_URL=http://host.docker.internal:20128 \
  -e DASHBOARD_USER=admin \
  -e DASHBOARD_PASSWORD=your-secure-password \
  ghcr.io/pathbit/9rtksync:latest
```

`9router_data` representa el volumen o la carpeta que contiene el `db/data.sqlite` de su 9Router; el
stack de ejemplo lo llama `9rtksync-stack_9router_data`.

---

## 3. Despliegue en producción con Docker Compose

La configuración de producción estándar ejecuta 9Router (gateway) y 9RTKSync (sincronizador) en una red interna de gestión aislada (`9rtksync-net`) y en la red de inferencia compartida `rtk-inference-net`, que debe existir antes de levantar el stack (`docker network create rtk-inference-net`). El ejemplo ejecuta la imagen original del gateway con `user: "1000:1000"` en el sincronizador; para un fork o una reescritura, [Variantes del gateway](Gateway-Variants-es.md) tiene el `image`, el `user:` y las rutas que hay que cambiar.

### Paso 1: preparar la configuración

```bash
cp .env.example .env
# Edite .env y configure INITIAL_PASSWORD, JWT_SECRET y DASHBOARD_PASSWORD
```

### Paso 2: levantar el stack

```bash
docker compose -f docker-compose.example.yml up -d
```

### Mapa de servicios y puertos

| Servicio | Nombre del contenedor | Puerto interno | Puerto publicado en el host | Propósito |
| :--- | :--- | :--- | :--- | :--- |
| **9Router** | `9rtk-router` | `20128` | `127.0.0.1:8081` | API y administración del gateway |
| **9RTKSync** | `9rtk-sync` | `9090` | `127.0.0.1:9091` | Panel del guardián y healthz |
| **Headroom** *(opcional)* | `9rtk-headroom` | `8787` | `127.0.0.1:8787` | Proxy de compresión de tokens |

Acceso al panel: **http://localhost:9091**

---

## 4. Headroom (opcional)

Headroom es un proxy que comprime lo que su herramienta de programación envía a 9Router. Inicie su
perfil y apunte la herramienta a `http://127.0.0.1:8787/v1` con su clave de 9Router:

```bash
docker compose -f docker-compose.example.yml --profile headroom up -d
```

---

## 5. Acceso remoto

Los puertos están ligados a `127.0.0.1`. Lea [Acceso remoto](Remote-Access-es.md) antes de activar
cualquiera de los perfiles: en el orden equivocado, cualquiera que llegue a la dirección puede gastar
sus saldos de LLM.

```bash
# Cloudflare: sin TUNNEL_TOKEN, un túnel rápido; `docker logs 9rtk-tunnel` muestra la dirección
docker compose -f docker-compose.example.yml --profile tunnel up -d

# Tailscale: se une a su tailnet con TS_AUTHKEY y no publica nada en ella
docker compose -f docker-compose.example.yml --profile tailnet up -d
```

---

## 6. Healthchecks y monitorización de contenedores

Verifique el estado de todos los servicios:

```bash
docker compose -f docker-compose.example.yml ps
```

El sincronizador expone `/healthz` en el puerto 9090 (9091 en el host): `200 OK`,
`503 DATABASE_NOT_READY` o `503 ROUTER_SERVICE_UNREACHABLE`. Qué significa cada uno está en
[Solución de problemas](Troubleshooting-es.md#healthz-responde-503).
