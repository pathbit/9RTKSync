# 9RTKSync · 9Router Universal Token & Connection Synchronizer

[English](README.md) | [Português (Brasil)](README.pt-BR.md) | Español

[![CI](https://github.com/pathbit/9RTKSync/actions/workflows/ci.yml/badge.svg)](https://github.com/pathbit/9RTKSync/actions/workflows/ci.yml)
[![Release and Docker Package](https://github.com/pathbit/9RTKSync/actions/workflows/release.yml/badge.svg)](https://github.com/pathbit/9RTKSync/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Docker Package](https://img.shields.io/badge/docker-ghcr.io%2Fpathbit%2F9rtksync-blue)](https://github.com/pathbit/9RTKSync/pkgs/container/9rtksync)

**9RTKSync** mantiene en funcionamiento las cuentas de un gateway [9Router](https://github.com/decolua/9router).
Renueva los tokens OAuth antes de que expiren, reescribe las fechas de expiración que el gateway no
puede leer, elimina los bloqueos por límite de tasa ya vencidos y muestra por qué cada cuenta se
renovó o no.

Proyectos hermanos: [OmniRTKSync](https://github.com/pathbit/OmniRTKSync) para OmniRoute y
[LiteLlmRTKSync](https://github.com/pathbit/LiteLlmRTKSync) para LiteLLM.

## Funciones

- **Reparación de la expiración.** Un valor que el gateway no puede leer detiene su propia
  renovación. 9RTKSync lo reescribe en ISO 8601 y no toca un valor que ya trae zona horaria.
- **Renovación OAuth.** Las cuentas Google Antigravity y Gemini CLI se renuevan 15 minutos antes de
  expirar (`REFRESH_MARGIN`). Las cuentas Claude, GitHub Copilot, Codex, Kiro y Kimi se renuevan
  cuando la conexión trae su propio `clientId`; una cuenta sin endpoint de token conocido (Windsurf)
  solo se supervisa. Las claves de API del host se comparan, nunca se escriben.
- **Bloqueos por límite de tasa.** Los bloqueos `rateLimitedUntil` y `modelLock_*` vencidos se
  eliminan y `backoffLevel` vuelve a cero. Un bloqueo en curso no se toca.
- **Combos.** `arsenal-supreme`, `arsenal-fast`, `arsenal-offline`, `claudegravity-fallback` y
  `claudegravity-thinking`, además de `arsenal-supremo` y `arsenal-rapido` para los clientes que
  todavía los piden. Un combo lista solo modelos de cuentas activas y aceptadas.
  `COMBOS_SYNC_ENABLED=0` deja los combos del gateway como están.
- **Panel.** Generado en el servidor, en el puerto `9090` del contenedor, publicado en
  `127.0.0.1:9091`.

## Inicio rápido

Necesita [Docker con Compose](https://docs.docker.com/compose/install/) y [Git](https://git-scm.com/downloads).

```bash
git clone https://github.com/pathbit/9RTKSync.git
cd 9RTKSync
cp .env.example .env    # complete INITIAL_PASSWORD y JWT_SECRET
docker network create rtk-inference-net    # una vez; omítalo si ya existe
docker compose --env-file .env -f docker-compose.example.yml up -d
```

Abra `http://127.0.0.1:9091`. `/healthz` responde 200 cuando 9Router está listo y accesible.

¿Usa un fork o una reescritura de 9Router? Vea [Variantes del gateway](docs/wiki/Gateway-Variants-es.md).

## Inicio de sesión

Usuario `admin` (o `DASHBOARD_USER`), contraseña `DASHBOARD_PASSWORD` del `.env`. No hay contraseña
de fábrica: si está vacía, lea la credencial de recuperación y defina una contraseña en la pantalla
([Autenticación](docs/wiki/Authentication-es.md)):

```bash
docker exec 9rtk-sync cat /app/data/db/.dashboard_recovery
```

## Imágenes

```bash
docker pull ghcr.io/pathbit/9rtksync:1.2.2
docker pull ghcr.io/pathbit/9rtksync:latest
```

Una etiqueta numérica fija una versión; `:latest` sigue la versión estable más reciente. La
[última release en GitHub](https://github.com/pathbit/9RTKSync/releases/latest) indica la versión y
el digest. [`docker-compose.example.yml`](docker-compose.example.yml) es el stack para copiar. Para
añadir el sincronizador a un gateway que ya tiene en marcha, copie su servicio `9rtk-sync`: mismo volumen de datos y `user:`, `DB_PATH`, `ROUTER_URL`.

## Documentación

Empiece por el [inicio de la wiki](docs/wiki/Home-es.md): instalación, todas las variables de
entorno, el panel, el inicio de sesión, los logs y la solución de problemas. Si actualiza desde la
1.1.0, descargue la imagen nueva (`pull`) antes de `up -d --remove-orphans` y lea
[Actualización a 1.2.0](docs/wiki/Docker-Deployment-es.md#actualización-a-120).

## Desarrollo

Requiere Python 3.10 o posterior. La CI prueba automáticamente las dos versiones menores estables más recientes de Python que aún tienen soporte.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
make test    # o, solo con Docker: make test-container
```

Para ejecutarlo en local, apunte `ROUTER_URL` a su gateway, defina `WEB_HOST=127.0.0.1` y quite `DB_PATH`, `HOST_HOME` y `LOG_DIR`. Después:

```bash
9RTKSync --status --db-path /path/to/data.sqlite
9RTKSync --once --db-path /path/to/data.sqlite
9RTKSync --daemon --db-path /path/to/data.sqlite
```

`docker-compose.test.yml` es un banco de pruebas en vivo (un gateway real más el sincronizador). Para comprobar una imagen construida: `pip install ".[test]"`, `docker build -t 9rtksync:test .` y después
`TEST_DOCKER_IMAGE=9rtksync:test python3 -m unittest tests/test_container.py`.

Herramientas para agentes: [recursos de AgentDevKit](.pbai4devs/README.md),
[selección del proyecto](.pbai4devs/project.json), [guía](docs/agent-tools.es.md).

## Contribuir

- `main` es la única rama y está protegida: abra un pull request desde un fork y espere al CI.
- Los commits llevan la identidad de la persona que contribuye. Los agentes de código nunca firman
  commits ni añaden atribución de agente.
- Informe errores y pida proveedores en [GitHub Issues](https://github.com/pathbit/9RTKSync/issues).
- Gateway original: [9Router en GitHub](https://github.com/decolua/9router).

## Licencia

MIT. Vea [LICENSE](https://github.com/pathbit/9RTKSync/blob/main/LICENSE).

Desarrollado con ❤️ por [Pathbit](https://www.pathbit.com.br/)
