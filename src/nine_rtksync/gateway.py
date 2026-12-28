"""Tudo o que sabe o que ESTE gateway guarda, e onde.

Junto de `identidade.py`, é o único módulo do pacote que pode divergir dos
irmãos: os três painéis desenham as mesmas telas, mas um lê SQLite, outro lê
SQLite com outro schema e o terceiro fala HTTP com um Postgres atrás. Essa
diferença é real e não se apaga -- o que se faz é confiná-la aqui, atrás de uma
costura de assinatura fixa, para que `web.py` e `render.py` possam ser o mesmo
texto nos três.

A costura é `carregar_painel(settings)`. Ela devolve SEMPRE as mesmas oito
chaves, na mesma ordem, e nunca omite nenhuma: o gateway que não tem uma delas
devolve lista ou dicionário vazio, e a tela desenha o cartão em estado vazio --
comportamento que os três painéis já têm. Omitir a chave, em vez de esvaziá-la,
transformaria uma ausência de dado num `KeyError` no meio do render.

Este gateway guarda conexões, chaves virtuais e combos em SQLite, e NÃO guarda
o catálogo de modelos em tabela nenhuma: ele monta `/v1/models` em tempo de
requisição. Por isso a leitura do catálogo aqui é HTTP, e não SQL.
"""

import json
import os
import sqlite3
import threading
import uuid
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .credential_check import looks_encrypted
from .identidade import NOME_DO_GATEWAY, NOME_DO_PRODUTO
from .models import (
    HEALTH_ACTIVE,
    HEALTH_EXPIRING_SOON,
    HEALTH_NO_EXPIRATION,
    HEALTH_NOT_CHECKED,
    HEALTH_RATE_LIMITED,
    HEALTH_UNKNOWN,
    HEALTH_UNKNOWN_EXPIRY,
    ConnectionRecord,
    RegisteredModelRecord,
    VirtualKeyRecord,
    to_epoch_ms,
)

# Timeout da sondagem ao gateway. Curto de proposito: a pagina e montada no
# servidor, e o operador espera por ela. Constante nomeada porque um timeout
# esquecido aqui pendura a thread que serve a requisicao.
TIMEOUT_DE_SONDAGEM = 3.0

# Tempo de vida do catalogo memorizado. Ele sai de uma requisicao HTTP a este
# gateway e muda de hora em hora, nao de segundo em segundo: relê-lo a cada
# desenho da pagina cobraria uma viagem de rede por F5. O cache fica AQUI, e nao
# em web.py, porque o custo que ele evita e deste gateway -- o irmao que guarda
# o catalogo no proprio banco nao paga viagem nenhuma e nao precisa de cache.
TTL_DO_CATALOGO = 120.0

_catalogo_memorizado: Dict[str, tuple] = {}
_trava_do_catalogo = threading.Lock()

# Texto exato da coluna `data` de cada linha, como ESTA thread o leu por último
# em `get_all_connections` (ou gravou depois em `update_connection_data`). O
# payload é regravado inteiro, a partir do retrato tirado no começo do ciclo:
# sem conferir que a linha ainda é a que foi lida, um token que o gateway
# renovou no meio do ciclo era apagado pelo retrato velho.
#
# Por thread, e não global: o painel lê as conexões noutra thread enquanto o
# ciclo roda, e uma memória comum trocaria o retrato do ciclo pelo texto novo --
# a conferência passaria e o que o gateway escreveu seria sobrescrito do mesmo
# jeito.
_linhas_lidas = threading.local()


# A cura para o banco que existe mas que ESTE usuario nao alcanca. Ha variantes
# do gateway que rodam com uid proprio e fecham o diretorio de dados so para
# si; o sincronizador que sobe com outro uid nao enxerga nem o arquivo.
CURA_DE_PERMISSAO = (
    "Run the synchronizer with the same uid:gid as the gateway (the user: line of the "
    "compose file) and with the gateway's data volume mounted read-write."
)

# O que o SQLite responde quando o arquivo existe e o sistema nega a este
# usuario a leitura ou a escrita.
RECUSAS_DO_SQLITE = ("unable to open database file", "readonly database")

# Onde o gateway guardava o estado antes do banco SQLite, e onde alguns forks
# (o n9router, por exemplo) ainda guardam: um JSON unico na pasta de dados.
ARQUIVO_DE_ESTADO_JSON = "db.json"


def banco_em_json(db_path: str) -> str:
    """Por que esperar pelo banco nao adianta; "" quando adianta ou ele ja existe.

    So responde quando o SQLite NAO existe e ha um ``db.json`` na pasta do banco
    ou na de cima (o banco fica em ``<dados>/db/data.sqlite`` e o JSON em
    ``<dados>/db.json``). Um gateway assim nunca vai criar o banco: o
    sincronizador ficava para sempre "aguardando", com ``--once`` saindo em 0.
    So olha se o arquivo existe; nao o abre.
    """
    if not db_path or os.path.exists(db_path):
        return ""
    pasta = os.path.dirname(os.path.abspath(db_path))
    for onde in (pasta, os.path.dirname(pasta)):
        achado = os.path.join(onde, ARQUIVO_DE_ESTADO_JSON)
        if os.path.isfile(achado):
            return (
                f"No SQLite database at {db_path}, and {achado} exists: this gateway keeps its "
                f"state in a JSON file (n9router does, and so did {NOME_DO_GATEWAY} before it "
                f"moved to SQLite). {NOME_DO_PRODUTO} works only with the SQLite store. If the "
                "gateway is still starting or migrating, the next cycle finds the database."
            )
    return ""


def banco_sem_permissao(db_path: str, erro: Optional[BaseException] = None) -> str:
    """Por que ESTE usuario nao pode usar o banco, ja com a cura; "" quando pode.

    Banco que ainda nao existe NAO e falta de permissao: o gateway o cria ao
    ser usado pela primeira vez, e esperar e o certo. Falta de permissao e o
    arquivo -- ou o diretorio dele -- existir e o sistema negar o acesso.
    ``os.path.exists`` nao distingue os dois: responde False tanto para "nao
    existe" quanto para "nao posso olhar", e o sincronizador ficava para sempre
    a espera de um banco que ja estava la.

    Sem ``erro``, a pergunta e feita ao sistema. Com ``erro`` -- o que uma
    leitura ou uma escrita levantou --, a resposta diz se ele foi uma recusa de
    acesso do SQLite.
    """
    if os.path.isdir(db_path):
        # Um diretorio no lugar do arquivo tambem "nao abre", e nao por falta
        # de permissao: a cura seria outra.
        return ""
    if erro is None:
        try:
            os.stat(db_path)
        except PermissionError as negado:
            causa = negado.strerror or "Permission denied"
        except OSError:
            return ""  # ainda nao existe
        else:
            if os.access(db_path, os.R_OK | os.W_OK):
                return ""
            causa = "not readable and writable by this user"
    elif isinstance(erro, sqlite3.Error) and any(r in str(erro) for r in RECUSAS_DO_SQLITE):
        causa = str(erro)
    else:
        return ""

    # O dono do caminho mais proximo que da para olhar e, quase sempre, o uid
    # do gateway: e o numero que o operador precisa por na linha ``user:``.
    dono = ""
    caminho = db_path
    while caminho and not dono:
        try:
            visto = os.stat(caminho)
            dono = f" and {caminho} belongs to {visto.st_uid}:{visto.st_gid}"
        except OSError:
            if os.path.dirname(caminho) == caminho:
                break
            caminho = os.path.dirname(caminho)
    uid = getattr(os, "getuid", lambda: "?")()
    gid = getattr(os, "getgid", lambda: "?")()
    return (
        f"No access to the gateway database {db_path} ({causa}): this process runs as "
        f"uid:gid {uid}:{gid}{dono}. {CURA_DE_PERMISSAO}"
    )


def get_db_connection(db_path: str) -> sqlite3.Connection:
    """Open connection to SQLite with timeout and Row factory."""
    if not os.path.exists(db_path):
        negado = banco_sem_permissao(db_path)
        if negado:
            raise PermissionError(negado)
        raise FileNotFoundError(f"SQLite database not found at: {db_path}")
    try:
        conn = sqlite3.connect(db_path, timeout=15.0)
    except sqlite3.Error as erro:
        negado = banco_sem_permissao(db_path, erro)
        if negado:
            raise PermissionError(negado) from erro
        raise
    conn.row_factory = sqlite3.Row
    return conn


# Colunas de providerConnections que este modulo le e grava SEM conferir antes
# se existem (get_all_connections, update_connection_data, upsert_connection).
COLUNAS_USADAS = ("id", "provider", "name", "data", "createdAt", "updatedAt")


def banco_gravavel(db_path: str) -> bool:
    """Se este processo consegue ler E gravar o banco: sem isso nenhum ciclo conclui.

    E a pergunta do ``/healthz``. Um banco legivel e nao gravavel (o caso do
    ``user:`` diferente do uid do gateway) lista conexoes no ``--status`` e
    falha em todo ciclo; dizer "saudavel" ali escondia o defeito.
    """
    return not banco_sem_permissao(db_path)


def banco_utilizavel(db_path: str) -> Tuple[bool, str]:
    """Diz se o arquivo em `db_path` e um banco que este sincronizador sabe ler.

    Devolve `(True, "")` ou `(False, motivo)`. NUNCA cria nem modifica nada: o
    arquivo e aberto em modo somente leitura e so o schema e consultado. O
    motivo e uma frase curta, pronta para o log, e nunca traz credencial.

    Existe porque um arquivo no caminho certo nao e, so por isso, o banco deste
    gateway: pode ser o de outro projeto, um arquivo corrompido ou um banco sem
    a tabela de conexoes. Contra eles o ciclo terminava numa mensagem crua do
    SQLite, depois de ja ter tentado os combos.
    """
    if not db_path or not os.path.exists(db_path):
        return False, (
            banco_sem_permissao(db_path)
            or banco_em_json(db_path)
            or f"SQLite database not found at: {db_path}"
        )
    if os.path.isdir(db_path):
        return False, f"{db_path} is a directory, not a database file"

    # Somente leitura, e sem deixar rastro: num banco em WAL que ninguem tem
    # aberto, ate um leitor faz o SQLite criar `-shm` e `-wal` ao lado. Sem
    # `-wal` no disco nao ha nada fora do arquivo principal para ler, e
    # `immutable=1` le so ele. Com `-wal` presente (o gateway esta no ar) os
    # dois ja existem e a leitura comum os aproveita.
    uri = Path(os.path.abspath(db_path)).as_uri() + "?mode=ro"
    if not os.path.exists(db_path + "-wal"):
        uri += "&immutable=1"
    conn = None
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=15.0)
        colunas = {
            str(linha[1]).lower()
            for linha in conn.execute("PRAGMA table_info(providerConnections)")
        }
    except sqlite3.Error as erro:
        return False, banco_sem_permissao(db_path, erro) or f"{erro} ({db_path})"
    finally:
        if conn is not None:
            conn.close()

    if not colunas:
        return False, (
            f"{db_path} is not a {NOME_DO_GATEWAY} database: "
            "the providerConnections table is missing"
        )
    faltam = [nome for nome in COLUNAS_USADAS if nome.lower() not in colunas]
    if faltam:
        return False, (
            f"{db_path} is not a {NOME_DO_GATEWAY} database: "
            f"providerConnections has no column {', '.join(faltam)}"
        )
    return True, ""


# O `/healthz` responde sem sessão: a resposta vale por alguns segundos, para que
# repeti-lo não abra o SQLite a cada pedido.
VALIDADE_DA_PRONTIDAO_SEGUNDOS = 5.0
_prontidao: Dict[str, Tuple[float, bool]] = {}


def banco_pronto(db_path: str) -> bool:
    """Se o banco é deste gateway e pode ser gravado, com a resposta guardada por pouco tempo."""
    agora = time.monotonic()
    visto = _prontidao.get(db_path)
    if visto is None or agora - visto[0] >= VALIDADE_DA_PRONTIDAO_SEGUNDOS:
        pronto = bool(db_path) and banco_utilizavel(db_path)[0] and banco_gravavel(db_path)
        visto = _prontidao[db_path] = (agora, pronto)
    return visto[1]


_ACCOUNT_COLUMNS = ("isActive", "email", "authType", "accountId", "userId", "tenantId")


def get_all_connections(db_path: str) -> List[ConnectionRecord]:
    """Retrieve all registered connections from the gateway."""
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM providerConnections")
        rows = cursor.fetchall()
        result = []
        for r in rows:
            record = ConnectionRecord(
                id=r["id"],
                provider=r["provider"],
                name=r["name"],
                created_at=r["createdAt"],
                updated_at=r["updatedAt"],
                data_raw=r["data"],
                columns={name: r[name] for name in _ACCOUNT_COLUMNS if name in r.keys()},
            )
            # Only a JSON object is a payload. A list, null or a bare value
            # would break every reader that asks the record for a field. The
            # stored text stays in data_raw, and the cycle leaves such a row
            # exactly as it is.
            if not isinstance(record.data, dict):
                record.data = {}
            result.append(record)
        # Remember the exact stored text of every row: update_connection_data
        # only writes a row that still holds it.
        _linhas_lidas.textos = {(db_path, r["id"]): r["data"] for r in rows}
        _linhas_lidas.cofre = cofre = _linhas_no_cofre(conn, db_path)
        for record in result:
            record.encrypted_credential = cofre.get((db_path, record.id)) or _tipo_protegido(record.data)
        return result
    finally:
        conn.close()


# Colunas em que as reescritas em Go guardam, cifrados, os segredos que tiram
# de `data` quando o cofre delas esta ligado (ROUTER_MASTER_KEY).
COLUNAS_DO_COFRE = ("secretCiphertext", "tokenCiphertext", "refreshCiphertext")

# Os campos de `data` que são credencial: com um deles cifrado, a linha só é monitorada.
CREDENTIAL_FIELDS = ("accessToken", "refreshToken", "apiKey", "clientSecret")


def _tipo_protegido(data: Dict[str, Any]) -> str:
    """"oauth" ou "api_key" quando um campo de credencial está cifrado em `data`; senão ""."""
    values = [data.get(nome) for nome in CREDENTIAL_FIELDS]
    if not any(credencial_protegida(v) and not empty_envelope(v) for v in values):
        return ""
    return "oauth" if data.get("accessToken") or data.get("refreshToken") else "api_key"


def _linhas_no_cofre(conn: sqlite3.Connection, db_path: str) -> Dict[Tuple[str, str], str]:
    """``(db_path, id)`` das linhas com segredo no cofre do gateway -> ``"oauth"`` ou ``"api_key"``."""
    existentes = {linha[1] for linha in conn.execute("PRAGMA table_info(providerConnections)")}
    presentes = [nome for nome in COLUNAS_DO_COFRE if nome in existentes]
    if not presentes:
        return {}
    cheia = "COALESCE({}, '') <> ''".format
    filtro = " OR ".join(cheia(nome) for nome in presentes)
    de_token = " OR ".join(cheia(nome) for nome in presentes if nome != "secretCiphertext") or "0"
    return {
        (db_path, linha[0]): "oauth" if linha[1] else "api_key"
        for linha in conn.execute(f"SELECT id, ({de_token}) FROM providerConnections WHERE {filtro}")
    }


def linha_no_cofre(db_path: str, connection_id: str) -> bool:
    """Se a linha, como ESTA thread a leu por ultimo, tem segredo no cofre do gateway.

    Numa linha assim o `data` nao traz a credencial: ela esta cifrada em outra
    coluna, e o gateway ignora o que for posto em `data`. Um handler que age
    pelo nome do provedor gravaria ali, em claro, o token achado no host -- ao
    lado da credencial que o operador mandou cifrar.
    """
    return (db_path, connection_id) in getattr(_linhas_lidas, "cofre", ())


def _renewal_payload(
    row: sqlite3.Row, snapshot: ConnectionRecord, renewed: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """Keep a rotated token only if the account and its credentials are still the same."""
    if (row["id"] != snapshot.id or row["provider"] != snapshot.provider
            or row["createdAt"] != snapshot.created_at or snapshot.is_disabled):
        return None
    columns = {name: row[name] for name in _ACCOUNT_COLUMNS if name in row.keys()}
    if columns != snapshot.columns or any(row[k] not in (None, "") for k in COLUNAS_DO_COFRE if k in row.keys()):
        return None
    try:
        current = json.loads(row["data"])
    except (ValueError, TypeError):
        return None
    if not isinstance(current, dict) or any(credencial_protegida(current.get(k)) for k in CREDENTIAL_FIELDS):
        return None
    if current == snapshot.data:
        return renewed

    # The provider may already have invalidated the previous refresh token. Compare
    # the OAuth client and account as well as the secrets, including nested logins.
    identity = (*CREDENTIAL_FIELDS, *_ACCOUNT_COLUMNS, "provider", "idToken", "clientId",
                "tokenUrl", "baseUrl", "baseURL", "githubLogin", "githubEmail")
    for before, now in ((snapshot.data, current),
                        (snapshot.data.get("providerSpecificData"), current.get("providerSpecificData"))):
        if before == now:
            continue
        if before is None:
            before = {}
        if now is None:
            now = {}
        if not isinstance(before, dict) or not isinstance(now, dict):
            return None
        if any(before.get(k) != now.get(k) for k in identity):
            return None

    # On conflict only the rotation belongs to us. Preserve the gateway's current
    # cooldown, status and even fields it removed while the HTTP request ran.
    for key in ("accessToken", "refreshToken", "expiresAt", "lastRefreshAt"):
        if key in renewed:
            current[key] = renewed[key]
    return current


def update_connection_data(
    db_path: str, connection_id: str, new_data: Dict[str, Any],
    *, oauth_snapshot: Optional[ConnectionRecord] = None,
) -> bool:
    """Update connection JSON payload and timestamp updatedAt with UTC ISO string.

    A whole payload replaces only the version this thread last read or wrote.
    For OAuth renewals, re-read under a write lock to retain an unrelated edit
    without discarding the rotated tokens. Return False on an unsafe conflict.
    A row this thread never read is matched by id alone outside renewal.
    """
    conn = get_db_connection(db_path)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    try:
        cursor = conn.cursor()
        lidas = getattr(_linhas_lidas, "textos", None)
        if lidas is None:
            lidas = _linhas_lidas.textos = {}
        chave = (db_path, connection_id)
        expected = lidas.get(chave)
        if oauth_snapshot is not None:
            # Acquire the lock only after the provider replied. The account, vault
            # and payload must stay unchanged between this read and our UPDATE.
            cursor.execute("BEGIN IMMEDIATE")
            row = cursor.execute("SELECT * FROM providerConnections WHERE id = ?", (connection_id,)).fetchone()
            if row is None:
                return False
            merged = _renewal_payload(row, oauth_snapshot, new_data)
            if merged is None:
                return False
            new_data = merged
            expected = row["data"]

        # Serialized like the gateway does (compact, non-ASCII as it is), so
        # what did not change keeps the very bytes the gateway wrote.
        data_str = json.dumps(new_data, separators=(",", ":"), ensure_ascii=False)
        try:
            data_str.encode("utf-8")
        except UnicodeEncodeError:
            # Half of a surrogate pair (text the gateway cut in the middle of
            # an emoji and stored as an escape) has no UTF-8 form, and SQLite
            # refuses it: written escaped, as it was stored.
            data_str = json.dumps(new_data, separators=(",", ":"))
        if oauth_snapshot is not None or chave in lidas:
            cursor.execute(
                "UPDATE providerConnections SET data = ?, updatedAt = ? WHERE id = ? AND data IS ?",
                (data_str, now_iso, connection_id, expected),
            )
        else:
            cursor.execute(
                "UPDATE providerConnections SET data = ?, updatedAt = ? WHERE id = ?",
                (data_str, now_iso, connection_id),
            )
        conn.commit()
        if cursor.rowcount > 0:
            # The second write of the same cycle compares against this text.
            lidas[chave] = data_str
            return True
        return False
    finally:
        conn.close()


def upsert_connection(
    db_path: str,
    provider: str,
    name: str,
    data: Dict[str, Any],
    connection_id: Optional[str] = None,
) -> str:
    """Insert or update a connection in SQLite ensuring compatible schema format."""
    conn = get_db_connection(db_path)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    try:
        cursor = conn.cursor()
        cursor.execute("BEGIN IMMEDIATE")
        data_str = json.dumps(data)

        if connection_id:
            cursor.execute("SELECT id FROM providerConnections WHERE id = ?", (connection_id,))
        else:
            cursor.execute("SELECT id FROM providerConnections WHERE provider = ?", (provider,))
        row = cursor.fetchone()

        if row:
            cursor.execute(
                "UPDATE providerConnections SET name = ?, data = ?, updatedAt = ? WHERE id = ?",
                (name, data_str, now_iso, row["id"]),
            )
            conn.commit()
            return row["id"]

        new_id = connection_id or str(uuid.uuid4())
        columns = ["id", "provider", "name", "data", "createdAt", "updatedAt"]
        values = [new_id, provider, name, data_str, now_iso, now_iso]
        schema = {r["name"] for r in cursor.execute("PRAGMA table_info(providerConnections)")}
        if "authType" in schema:
            auth_type = data.get("authType") or (
                "oauth" if data.get("accessToken") or data.get("refreshToken") else "apikey"
            )
            columns.append("authType")
            values.append(auth_type)
        cursor.execute(
            f"INSERT INTO providerConnections ({', '.join(columns)}) "
            f"VALUES ({', '.join('?' for _ in values)})",
            values,
        )
        conn.commit()
        return new_id
    finally:
        conn.close()


def upsert_combos(db_path: str, combos_list: List[tuple]) -> int:
    """
    Register or update combos without violating unique constraint on combos.name.
    combos_list: list of tuples (id, name, kind, models_json)

    Returns how many combos were inserted or updated. A combo whose stored
    models and kind already are the wanted ones is not touched.
    """
    conn = get_db_connection(db_path)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    count = 0
    try:
        cursor = conn.cursor()
        for c_id, c_name, c_kind, c_models in combos_list:
            # Query by name or id
            cursor.execute("SELECT id, models, kind FROM combos WHERE name = ? OR id = ?", (c_name, c_id))
            row = cursor.fetchone()
            if row:
                existing_id = row[0]
                # Rewriting a combo that did not change only moved its
                # updatedAt in every cycle. The models are compared as lists,
                # so the spacing of the stored JSON does not matter.
                try:
                    unchanged = row[2] == c_kind and json.loads(row[1]) == json.loads(c_models)
                except (TypeError, ValueError):
                    unchanged = False
                if unchanged:
                    continue
                cursor.execute(
                    "UPDATE combos SET models = ?, kind = ?, updatedAt = ? WHERE id = ?",
                    (c_models, c_kind, now_iso, existing_id),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO combos (id, name, kind, models, createdAt, updatedAt)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (c_id, c_name, c_kind, c_models, now_iso, now_iso),
                )
            count += 1
        conn.commit()
        return count
    finally:
        conn.close()


def _tabela_existe(conn: sqlite3.Connection, nome: str) -> bool:
    """Se a tabela existe nesta instalacao do gateway.

    O schema do gateway cresce entre versoes. Perguntar antes de consultar e o
    que faz um cartao cair para o estado vazio em vez de derrubar a pagina toda.
    """
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name = ?", (nome,)
    )
    return cursor.fetchone() is not None


def get_all_api_keys(db_path: str) -> List[Dict[str, Any]]:
    """Chaves virtuais emitidas pelo gateway (tabela ``apiKeys``), SEM o segredo.

    Chave virtual e o token que o cliente apresenta ao gateway no lugar da
    credencial do provedor -- todo gateway da familia emite uma, e o painel
    precisa mostrar quais existem e se ainda estao aceitas.

    A coluna ``key`` NAO entra na consulta: o material do token nao tem por que
    sair do banco para desenhar uma tabela. Quem precisa dele para falar com o
    gateway usa ``get_active_api_key``, que existe justamente para deixar esse
    uso visivel num lugar so.
    """
    conn = get_db_connection(db_path)
    try:
        if not _tabela_existe(conn, "apiKeys"):
            return []

        # So pede o que a instalacao realmente tem: uma coluna ausente faria a
        # consulta inteira falhar e o cartao sumir da tela.
        presentes = {linha[1] for linha in conn.execute("PRAGMA table_info(apiKeys)")}
        colunas = [c for c in ("id", "name", "machineId", "isActive", "createdAt") if c in presentes]
        if "id" not in colunas:
            return []

        resultado: List[Dict[str, Any]] = []
        for linha in conn.execute(f"SELECT {', '.join(colunas)} FROM apiKeys"):
            item = dict(linha)
            resultado.append({
                "id": str(item.get("id") or ""),
                "name": item.get("name") or "",
                "machineId": item.get("machineId") or "",
                "createdAt": item.get("createdAt"),
                # Coluna ausente vira o padrao do proprio gateway (chave ativa).
                # Assumir o contrario pintaria de vermelho toda chave de uma
                # instalacao antiga.
                "isActive": bool(item["isActive"]) if item.get("isActive") is not None else True,
            })
        resultado.sort(key=lambda k: (k["name"] or k["id"]).lower())
        return resultado
    finally:
        conn.close()


# Chaves do envelope AES-GCM com que uma das variantes do gateway cifra as
# credenciais em repouso.
CHAVES_DO_ENVELOPE = ("v", "iv", "tag", "data")


def credencial_protegida(valor: Any) -> bool:
    """Se o gateway cifrou este valor em repouso e ele NAO e a credencial em claro.

    Sao duas formas na familia: o texto que comeca por ``enc:`` e o envelope
    AES-GCM, um objeto com as chaves ``v``, ``iv``, ``tag`` e ``data`` -- que a
    variante que o usa grava como texto JSON dentro do proprio campo. Um valor
    assim nunca pode sair numa requisicao: ele nao autentica, e a recusa que
    voltaria nao diz nada sobre a credencial.
    """
    if looks_encrypted(valor):
        return True
    if isinstance(valor, str) and valor.lstrip().startswith("{"):
        try:
            valor = json.loads(valor)
        except ValueError:
            return False
    return isinstance(valor, dict) and all(chave in valor for chave in CHAVES_DO_ENVELOPE)


def empty_envelope(value: Any) -> bool:
    """True for an envelope that encrypts nothing.

    One variant stores an envelope with an empty ``data`` for a connection that
    has no key at all. There is no credential behind it, so it must not take a
    keyless local instance out of the health check.
    """
    if not credencial_protegida(value) or looks_encrypted(value):
        return False
    if isinstance(value, str):
        value = json.loads(value)
    return value.get("data") == ""


# O que algumas variantes do gateway guardam na coluna ``key`` no lugar do
# segredo, quando a chave e criada pelo painel delas: so o hash.
MARCADORES_DE_HASH = ("argon2id:", "sha256:")

# Sinais de valor mascarado para exibicao ("sk-abc***1234").
SINAIS_DE_MASCARA = ("*", "...")


def _chave_utilizavel(valor: Any) -> bool:
    """Se o valor guardado pode ser o segredo que vai no cabecalho ``Authorization``.

    Chave guardada so como hash (um byte NUL seguido de ``argon2id:`` numa
    variante, ``sha256:...`` em outra) ou mascarada nao autentica ninguem, e um
    caractere de controle no cabecalho faz o gateway recusar a requisicao
    inteira com 400 -- o painel dizia que o gateway nao tinha respondido.
    Caractere fora do ASCII tambem nao cabe num cabecalho, e e o que as
    mascaras com reticencias ou marcadores usam. E um valor cifrado em repouso
    (``credencial_protegida``) nao sai em requisicao nenhuma.
    """
    if not isinstance(valor, str) or not valor or credencial_protegida(valor):
        return False
    if any(ord(c) < 32 or ord(c) >= 127 for c in valor):
        return False
    return not any(sinal in valor for sinal in MARCADORES_DE_HASH + SINAIS_DE_MASCARA)


def get_active_api_key(db_path: str) -> str:
    """Uma chave ATIVA do gateway, e o unico lugar que le a coluna ``key``.

    Existe para um uso so: o cabecalho ``Authorization`` da leitura do catalogo
    de modelos. O gateway monta ``/v1/models`` em tempo de requisicao, a partir
    do registro estatico somado as conexoes vivas -- nao ha tabela de modelos
    para ler, entao a rota HTTP e a unica fonte, e ela so responde a uma chave
    que o proprio gateway emitiu.

    (O irmao cujo gateway guarda o catalogo o le direto do banco, no namespace
    ``syncedAvailableModels``, e por isso nao precisa de chave nenhuma. A
    diferenca e do gateway, nao de criterio.)

    O valor volta daqui apenas para virar cabecalho: nao e renderizado, nao
    entra em log e nao passa por argv. String vazia quando nao ha chave ativa --
    o cartao cai para o estado vazio dizendo exatamente isso.

    As chaves ativas sao percorridas da mais antiga para a mais nova, e a
    primeira que PODE ser um segredo e a que volta (veja ``_chave_utilizavel``);
    chave cujo ``expiresAt`` ja passou e pulada.
    Quando todas estao guardadas so como hash, a resposta e a mesma string
    vazia: quem precisa do catalogo nesse gateway informa a chave em
    ROUTER_API_KEY.
    """
    conn = get_db_connection(db_path)
    try:
        if not _tabela_existe(conn, "apiKeys"):
            return ""
        # Chave com prazo vencido continua ``isActive = 1`` no banco, e o gateway
        # a recusa: escolhe-la deixava o cartao em "o gateway nao respondeu"
        # com uma chave valida logo abaixo. A coluna nao existe em toda variante.
        colunas = {linha[1] for linha in conn.execute("PRAGMA table_info(apiKeys)")}
        validade = ", expiresAt" if "expiresAt" in colunas else ""
        cursor = conn.execute(
            f"SELECT key{validade} FROM apiKeys WHERE isActive = 1 ORDER BY createdAt ASC"
        )
        agora_ms = int(time.time() * 1000)
        for linha in cursor:
            if validade:
                vence_ms = to_epoch_ms(linha[1])
                if vence_ms is not None and vence_ms <= agora_ms:
                    continue
            if _chave_utilizavel(linha[0]):
                return linha[0]
        return ""
    except sqlite3.Error:
        # Instalacao sem a coluna ``key``: sem chave, sem catalogo, sem queda.
        return ""
    finally:
        conn.close()


def get_all_combos(db_path: str) -> List[Dict[str, Any]]:
    """Return all registered combos from database."""
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, kind, models, updatedAt FROM combos ORDER BY name ASC")
        rows = cursor.fetchall()
        result = []
        for r in rows:
            try:
                models = json.loads(r["models"])
            except Exception:
                models = []
            result.append({
                "id": r["id"],
                "name": r["name"],
                "kind": r["kind"],
                "models": models,
                "updatedAt": r["updatedAt"],
            })
        return result
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Catálogo de modelos: HTTP, e não SQL
# ---------------------------------------------------------------------------
#
# A rota exige uma chave que o próprio gateway emitiu. Ela vem de
# `get_active_api_key`, vira cabeçalho `Authorization` e morre aqui: não é
# renderizada, não entra em log e não passa por argv.

# Resultados possiveis da leitura. Sao tres porque "vazio" nao explica nada: o
# operador precisa distinguir "o gateway nao publica modelo nenhum" de "nao deu
# para perguntar", e a tela diz qual dos tres aconteceu.
CATALOGO_OK = "ok"
CATALOGO_SEM_CHAVE = "no_key"
CATALOGO_INACESSIVEL = "unreachable"

# Timeout curto: a pagina e montada no servidor e o operador espera por ela.
CATALOG_TIMEOUT_SECONDS = 6.0

USER_AGENT = f"{NOME_DO_PRODUTO}/1.0"

# O gateway publica os combos no MESMO catalogo, marcados com este dono. Eles
# ficam de fora daqui porque ja tem cartao proprio -- lista-los duas vezes faria
# a contagem de modelos mentir.
DONO_DE_COMBO = "combo"


def fetch_gateway_models(
    router_url: str,
    api_key: str,
    timeout: float = CATALOG_TIMEOUT_SECONDS,
    opener: Optional[Any] = None,
) -> Tuple[str, List[Dict[str, Any]]]:
    """Le ``/v1/models`` do gateway e devolve ``(estado, entradas)``.

    Nunca levanta excecao: o painel inteiro nao pode cair porque o catalogo de
    um cartao nao respondeu.
    """
    if not router_url:
        return CATALOGO_INACESSIVEL, []
    if not api_key:
        return CATALOGO_SEM_CHAVE, []

    url = f"{router_url.rstrip('/')}/v1/models"
    requisicao = urllib.request.Request(url, method="GET")
    requisicao.add_header("User-Agent", USER_AGENT)
    # Cabecalho que NAO acompanha redirecionamento: o ``urllib`` reenvia os
    # cabecalhos comuns ao destino de um 3xx, e a chave do gateway iria parar
    # no host que a resposta apontou, sem ninguem ter decidido isso.
    requisicao.add_unredirected_header("Authorization", f"Bearer {api_key}")

    enviar = opener or urllib.request.urlopen
    try:
        with enviar(requisicao, timeout=timeout) as resposta:
            corpo = resposta.read().decode("utf-8", errors="replace")
        dados = json.loads(corpo) if corpo.strip() else {}
    except (urllib.error.URLError, OSError, ValueError):
        # URLError cobre o HTTPError (401 de chave recusada, 5xx do gateway);
        # ValueError, a resposta que nao e JSON. Em todos, o fato observavel e o
        # mesmo: nao ha catalogo para mostrar.
        return CATALOGO_INACESSIVEL, []

    entradas = dados.get("data") if isinstance(dados, dict) else dados
    if not isinstance(entradas, list):
        return CATALOGO_INACESSIVEL, []

    modelos = []
    for entrada in entradas:
        if not isinstance(entrada, dict):
            continue
        identificador = entrada.get("id")
        dono = str(entrada.get("owned_by") or "")
        if not identificador or dono == DONO_DE_COMBO:
            continue
        modelos.append({
            "id": str(identificador),
            "name": entrada.get("name") or str(identificador),
            "provider": dono,
            "source": entrada.get("root") or "",
            "supportedEndpoints": entrada.get("supportedEndpoints") or [],
        })

    modelos.sort(key=lambda m: (m["provider"].lower(), m["id"].lower()))
    return CATALOGO_OK, modelos


# The catalogue names a provider by its short alias (the gateway's provider registry,
# release 0.6.5); the connections table names it by id.
PROVIDER_IDS_OF_ALIAS = {
    "ag": ("antigravity", "google"), "gc": ("gemini-cli",), "cc": ("claude",), "cx": ("codex",),
    "cu": ("cursor",), "gh": ("github",), "kr": ("kiro",), "cl": ("cline",), "kc": ("kilocode",),
    "if": ("iflow",), "ocg": ("opencode-go",), "ocz": ("opencode-zen",),
}

# Best first: the gateway answers with any account of the provider that works.
_HEALTH_BEST_FIRST = (
    HEALTH_ACTIVE, HEALTH_NO_EXPIRATION, HEALTH_EXPIRING_SOON, HEALTH_UNKNOWN_EXPIRY,
    HEALTH_RATE_LIMITED, HEALTH_NOT_CHECKED, HEALTH_UNKNOWN,
)


def _health_rank(connection: ConnectionRecord) -> int:
    if connection.is_disabled:
        return len(_HEALTH_BEST_FIRST) + 1
    state = connection.health_status
    return _HEALTH_BEST_FIRST.index(state) if state in _HEALTH_BEST_FIRST else len(_HEALTH_BEST_FIRST)


def build_registered_models(
    entries: List[Dict[str, Any]], connections: List[ConnectionRecord]
) -> List[RegisteredModelRecord]:
    """Amarra cada modelo a conexao que o serve, pelo nome do provedor.

    O ``owned_by`` que o gateway devolve e o alias do provedor ("groq",
    "gemini", "ag"), traduzido para o valor da coluna ``provider`` em
    ``providerConnections``. Com varias contas do mesmo provedor vale a melhor:
    o gateway responde com qualquer uma que funcione.
    Quando nao ha conexao com aquele nome, o modelo vem do registro estatico do
    gateway e fica sem dona -- e ai a linha diz "nao verificado" em vez de
    herdar a saude de alguem.
    """
    por_provedor: Dict[str, List[ConnectionRecord]] = {}
    for conexao in connections:
        por_provedor.setdefault(str(conexao.provider or "").lower(), []).append(conexao)

    def dona(alias: str) -> Optional[ConnectionRecord]:
        ids = PROVIDER_IDS_OF_ALIAS.get(alias, ()) + (alias,)
        contas = [c for i in dict.fromkeys(ids) if i for c in por_provedor.get(i, [])]
        return min(contas, key=_health_rank, default=None)

    return [
        RegisteredModelRecord.from_entry(entrada, dona(str(entrada.get("provider") or "").lower()))
        for entrada in entries
    ]


# ---------------------------------------------------------------------------
# A costura: a única função que `web.py` chama para saber o que desenhar
# ---------------------------------------------------------------------------


def sondar(router_url: str) -> Dict[str, Any]:
    """Diz se o gateway responde, e em quanto tempo.

    Sem cache: quem decide guardar o resultado é `web.py`, que é comum aos três.
    Aqui mora só o que é específico deste gateway -- o endereço que se pergunta
    e o que conta como "respondeu".
    """
    if not router_url:
        return {"url": router_url, "online": True, "statusCode": 200, "latencyMs": 0}
    comeco = time.time()
    try:
        pedido = urllib.request.Request(
            router_url, headers={"User-Agent": f"{NOME_DO_PRODUTO}-Healthcheck/1.0"}
        )
        with urllib.request.urlopen(pedido, timeout=TIMEOUT_DE_SONDAGEM) as resposta:
            codigo = resposta.status
    except urllib.error.HTTPError as erro:
        codigo = erro.code
    except Exception:
        codigo = 0
    return {
        "url": router_url,
        "online": 0 < codigo < 500,
        "statusCode": codigo,
        "latencyMs": int((time.time() - comeco) * 1000),
    }


def carregar_painel(settings: Any) -> Dict[str, Any]:
    """Lê deste gateway tudo o que a tela precisa, com as oito chaves de sempre.

    Assinatura fixa nos três irmãos, e as MESMAS oito chaves sempre presentes:

        connections   conexões de provedor cadastradas
        keys          chaves virtuais emitidas pelo gateway, sem o segredo
        models        catálogo de modelos que o gateway publica
        combos        combos de resiliência e fallback
        findings      achados de coerência de limites -- vazio aqui: este
                      gateway não tem orçamento nem teto por chave para conferir
        counters      quantidades já contadas, para o cartão de métricas
        probe         resultado da sondagem, ou vazio se ninguém sondou
        model_states  estado da leitura do catálogo, por fonte

    Uma chave que este gateway não tem vem VAZIA, e nunca ausente: a tela
    desenha o cartão em estado vazio, que é comportamento que os três já têm.
    Omitir a chave transformaria a ausência de dado num `KeyError` no render.
    """
    db_path = getattr(settings, "db_path", "") or ""
    router_url = getattr(settings, "router_url", "") or ""
    banco_existe = bool(db_path and os.path.exists(db_path))
    # De um banco que nao e deste gateway nao se le nada: nem conexao, nem
    # combo, nem a chave que autentica a leitura do catalogo.
    utilizavel = banco_existe and banco_utilizavel(db_path)[0]

    conexoes: List[Any] = []
    combos: List[Dict[str, Any]] = []
    chaves: List[Any] = []
    if utilizavel:
        try:
            conexoes = get_all_connections(db_path)
        except Exception:
            conexoes = []
        try:
            combos = get_all_combos(db_path)
        except Exception:
            combos = []
        try:
            chaves = [VirtualKeyRecord.from_row(linha) for linha in get_all_api_keys(db_path)]
        except Exception:
            chaves = []

    estado_do_catalogo, entradas = CATALOGO_INACESSIVEL, []
    if utilizavel:
        estado_do_catalogo, entradas = ler_catalogo(
            router_url, db_path, getattr(settings, "router_api_key", "") or ""
        )
    modelos = build_registered_models(entradas, conexoes)

    return {
        "connections": conexoes,
        "keys": chaves,
        "models": modelos,
        "combos": combos,
        # Este gateway não guarda orçamento nem teto por chave: não há o que
        # conferir, e a lista vazia é a resposta honesta.
        "findings": [],
        "counters": {
            "connections": len(conexoes),
            "keys": len(chaves),
            "models": len(modelos),
            "combos": len(combos),
            "findings": 0,
        },
        # Quem sonda é `web.py`, que guarda o resultado em cache; aqui a chave
        # existe para que o formato do retorno seja o mesmo nos três.
        "probe": {},
        "model_states": {
            "catalog": estado_do_catalogo,
            # "missing" quando o arquivo nao existe (ou nao da para olhar);
            # "incompatible" quando existe e nao e um banco deste gateway.
            "db": "ok" if utilizavel else (
                "incompatible" if banco_existe or banco_em_json(db_path) else "missing"
            ),
        },
    }


def esquece_o_catalogo() -> None:
    """Descarta o catálogo memorizado para que a próxima leitura vá à rede.

    Chamado depois de uma ação do operador: sem isto, o painel continuaria a
    mostrar por até dois minutos o estado anterior ao que ele acabou de fazer.
    """
    with _trava_do_catalogo:
        _catalogo_memorizado.clear()


def ler_catalogo(
    router_url: str, db_path: str, router_api_key: str = ""
) -> Tuple[str, List[Dict[str, Any]]]:
    """Catálogo do gateway, memorizado por `TTL_DO_CATALOGO`.

    A chave que autentica a leitura vive só nesta pilha de chamada: entra no
    cabeçalho `Authorization` dentro de `fetch_gateway_models` e NÃO é
    memorizada -- o cache guarda apenas o resultado.

    `router_api_key` é a chave que o operador informou em ROUTER_API_KEY.
    Quando existe, é ela que vai no cabeçalho e a coluna `key` do banco nem é
    lida: há variantes do gateway que guardam ali só o hash.
    """
    if not db_path or not os.path.exists(db_path):
        return CATALOGO_INACESSIVEL, []

    agora = time.time()
    with _trava_do_catalogo:
        gravado_em, resultado = _catalogo_memorizado.get(router_url, (0.0, None))
        if resultado is not None and (agora - gravado_em) < TTL_DO_CATALOGO:
            return resultado

    try:
        resultado = fetch_gateway_models(router_url, router_api_key or get_active_api_key(db_path))
    except Exception:
        # Banco travado, arquivo sumindo no meio da leitura: o cartao cai para o
        # estado vazio em vez de levar a pagina inteira junto.
        resultado = (CATALOGO_INACESSIVEL, [])

    # The first key may be created at any moment: that answer is not worth keeping.
    if resultado[0] != CATALOGO_SEM_CHAVE:
        with _trava_do_catalogo:
            _catalogo_memorizado[router_url] = (agora, resultado)
    return resultado
