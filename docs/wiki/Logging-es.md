# Logs

[English](Logging.md) | [Português (Brasil)](Logging-pt-BR.md) | Español

El stdout del contenedor es volátil: desaparece con `docker rm`, el driver de logs lo trunca y no
sobrevive a un reinicio. Por eso los eventos que importan para auditoría (renovaciones de tokens,
fallos de sincronización, accesos al panel) se escriben además en un archivo, con rotación diaria y
purga por antigüedad.

Implementado en [`src/nine_rtksync/logs.py`](https://github.com/pathbit/9RTKSync/blob/main/src/nine_rtksync/logs.py),
cubierto por `tests/test_logs.py`.

---

## Configuración

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `LOG_DIR` | `<DB_PATH dir>/logs` | Directorio de destino. Recurre a `~/.9rtksync/logs` cuando no se puede escribir en el directorio de la base de datos. |
| `LOG_RETENTION_DAYS` | `30` | Días que se conserva un archivo rotado. Mínimo `1`; un valor que no se puede interpretar vuelve a 30. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `LOG_TO_STDOUT` | `1` | `0` deja de replicar en stdout. El archivo sigue recibiendo todo. |

---

## Rotación y retención

- Un archivo, `9rtksync.log`, rotado a **medianoche UTC**.
- Los archivos rotados se llaman `9rtksync.log.YYYY-MM-DD`.
- `backupCount` es igual a `LOG_RETENTION_DAYS`, así que la rotación diaria conserva exactamente ese
  número de días.
- En cada arranque, `purge_expired_logs()` elimina además los archivos rotados cuya fecha de
  modificación sea anterior a la ventana de retención. Así se recogen los que dejó un contenedor que
  estuvo parado un tiempo.

**Nunca se tocan:** el `9rtksync.log` activo ni ningún archivo que no pertenezca a este servicio. Los
logs de otro servicio que compartan el directorio se dejan como están.

```
/app/logs/
  9rtksync.log                ← activo, nunca se purga
  9rtksync.log.2026-09-11     ← se conserva (2 días)
  9rtksync.log.2026-07-01     ← purgado (73 días, retención 30)
  other-service.log.2026-01-01 ← no se toca, no es nuestro
```

---

## Conservar los logs más tiempo

```yaml
environment:
  - LOG_RETENTION_DAYS=90
volumes:
  - 9rtksync_logs:/app/logs
```

Monte un volumen con nombre (o una ruta del host) o los archivos mueren con el contenedor, lo que
anula el propósito.

---

## Formato

```
[2026-09-12 13:46:53] [INFO] [CRON] Cycle triggered (scheduled_interval). Inspecting OAuth account connections...
[2026-09-12 13:46:53] [INFO] [STATUS] [antigravity · Google Antigravity Pro] Token valid for another 24 min
[2026-09-12 13:46:53] [INFO] [CRON] Cycle finished in 5ms: 7 accounts evaluated, 0 refreshed via OAuth.
[2026-09-12 13:51:58] [WARNING] [AUTH] Recovery credential generated for user 'admin'. Read it with: ...
```

Etiquetas: `CRON`, `STATUS`, `HEAL` (autorreparación), `DISCOVERY`, `AUTH`, `LOGIN`, `SSO`,
`DASHBOARD`, `LOG`, `SUCCESS` y `FAILURE`. El nivel sigue a la etiqueta: una línea `FAILURE` se
escribe en `ERROR`. Una línea cuya etiqueta solo repetiría su nivel (`INFO`, `WARNING`, `ERROR`) no
lleva etiqueta.

Un inicio de sesión fallido escribe dos líneas `[LOGIN]`, en inglés y con las palabras en portugués
de la 1.1.0, para que los filtros escritos para la 1.1.0 sigan coincidiendo.

---

## Comportamiento ante fallos

El log en archivo es de **mejor esfuerzo**. Si no se puede crear o escribir el directorio, el
servicio arranca igualmente y lo imprime una vez en stderr:

```
[LOG] Log file unavailable in /app/logs: [Errno 13] Permission denied: '/app/logs/9rtksync.log'
```

Un sincronizador que se negara a ejecutarse porque no puede escribir un archivo de log sería peor que
uno que se ejecuta sin log.

---

## Logs por ciclo en el panel

Aparte del log en archivo, el programador guarda en memoria los últimos ciclos con las acciones que
produjo cada uno. El botón **Logs** de la tarjeta del programador abre el historial; un ciclo fallido
se marca en rojo y su error se muestra en línea. Vea [Panel](Dashboard-es.md).
