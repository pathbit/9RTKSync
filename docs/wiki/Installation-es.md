# Instalación

[English](Installation.md) | [Português (Brasil)](Installation-pt-BR.md) | Español

Hay dos vías admitidas: Docker (recomendada) y un entorno virtual local de Python.
Para una guía completa sobre Docker run, Compose, Headroom, túnel y Tailscale, vea [Despliegue con Docker](Docker-Deployment-es.md).

---

## Inicio rápido

- Para el despliegue con Docker, instale [Docker con Compose](https://docs.docker.com/compose/install/). Las imágenes oficiales admiten `linux/amd64` y `linux/arm64`.
- Al conectar con un gateway existente, tenga [9Router](https://github.com/decolua/9router) en marcha y accesible para el sincronizador.
- Para desarrollo local, instale [Python 3.10 o posterior](https://www.python.org/downloads/) y use un entorno virtual. Instale [Git](https://git-scm.com/downloads) para clonar el repositorio.
- Para las herramientas de agentes opcionales, instale [Node.js 24 LTS o posterior](https://nodejs.org/en/download) y siga el [inicio rápido de las herramientas para agentes](https://github.com/pathbit/9RTKSync/blob/main/docs/agent-tools.es.md).

1. Clone el repositorio con `git clone https://github.com/pathbit/9RTKSync.git`.
2. Desde la raíz del repositorio, copie [`.env.example`](https://github.com/pathbit/9RTKSync/blob/main/.env.example) a `.env` y complete `INITIAL_PASSWORD` y `JWT_SECRET`. Defina `DASHBOARD_PASSWORD` para fijar la contraseña del panel en `.env`. Si la deja vacía, siga las [instrucciones del primer inicio de sesión](Authentication-es.md).
3. Compruebe la red compartida con `docker network inspect rtk-inference-net`. Si no existe, créela una vez con `docker network create rtk-inference-net`.
4. Valide la configuración e inicie los servicios con el [archivo Compose versionado](https://github.com/pathbit/9RTKSync/blob/main/docker-compose.example.yml).

```bash
docker compose --env-file .env -f docker-compose.example.yml config --quiet
docker compose --env-file .env -f docker-compose.example.yml up -d
```

El primer comando debe terminar sin errores. Tras el arranque, abra el panel en `http://127.0.0.1:9091`. El endpoint `/healthz` debe devolver HTTP 200 cuando 9Router esté listo y sea accesible para el sincronizador.

## Docker Compose

[`docker-compose.example.yml`](https://github.com/pathbit/9RTKSync/blob/main/docker-compose.example.yml)
es el stack para copiar; el [Inicio rápido](#inicio-rápido) lo levanta, y el panel responde en
**http://localhost:9091**. Para añadir el sincronizador a un gateway que ya tiene en marcha, copie su
servicio `9rtk-sync` y dele el volumen de datos y la dirección de su gateway;
[Por qué importan estos detalles](#por-qué-importan-estos-detalles) dice qué debe coincidir.

GitHub Actions publica la imagen oficial en GHCR:

```bash
docker pull ghcr.io/pathbit/9rtksync:latest
```

### Por qué importan estos detalles

- **La imagen y `user: "1000:1000"` son los del gateway original.** Un fork o una reescritura puede
  ejecutarse con otro uid o guardar sus datos en otro sitio:
  [Variantes del gateway](Gateway-Variants-es.md) tiene las líneas que hay que cambiar.
- **`9router_data` es compartido.** El sincronizador lee y escribe el mismo archivo SQLite que usa el
  gateway; sin el volumen compartido no tiene nada que reparar.
- **`${HOME}` se monta en solo lectura.** Las credenciales de Antigravity y Gemini CLI viven en el
  home del host (`~/.gemini/`, `~/.config/antigravity/`). Con solo lectura basta: el sincronizador
  nunca escribe allí.
- **El puerto está ligado a `127.0.0.1`.** El panel lee metadatos de credenciales; no debe ser
  accesible desde internet.
- **Un volumen con nombre para los logs.** Si no, mueren con el contenedor. Vea [Logs](Logging-es.md).

---

## Entorno virtual local

Instale [Python 3.10 o posterior](https://www.python.org/downloads/) y [Git](https://git-scm.com/downloads) para el checkout del código.
La CI prueba automáticamente las dos versiones menores estables más recientes de Python que aún tienen soporte.
La imagen Docker publicada usa la más antigua de las dos. Al crear la imagen localmente, la versión predeterminada es Python 3.14.

```bash
git clone https://github.com/pathbit/9RTKSync.git
cd 9RTKSync

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e .
```

### Comandos

```bash
# Estado de conexiones y combos, sin escribir cambios
9RTKSync --status --db-path ~/.9router/db/data.sqlite

# Una pasada de sincronización inmediata
9RTKSync --once --db-path ~/.9router/db/data.sqlite

# Daemon continuo con el panel
9RTKSync --daemon --db-path ~/.9router/db/data.sqlite

# Daemon sin el servidor web
9RTKSync --daemon --no-web
```

`--db-path` es opcional: sin ella, el sincronizador prueba las ubicaciones habituales. Vea
[Configuración](Configuration-es.md).

| Comando | Salida `0` | Salida `1` |
| :--- | :--- | :--- |
| `--status` | Conexiones y combos listados. | La base de datos no existe, no es una base de datos de 9Router o no se puede leer y escribir; la causa sigue a `[ERROR]`. |
| `--once` | El ciclo se ejecutó, o el gateway todavía no creó su base de datos. | La base de datos se rechazó o no se puede escribir, o falló una conexión; la causa sigue a `[ERROR] Synchronization failed:`. |

Todos los modos salen con `2` cuando un ajuste numérico no es un número. Los mensajes se listan en
[Variantes del gateway](Gateway-Variants-es.md#gateways-no-compatibles-o-que-no-se-pueden-usar).

---

## Ejecutar las pruebas

```bash
source .venv/bin/activate
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py"
```

O sin instalar nada en local:

```bash
./run_tests.sh
```

---

## Actualización

```bash
docker compose --env-file .env -f docker-compose.example.yml pull 9rtk-sync
docker compose --env-file .env -f docker-compose.example.yml up -d --remove-orphans
```

El `pull` va primero: sin él, Compose sigue ejecutando el `:latest` en caché. Si usa el túnel,
añada `--profile tunnel` al segundo comando. Si actualiza desde la 1.1.0, lea también
[Actualización a 1.2.0](Docker-Deployment-es.md#actualización-a-120).

El estado que sobrevive a las actualizaciones vive en el volumen de datos: `ui_prefs.sqlite` (idioma
de la interfaz y credenciales definidas en la pantalla) y `.dashboard_recovery` (hash de emergencia).
Ninguno se guarda en la base de datos del propio gateway.
