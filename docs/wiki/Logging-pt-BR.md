# Logs

[English](Logging.md) | Português (Brasil) | [Español](Logging-es.md)

O stdout do contêiner é volátil: some com `docker rm`, é truncado pelo driver de log e não
sobrevive a uma reinicialização. Os eventos que importam para auditoria — renovações de token,
falhas de sincronização, acessos ao painel — por isso também são gravados em arquivo, com rotação
diária e limpeza por idade.

Implementado em [`src/nine_rtksync/logs.py`](https://github.com/pathbit/9RTKSync/blob/main/src/nine_rtksync/logs.py),
coberto por `tests/test_logs.py`.

---

## Configuração

| Variável | Padrão | Descrição |
| :--- | :--- | :--- |
| `LOG_DIR` | `<DB_PATH dir>/logs` | Diretório de destino. Cai em `~/.9rtksync/logs` quando o diretório do banco não pode ser escrito. |
| `LOG_RETENTION_DAYS` | `30` | Dias que um arquivo rotacionado é mantido. Mínimo `1`; um valor que não dê para interpretar cai em 30. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `LOG_TO_STDOUT` | `1` | `0` para de espelhar no stdout. O arquivo continua recebendo tudo. |

---

## Rotação e retenção

- Um arquivo, `9rtksync.log`, rotacionado à **meia-noite UTC**.
- Os arquivos rotacionados se chamam `9rtksync.log.YYYY-MM-DD`.
- `backupCount` é igual a `LOG_RETENTION_DAYS`, então a rotação diária mantém exatamente esse número
  de dias.
- A cada inicialização, `purge_expired_logs()` também apaga os arquivos rotacionados cuja data de
  modificação é mais antiga que a janela de retenção. Isso pega arquivos deixados por um contêiner
  que ficou parado por um tempo.

**Nunca são tocados:** o `9rtksync.log` ativo e qualquer arquivo que não seja deste serviço. Os logs
de outro serviço que divida o mesmo diretório são deixados como estão.

```
/app/logs/
  9rtksync.log                ← ativo, nunca apagado
  9rtksync.log.2026-09-11     ← mantido (2 dias)
  9rtksync.log.2026-07-01     ← apagado (73 dias, retenção 30)
  other-service.log.2026-01-01 ← deixado como está, não é nosso
```

---

## Guardar os logs por mais tempo

```yaml
environment:
  - LOG_RETENTION_DAYS=90
volumes:
  - 9rtksync_logs:/app/logs
```

Monte um volume nomeado (ou um caminho do host), senão os arquivos morrem com o contêiner, o que
acaba com o propósito.

---

## Formato

```
[2026-09-12 13:46:53] [INFO] [CRON] Cycle triggered (scheduled_interval). Inspecting OAuth account connections...
[2026-09-12 13:46:53] [INFO] [STATUS] [antigravity · Google Antigravity Pro] Token valid for another 24 min
[2026-09-12 13:46:53] [INFO] [CRON] Cycle finished in 5ms: 7 accounts evaluated, 0 refreshed via OAuth.
[2026-09-12 13:51:58] [WARNING] [AUTH] Recovery credential generated for user 'admin'. Read it with: ...
```

Marcas: `CRON`, `STATUS`, `HEAL` (autocorreção), `DISCOVERY`, `AUTH`, `LOGIN`, `SSO`, `DASHBOARD`,
`LOG`, `SUCCESS` e `FAILURE`. O nível acompanha a marca: uma linha `FAILURE` é gravada em `ERROR`.
Uma linha cuja marca apenas repetiria o nível (`INFO`, `WARNING`, `ERROR`) não tem marca.

Um login que falha grava duas linhas `[LOGIN]`, em inglês e nas palavras em português da 1.1.0, para
que filtros escritos para a 1.1.0 continuem casando.

---

## Comportamento em caso de falha

O log em arquivo é de **melhor esforço**. Se o diretório não puder ser criado ou escrito, o serviço
sobe mesmo assim e imprime uma vez no stderr:

```
[LOG] Log file unavailable in /app/logs: [Errno 13] Permission denied: '/app/logs/9rtksync.log'
```

Um sincronizador que se recusa a rodar porque não consegue gravar um arquivo de log seria pior do
que um que roda sem o log.

---

## Logs por ciclo no painel

Além do log em arquivo, o agendador guarda em memória os últimos ciclos com as ações que cada um
produziu. O botão **Logs** no cartão do agendador abre o histórico; um ciclo que falhou é marcado
em vermelho e o erro aparece junto. Veja [Painel](Dashboard-pt-BR.md).
