# Solução de problemas

[English](Troubleshooting.md) | Português (Brasil) | [Español](Troubleshooting-es.md)

Sintomas concretos, o que eles de fato significam e o que fazer.

---

## "O cron rodou várias vezes e nunca renovou o token do Antigravity"

**Em geral não é bug.** Um token só é renovado quando a validade restante cai abaixo de
`REFRESH_MARGIN` (padrão 900 s = 15 min). Uma conexão mostrando *24 min* restantes é corretamente
deixada como está — renovar cedo gastaria rotações de refresh token à toa.

O painel informa isso conexão por conexão, em **Diagnóstico da renovação**, no modal de detalhes —
o botão no fim da linha da conexão:

> Fora da margem de 15 min: renovação prevista em ~9 min

**Quando é um problema de verdade:** o diagnóstico diz outra coisa.

| Diagnóstico | Significado | Ação |
| :--- | :--- | :--- |
| `Sem expiração registrada` | A conexão não tem `expiresAt`. | Será renovada na próxima varredura; se persistir, confira se o gateway gravou o campo. |
| `A validade gravada não pode ser lida` | O `expiresAt` guarda um valor que não é uma data. | Corrija no gateway ou reconecte a conta. |
| `Token expirado` | A renovação está na hora, mas não deu certo. | Abra **Logs** no cartão do agendador — o ciclo que falhou traz o erro do provedor. |
| `Instância local não respondeu ao catálogo de modelos` | O Ollama/vLLM local está fora do ar. | Confira a instância e o `baseUrl` dela. |

Se você quiser que a renovação aconteça antes, aumente a margem em vez de encurtar o intervalo:

```
REFRESH_MARGIN=1800     # renova nos últimos 30 minutos
```

---

## O Ollama local aparece, mas sem os modelos

A conexão é classificada como **Local** e sondada em `/api/tags` e `/v1/models`. Se a lista de
modelos estiver vazia:

- A conexão não tem `baseUrl` — o gateway o guarda no registro do provedor; confira na interface do
  9Router.
- O contêiner não alcança a instância no host. De dentro do contêiner, `localhost` é o contêiner,
  não a sua máquina. Use `host.docker.internal` (Docker Desktop), ou o nome do serviço se a
  instância roda em Docker na mesma rede. Um endereço IP da LAN não é reconhecido como local, então
  não é sondado (veja [Provedores locais](Dashboard-pt-BR.md#provedores-locais)).
- A instância exige uma chave de API que a conexão não carrega.
- A instância responde com um redirecionamento (`http` para `https`, uma barra no fim) e exige uma
  chave. A chave é enviada só ao endereço guardado, nunca ao destino do redirecionamento, e a
  mensagem termina com `after a redirect: the key is not sent to the address the instance pointed at`.
  Grave o endereço final como `baseUrl`.

Uma instância local que não responde mostra o selo **Inacessível** — de propósito, para que uma
instância morta não seja informada em silêncio como saudável.

---

## O painel mostra dados antigos

A página é renderizada no servidor e servida com `Cache-Control: no-store`, então recarregar sempre
lê o banco de novo.

Se os números ainda parecerem errados, pode ser que o sincronizador não esteja gravando nada —
confira o [`GET /healthz`](#healthz-responde-503).

---

## Esqueci a senha do painel

Entre com o usuário `admin` e a **credencial de recuperação** como senha. O valor nunca é gravado no
log; ele está em disco, em `DATA_DIR` ou ao lado do `DB_PATH` quando `DATA_DIR` não está definido:

```bash
docker exec 9rtk-sync cat /app/data/db/.dashboard_recovery
```

Para fixar o seu próprio valor em vez de depender do gerado, defina `DASHBOARD_RECOVERY_HASH` no
`environment` do serviço e recrie o contêiner. Veja [Autenticação](Authentication-pt-BR.md).

---

## Trocar a senha pelo painel responde `409 Conflict`

O serviço está em modo headless: `DASHBOARD_PASSWORD` está definida no ambiente, o que faz do
ambiente a fonte da verdade. Troque lá e reinicie, ou comente a variável para devolver o controle
ao painel.

---

## `/healthz` responde 503

| Resposta | Significado |
| :--- | :--- |
| `200 OK` | O arquivo em `DB_PATH` é um banco do 9Router, este processo consegue lê-lo e escrevê-lo, e o gateway responde. |
| `503 DATABASE_NOT_READY` | O arquivo ainda não existe, não é um banco do 9Router ou não pode ser lido e escrito por este usuário. É verificado primeiro. |
| `503 ROUTER_SERVICE_UNREACHABLE` | O banco está bom e o `ROUTER_URL` não responde, ou responde com um status HTTP 500 ou acima. A sondagem é guardada por 30 s. |

O corpo não diz qual é a causa. O comando `docker exec 9rtk-sync 9RTKSync --status` a imprime e sai
com `1`. Quando o banco foi recusado, cada ciclo também grava a causa no log como uma linha
`[ERROR]`. Uma stack que acabou de subir responde `DATABASE_NOT_READY` até o gateway criar o banco.

---

## `No access to the gateway database ...`

**Causa:** o sincronizador roda com um uid que não pode ler e escrever o arquivo do gateway. A
mensagem nomeia os dois: `this process runs as uid:gid 1000:1000 and /app/data/db belongs to 10001:10001`.
**Correção:** ponha o uid:gid do dono na linha `user:` do serviço `9rtk-sync` e monte o volume de
dados com leitura e escrita. Os valores de cada gateway estão em [Variantes de gateway](Gateway-Variants-pt-BR.md#o-que-definir).

---

## `... is not a 9Router database`

**Causa:** o `DB_PATH` aponta para um arquivo que não é do gateway: o banco de outro projeto, ou um
sem a tabela `providerConnections` ou sem uma das colunas dela. Nada é gravado nele.
**Correção:** aponte o `DB_PATH` para o `data.sqlite` do gateway (`/app/data/db/data.sqlite` no exemplo;
os outros gateways estão em [Variantes de gateway](Gateway-Variants-pt-BR.md#o-que-definir)).

---

## `No SQLite database at ..., and .../db.json exists`

**Causa:** o gateway guarda o estado num arquivo JSON: o n9router faz isso, e o 9Router também fazia
antes de migrar para o SQLite. **Correção:** nenhuma no sincronizador, que só funciona com o
armazenamento em SQLite; use um gateway da tabela em [Variantes de gateway](Gateway-Variants-pt-BR.md#compatibilidade). Um gateway que ainda
está migrando é reconhecido no ciclo seguinte.

---

## `Recovery credential generated ..., but it could not be saved`

**Causa:** a pasta dos arquivos do próprio sincronizador (`DATA_DIR`, ou a pasta do `DB_PATH`) não
pode ser escrita por este processo, em geral junto com `No access to the gateway database`. A
credencial só vale até o processo terminar e não pode ser lida em lugar nenhum.
**Correção:** acerte a linha `user:` como acima, aponte `DATA_DIR` para uma pasta que este processo
possa escrever, ou fixe o seu próprio valor com `DASHBOARD_RECOVERY_HASH`.

---

## O cartão Modelos cadastrados diz que o gateway não tem chave ativa

**Causa:** o gateway só entrega o catálogo de modelos a uma chave que ele emitiu, e o banco dele não
tem nenhuma que possa ser enviada: não há chave ativa, ou só há o hash ou a máscara de cada uma.
**Correção:** crie uma chave no gateway; quando o gateway guarda só o hash, defina `ROUTER_API_KEY`
com uma chave em claro. Quais gateways precisam disso: [Variantes de gateway](Gateway-Variants-pt-BR.md#o-catálogo-de-modelos-e-router_api_key).

---

## Os arquivos de log não são gravados

O log em arquivo é de melhor esforço — o sincronizador nunca se recusa a subir por causa dele. Na
inicialização você verá:

```
[LOG] Log file unavailable in /app/logs: [Errno 13] Permission denied: '/app/logs/9rtksync.log'
```

Corrija as permissões do volume, ou aponte `LOG_DIR` para um lugar que possa ser escrito. Os eventos
continuam indo para o stdout enquanto `LOG_TO_STDOUT=1`.

---

## Os sincronizadores disputam a mesma porta

Eles escutam na **9090 dentro do próprio contêiner**, de propósito. Só a porta publicada no host
muda: `9091` para o 9RTKSync, `9092` para o OmniRTKSync, `9093` para o LiteLlmRTKSync. Se você mudou
`WEB_PORT`, mude num contêiner só — não há motivo para as portas internas serem diferentes.

---

## O gateway continua pulando conexões

Há duas causas separadas, que vale distinguir:

- **Trava de rate limit vencida.** O sincronizador remove as entradas `rateLimitedUntil` e
  `modelLock_*` depois que vencem, e zera o `backoffLevel` junto com a primeira. Procure nos
  **Logs** do agendador por `Expired rateLimitedUntil lock successfully cleared`. Uma trava em curso
  é o período de espera do gateway: ela fica até vencer, e renovar o token não a levanta.
- **Um bug de leitura no lado do gateway.** Os dois gateways upstream tinham um bug em que uma
  validade de credencial em certos formatos desligava em silêncio a renovação proativa deles. Veja
  [Correções no upstream](Upstream-Fixes-pt-BR.md).
