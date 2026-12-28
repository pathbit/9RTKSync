# Logging

English | [Português (Brasil)](Logging-pt-BR.md) | [Español](Logging-es.md)

Container stdout is volatile: it disappears on `docker rm`, gets truncated by the log driver and
does not survive a restart. Events that matter for auditing — token renewals, sync failures,
dashboard access — are therefore also written to a file, with daily rotation and age-based purge.

Implemented in [`src/nine_rtksync/logs.py`](https://github.com/pathbit/9RTKSync/blob/main/src/nine_rtksync/logs.py),
covered by `tests/test_logs.py`.

---

## Configuration

| Variable | Default | Description |
| :--- | :--- | :--- |
| `LOG_DIR` | `<DB_PATH dir>/logs` | Destination directory. Falls back to `~/.9rtksync/logs` when the database directory is not writable. |
| `LOG_RETENTION_DAYS` | `30` | Days a rotated file is kept. Minimum `1`; an unparseable value falls back to 30. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `LOG_TO_STDOUT` | `1` | `0` stops mirroring on stdout. The file keeps receiving everything. |

---

## Rotation and retention

- One file, `9rtksync.log`, rotated at **UTC midnight**.
- Rotated files are named `9rtksync.log.YYYY-MM-DD`.
- `backupCount` equals `LOG_RETENTION_DAYS`, so daily rotation keeps exactly that many days.
- On every startup, `purge_expired_logs()` also deletes rotated files whose modification time is
  older than the retention window. This catches files left behind by a container that was down
  for a while.

**Never touched:** the active `9rtksync.log`, and any file that does not belong to this service.
Another service's logs sharing the same directory are left alone.

```
/app/logs/
  9rtksync.log                ← active, never purged
  9rtksync.log.2026-09-11     ← kept (2 days old)
  9rtksync.log.2026-07-01     ← purged (73 days old, retention 30)
  other-service.log.2026-01-01 ← left alone, not ours
```

---

## Keeping logs longer

```yaml
environment:
  - LOG_RETENTION_DAYS=90
volumes:
  - 9rtksync_logs:/app/logs
```

Mount a named volume (or a host path) or the files die with the container, which defeats the
purpose.

---

## Format

```
[2026-09-12 13:46:53] [INFO] [CRON] Cycle triggered (scheduled_interval). Inspecting OAuth account connections...
[2026-09-12 13:46:53] [INFO] [STATUS] [antigravity · Google Antigravity Pro] Token valid for another 24 min
[2026-09-12 13:46:53] [INFO] [CRON] Cycle finished in 5ms: 7 accounts evaluated, 0 refreshed via OAuth.
[2026-09-12 13:51:58] [WARNING] [AUTH] Recovery credential generated for user 'admin'. Read it with: ...
```

Tags: `CRON`, `STATUS`, `HEAL` (self-healing), `DISCOVERY`, `AUTH`, `LOGIN`, `SSO`, `DASHBOARD`,
`LOG`, `SUCCESS` and `FAILURE`. The level follows the tag: a `FAILURE` line is written at `ERROR`.
A line whose tag would only repeat its level (`INFO`, `WARNING`, `ERROR`) has no tag.

A failed sign-in writes two `[LOGIN]` lines, in English and in the Portuguese words of 1.1.0, so
that filters written for 1.1.0 keep matching.

---

## Failure behaviour

The file log is **best effort**. If the directory cannot be created or written, the service still
starts and prints once to stderr:

```
[LOG] Log file unavailable in /app/logs: [Errno 13] Permission denied: '/app/logs/9rtksync.log'
```

A synchronizer that refuses to run because it cannot write a log file would be worse than one
that runs without the log.

---

## Per-cycle logs in the dashboard

Separately from the file log, the scheduler keeps the last cycles in memory with the actions each
one produced. The **Logs** button on the scheduler card opens the history; a failed cycle is
flagged in red and its error is shown inline. See [Dashboard](Dashboard.md).
