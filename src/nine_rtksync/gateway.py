"""Tudo o que sabe o que ESTE gateway guarda, e onde.

Junto de `identity.py`, é o único módulo do pacote que pode divergir dos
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
from .identity import GATEWAY_NAME, PRODUCT_NAME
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
PROBE_TIMEOUT = 3.0

# Tempo de vida do catalogo memorizado. Ele sai de uma requisicao HTTP a este
# gateway e muda de hora em hora, nao de segundo em segundo: relê-lo a cada
# desenho da pagina cobraria uma viagem de rede por F5. O cache fica AQUI, e nao
# em web.py, porque o custo que ele evita e deste gateway -- o irmao que guarda
# o catalogo no proprio banco nao paga viagem nenhuma e nao precisa de cache.
CATALOG_TTL = 120.0

_cached_catalog: Dict[str, tuple] = {}
_catalog_lock = threading.Lock()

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
_rows_read = threading.local()


# A cura para o banco que existe mas que ESTE usuario nao alcanca. Ha variantes
# do gateway que rodam com uid proprio e fecham o diretorio de dados so para
# si; o sincronizador que sobe com outro uid nao enxerga nem o arquivo.
PERMISSION_FIX = (
    "Run the synchronizer with the same uid:gid as the gateway (the user: line of the "
    "compose file) and with the gateway's data volume mounted read-write."
)

# O que o SQLite responde quando o arquivo existe e o sistema nega a este
# usuario a leitura ou a escrita.
SQLITE_REFUSALS = ("unable to open database file", "readonly database")

# Onde o gateway guardava o estado antes do banco SQLite, e onde alguns forks
# (o n9router, por exemplo) ainda guardam: um JSON unico na pasta de dados.
JSON_STATE_FILE = "db.json"


def find_json_state(db_path: str) -> str:
    """Por que esperar pelo banco nao adianta; "" quando adianta ou ele ja existe.

    So responde quando o SQLite NAO existe e ha um ``db.json`` na pasta do banco
    ou na de cima (o banco fica em ``<dados>/db/data.sqlite`` e o JSON em
    ``<dados>/db.json``). Um gateway assim nunca vai criar o banco: o
    sincronizador ficava para sempre "aguardando", com ``--once`` saindo em 0.
    So olha se o arquivo existe; nao o abre.
    """
    if not db_path or os.path.exists(db_path):
        return ""
    folder = os.path.dirname(os.path.abspath(db_path))
    for location in (folder, os.path.dirname(folder)):
        found_path = os.path.join(location, JSON_STATE_FILE)
        if os.path.isfile(found_path):
            return (
                f"No SQLite database at {db_path}, and {found_path} exists: this gateway keeps its "
                f"state in a JSON file (n9router does, and so did {GATEWAY_NAME} before it "
                f"moved to SQLite). {PRODUCT_NAME} works only with the SQLite store. If the "
                "gateway is still starting or migrating, the next cycle finds the database."
            )
    return ""


def db_permission_error(db_path: str, error: Optional[BaseException] = None) -> str:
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
    if error is None:
        try:
            os.stat(db_path)
        except PermissionError as denied:
            cause = denied.strerror or "Permission denied"
        except OSError:
            return ""  # ainda nao existe
        else:
            if os.access(db_path, os.R_OK | os.W_OK):
                return ""
            cause = "not readable and writable by this user"
    elif isinstance(error, sqlite3.Error) and any(r in str(error) for r in SQLITE_REFUSALS):
        cause = str(error)
    else:
        return ""

    # O dono do caminho mais proximo que da para olhar e, quase sempre, o uid
    # do gateway: e o numero que o operador precisa por na linha ``user:``.
    owner = ""
    path = db_path
    while path and not owner:
        try:
            info = os.stat(path)
            owner = f" and {path} belongs to {info.st_uid}:{info.st_gid}"
        except OSError:
            if os.path.dirname(path) == path:
                break
            path = os.path.dirname(path)
    uid = getattr(os, "getuid", lambda: "?")()
    gid = getattr(os, "getgid", lambda: "?")()
    return (
        f"No access to the gateway database {db_path} ({cause}): this process runs as "
        f"uid:gid {uid}:{gid}{owner}. {PERMISSION_FIX}"
    )


def get_db_connection(db_path: str) -> sqlite3.Connection:
    """Open connection to SQLite with timeout and Row factory."""
    if not os.path.exists(db_path):
        denied = db_permission_error(db_path)
        if denied:
            raise PermissionError(denied)
        raise FileNotFoundError(f"SQLite database not found at: {db_path}")
    try:
        conn = sqlite3.connect(db_path, timeout=15.0)
    except sqlite3.Error as error:
        denied = db_permission_error(db_path, error)
        if denied:
            raise PermissionError(denied) from error
        raise
    conn.row_factory = sqlite3.Row
    return conn


# Colunas de providerConnections que este modulo le e grava SEM conferir antes
# se existem (get_all_connections, update_connection_data, upsert_connection).
USED_COLUMNS = ("id", "provider", "name", "data", "createdAt", "updatedAt")


def db_is_writable(db_path: str) -> bool:
    """Se este processo consegue ler E gravar o banco: sem isso nenhum ciclo conclui.

    E a pergunta do ``/healthz``. Um banco legivel e nao gravavel (o caso do
    ``user:`` diferente do uid do gateway) lista conexoes no ``--status`` e
    falha em todo ciclo; dizer "saudavel" ali escondia o defeito.
    """
    return not db_permission_error(db_path)


def db_is_usable(db_path: str) -> Tuple[bool, str]:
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
            db_permission_error(db_path)
            or find_json_state(db_path)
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
        columns = {
            str(row[1]).lower()
            for row in conn.execute("PRAGMA table_info(providerConnections)")
        }
    except sqlite3.Error as error:
        return False, db_permission_error(db_path, error) or f"{error} ({db_path})"
    finally:
        if conn is not None:
            conn.close()

    if not columns:
        return False, (
            f"{db_path} is not a {GATEWAY_NAME} database: "
            "the providerConnections table is missing"
        )
    missing = [name for name in USED_COLUMNS if name.lower() not in columns]
    if missing:
        return False, (
            f"{db_path} is not a {GATEWAY_NAME} database: "
            f"providerConnections has no column {', '.join(missing)}"
        )
    return True, ""


# O `/healthz` responde sem sessão: a resposta vale por alguns segundos, para que
# repeti-lo não abra o SQLite a cada pedido.
READINESS_TTL_SECONDS = 5.0
_readiness: Dict[str, Tuple[float, bool]] = {}


def db_is_ready(db_path: str) -> bool:
    """Se o banco é deste gateway e pode ser gravado, com a resposta guardada por pouco tempo."""
    now = time.monotonic()
    cached = _readiness.get(db_path)
    if cached is None or now - cached[0] >= READINESS_TTL_SECONDS:
        ready = bool(db_path) and db_is_usable(db_path)[0] and db_is_writable(db_path)
        cached = _readiness[db_path] = (now, ready)
    return cached[1]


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
                columns={name: r[name] for name in ("isActive", "email") if name in r.keys()},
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
        _rows_read.text_columns = {(db_path, r["id"]): r["data"] for r in rows}
        _rows_read.vault = vault = _vault_rows(conn, db_path)
        for record in result:
            record.encrypted_credential = vault.get((db_path, record.id)) or _protected_type(record.data)
        return result
    finally:
        conn.close()


# Colunas em que as reescritas em Go guardam, cifrados, os segredos que tiram
# de `data` quando o cofre delas esta ligado (ROUTER_MASTER_KEY).
VAULT_COLUMNS = ("secretCiphertext", "tokenCiphertext", "refreshCiphertext")

# Os campos de `data` que são credencial: com um deles cifrado, a linha só é monitorada.
CREDENTIAL_FIELDS = ("accessToken", "refreshToken", "apiKey", "clientSecret")


def _protected_type(data: Dict[str, Any]) -> str:
    """"oauth" ou "api_key" quando um campo de credencial está cifrado em `data`; senão ""."""
    values = [data.get(name) for name in CREDENTIAL_FIELDS]
    if not any(credential_is_protected(v) and not empty_envelope(v) for v in values):
        return ""
    return "oauth" if data.get("accessToken") or data.get("refreshToken") else "api_key"


def _vault_rows(conn: sqlite3.Connection, db_path: str) -> Dict[Tuple[str, str], str]:
    """``(db_path, id)`` das linhas com segredo no cofre do gateway -> ``"oauth"`` ou ``"api_key"``."""
    existing = {row[1] for row in conn.execute("PRAGMA table_info(providerConnections)")}
    present = [name for name in VAULT_COLUMNS if name in existing]
    if not present:
        return {}
    non_empty = "COALESCE({}, '') <> ''".format
    where_clause = " OR ".join(non_empty(name) for name in present)
    has_token = " OR ".join(non_empty(name) for name in present if name != "secretCiphertext") or "0"
    return {
        (db_path, row[0]): "oauth" if row[1] else "api_key"
        for row in conn.execute(f"SELECT id, ({has_token}) FROM providerConnections WHERE {where_clause}")
    }


def row_in_vault(db_path: str, connection_id: str) -> bool:
    """Se a linha, como ESTA thread a leu por ultimo, tem segredo no cofre do gateway.

    Numa linha assim o `data` nao traz a credencial: ela esta cifrada em outra
    coluna, e o gateway ignora o que for posto em `data`. Um handler que age
    pelo nome do provedor gravaria ali, em claro, o token achado no host -- ao
    lado da credencial que o operador mandou cifrar.
    """
    return (db_path, connection_id) in getattr(_rows_read, "vault", ())


def update_connection_data(db_path: str, connection_id: str, new_data: Dict[str, Any]) -> bool:
    """Update connection JSON payload and timestamp updatedAt with UTC ISO string.

    The whole payload is replaced, so the row is written only while its stored
    text is still the one this thread read in get_all_connections (or wrote
    here afterwards). Returns False when no row matched: the gateway changed or
    removed the row in the meantime and it is left for the next cycle. A row
    this thread never read is matched by id alone.
    """
    conn = get_db_connection(db_path)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    try:
        cursor = conn.cursor()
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
        cached_texts = getattr(_rows_read, "text_columns", None)
        if cached_texts is None:
            cached_texts = _rows_read.text_columns = {}
        key = (db_path, connection_id)
        if key in cached_texts:
            cursor.execute(
                "UPDATE providerConnections SET data = ?, updatedAt = ? WHERE id = ? AND data IS ?",
                (data_str, now_iso, connection_id, cached_texts[key]),
            )
        else:
            cursor.execute(
                "UPDATE providerConnections SET data = ?, updatedAt = ? WHERE id = ?",
                (data_str, now_iso, connection_id),
            )
        conn.commit()
        if cursor.rowcount > 0:
            # The second write of the same cycle compares against this text.
            cached_texts[key] = data_str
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


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    """Se a tabela existe nesta instalacao do gateway.

    O schema do gateway cresce entre versoes. Perguntar antes de consultar e o
    que faz um cartao cair para o estado vazio em vez de derrubar a pagina toda.
    """
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name = ?", (name,)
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
        if not _table_exists(conn, "apiKeys"):
            return []

        # So pede o que a instalacao realmente tem: uma coluna ausente faria a
        # consulta inteira falhar e o cartao sumir da tela.
        present = {row[1] for row in conn.execute("PRAGMA table_info(apiKeys)")}
        columns = [c for c in ("id", "name", "machineId", "isActive", "createdAt") if c in present]
        if "id" not in columns:
            return []

        result: List[Dict[str, Any]] = []
        for row in conn.execute(f"SELECT {', '.join(columns)} FROM apiKeys"):
            item = dict(row)
            result.append({
                "id": str(item.get("id") or ""),
                "name": item.get("name") or "",
                "machineId": item.get("machineId") or "",
                "createdAt": item.get("createdAt"),
                # Coluna ausente vira o padrao do proprio gateway (chave ativa).
                # Assumir o contrario pintaria de vermelho toda chave de uma
                # instalacao antiga.
                "isActive": bool(item["isActive"]) if item.get("isActive") is not None else True,
            })
        result.sort(key=lambda k: (k["name"] or k["id"]).lower())
        return result
    finally:
        conn.close()


# Chaves do envelope AES-GCM com que uma das variantes do gateway cifra as
# credenciais em repouso.
ENVELOPE_KEYS = ("v", "iv", "tag", "data")


def credential_is_protected(value: Any) -> bool:
    """Se o gateway cifrou este valor em repouso e ele NAO e a credencial em claro.

    Sao duas formas na familia: o texto que comeca por ``enc:`` e o envelope
    AES-GCM, um objeto com as chaves ``v``, ``iv``, ``tag`` e ``data`` -- que a
    variante que o usa grava como texto JSON dentro do proprio campo. Um valor
    assim nunca pode sair numa requisicao: ele nao autentica, e a recusa que
    voltaria nao diz nada sobre a credencial.
    """
    if looks_encrypted(value):
        return True
    if isinstance(value, str) and value.lstrip().startswith("{"):
        try:
            value = json.loads(value)
        except ValueError:
            return False
    return isinstance(value, dict) and all(key in value for key in ENVELOPE_KEYS)


def empty_envelope(value: Any) -> bool:
    """True for an envelope that encrypts nothing.

    One variant stores an envelope with an empty ``data`` for a connection that
    has no key at all. There is no credential behind it, so it must not take a
    keyless local instance out of the health check.
    """
    if not credential_is_protected(value) or looks_encrypted(value):
        return False
    if isinstance(value, str):
        value = json.loads(value)
    return value.get("data") == ""


# O que algumas variantes do gateway guardam na coluna ``key`` no lugar do
# segredo, quando a chave e criada pelo painel delas: so o hash.
HASH_MARKERS = ("argon2id:", "sha256:")

# Sinais de valor mascarado para exibicao ("sk-abc***1234").
MASK_SIGNS = ("*", "...")


def _is_usable_key(value: Any) -> bool:
    """Se o valor guardado pode ser o segredo que vai no cabecalho ``Authorization``.

    Chave guardada so como hash (um byte NUL seguido de ``argon2id:`` numa
    variante, ``sha256:...`` em outra) ou mascarada nao autentica ninguem, e um
    caractere de controle no cabecalho faz o gateway recusar a requisicao
    inteira com 400 -- o painel dizia que o gateway nao tinha respondido.
    Caractere fora do ASCII tambem nao cabe num cabecalho, e e o que as
    mascaras com reticencias ou marcadores usam. E um valor cifrado em repouso
    (``credencial_protegida``) nao sai em requisicao nenhuma.
    """
    if not isinstance(value, str) or not value or credential_is_protected(value):
        return False
    if any(ord(c) < 32 or ord(c) >= 127 for c in value):
        return False
    return not any(marker in value for marker in HASH_MARKERS + MASK_SIGNS)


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
        if not _table_exists(conn, "apiKeys"):
            return ""
        # Chave com prazo vencido continua ``isActive = 1`` no banco, e o gateway
        # a recusa: escolhe-la deixava o cartao em "o gateway nao respondeu"
        # com uma chave valida logo abaixo. A coluna nao existe em toda variante.
        columns = {row[1] for row in conn.execute("PRAGMA table_info(apiKeys)")}
        expiry = ", expiresAt" if "expiresAt" in columns else ""
        cursor = conn.execute(
            f"SELECT key{expiry} FROM apiKeys WHERE isActive = 1 ORDER BY createdAt ASC"
        )
        now_ms = int(time.time() * 1000)
        for row in cursor:
            if expiry:
                expires_ms = to_epoch_ms(row[1])
                if expires_ms is not None and expires_ms <= now_ms:
                    continue
            if _is_usable_key(row[0]):
                return row[0]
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
CATALOG_OK = "ok"
CATALOG_NO_KEY = "no_key"
CATALOG_UNREACHABLE = "unreachable"

# Timeout curto: a pagina e montada no servidor e o operador espera por ela.
CATALOG_TIMEOUT_SECONDS = 6.0

USER_AGENT = f"{PRODUCT_NAME}/1.0"

# O gateway publica os combos no MESMO catalogo, marcados com este dono. Eles
# ficam de fora daqui porque ja tem cartao proprio -- lista-los duas vezes faria
# a contagem de modelos mentir.
COMBO_OWNER = "combo"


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
        return CATALOG_UNREACHABLE, []
    if not api_key:
        return CATALOG_NO_KEY, []

    url = f"{router_url.rstrip('/')}/v1/models"
    req = urllib.request.Request(url, method="GET")
    req.add_header("User-Agent", USER_AGENT)
    # Cabecalho que NAO acompanha redirecionamento: o ``urllib`` reenvia os
    # cabecalhos comuns ao destino de um 3xx, e a chave do gateway iria parar
    # no host que a resposta apontou, sem ninguem ter decidido isso.
    req.add_unredirected_header("Authorization", f"Bearer {api_key}")

    send = opener or urllib.request.urlopen
    try:
        with send(req, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
        data = json.loads(body) if body.strip() else {}
    except (urllib.error.URLError, OSError, ValueError):
        # URLError cobre o HTTPError (401 de chave recusada, 5xx do gateway);
        # ValueError, a resposta que nao e JSON. Em todos, o fato observavel e o
        # mesmo: nao ha catalogo para mostrar.
        return CATALOG_UNREACHABLE, []

    entries = data.get("data") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        return CATALOG_UNREACHABLE, []

    models = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        identifier = entry.get("id")
        owner = str(entry.get("owned_by") or "")
        if not identifier or owner == COMBO_OWNER:
            continue
        models.append({
            "id": str(identifier),
            "name": entry.get("name") or str(identifier),
            "provider": owner,
            "source": entry.get("root") or "",
            "supportedEndpoints": entry.get("supportedEndpoints") or [],
        })

    models.sort(key=lambda m: (m["provider"].lower(), m["id"].lower()))
    return CATALOG_OK, models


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
    by_provider: Dict[str, List[ConnectionRecord]] = {}
    for connection in connections:
        by_provider.setdefault(str(connection.provider or "").lower(), []).append(connection)

    def owner_of(alias: str) -> Optional[ConnectionRecord]:
        ids = PROVIDER_IDS_OF_ALIAS.get(alias, ()) + (alias,)
        accounts = [c for i in dict.fromkeys(ids) if i for c in by_provider.get(i, [])]
        return min(accounts, key=_health_rank, default=None)

    return [
        RegisteredModelRecord.from_entry(entry, owner_of(str(entry.get("provider") or "").lower()))
        for entry in entries
    ]


# ---------------------------------------------------------------------------
# A costura: a única função que `web.py` chama para saber o que desenhar
# ---------------------------------------------------------------------------


def probe_models(router_url: str) -> Dict[str, Any]:
    """Diz se o gateway responde, e em quanto tempo.

    Sem cache: quem decide guardar o resultado é `web.py`, que é comum aos três.
    Aqui mora só o que é específico deste gateway -- o endereço que se pergunta
    e o que conta como "respondeu".
    """
    if not router_url:
        return {"url": router_url, "online": True, "statusCode": 200, "latencyMs": 0}
    started_at = time.time()
    try:
        request = urllib.request.Request(
            router_url, headers={"User-Agent": f"{PRODUCT_NAME}-Healthcheck/1.0"}
        )
        with urllib.request.urlopen(request, timeout=PROBE_TIMEOUT) as response:
            code = response.status
    except urllib.error.HTTPError as error:
        code = error.code
    except Exception:
        code = 0
    return {
        "url": router_url,
        "online": 0 < code < 500,
        "statusCode": code,
        "latencyMs": int((time.time() - started_at) * 1000),
    }


def load_dashboard_data(settings: Any) -> Dict[str, Any]:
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
    db_exists = bool(db_path and os.path.exists(db_path))
    # De um banco que nao e deste gateway nao se le nada: nem conexao, nem
    # combo, nem a chave que autentica a leitura do catalogo.
    usable = db_exists and db_is_usable(db_path)[0]

    connections: List[Any] = []
    combos: List[Dict[str, Any]] = []
    keys: List[Any] = []
    if usable:
        try:
            connections = get_all_connections(db_path)
        except Exception:
            connections = []
        try:
            combos = get_all_combos(db_path)
        except Exception:
            combos = []
        try:
            keys = [VirtualKeyRecord.from_row(row) for row in get_all_api_keys(db_path)]
        except Exception:
            keys = []

    catalog_state, entries = CATALOG_UNREACHABLE, []
    if usable:
        catalog_state, entries = read_catalog(
            router_url, db_path, getattr(settings, "router_api_key", "") or ""
        )
    models = build_registered_models(entries, connections)

    return {
        "connections": connections,
        "keys": keys,
        "models": models,
        "combos": combos,
        # Este gateway não guarda orçamento nem teto por chave: não há o que
        # conferir, e a lista vazia é a resposta honesta.
        "findings": [],
        "counters": {
            "connections": len(connections),
            "keys": len(keys),
            "models": len(models),
            "combos": len(combos),
            "findings": 0,
        },
        # Quem sonda é `web.py`, que guarda o resultado em cache; aqui a chave
        # existe para que o formato do retorno seja o mesmo nos três.
        "probe": {},
        "model_states": {
            "catalog": catalog_state,
            # "missing" quando o arquivo nao existe (ou nao da para olhar);
            # "incompatible" quando existe e nao e um banco deste gateway.
            "db": "ok" if usable else (
                "incompatible" if db_exists or find_json_state(db_path) else "missing"
            ),
        },
    }


def forget_catalog() -> None:
    """Descarta o catálogo memorizado para que a próxima leitura vá à rede.

    Chamado depois de uma ação do operador: sem isto, o painel continuaria a
    mostrar por até dois minutos o estado anterior ao que ele acabou de fazer.
    """
    with _catalog_lock:
        _cached_catalog.clear()


def read_catalog(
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
        return CATALOG_UNREACHABLE, []

    now = time.time()
    with _catalog_lock:
        stored_at, result = _cached_catalog.get(router_url, (0.0, None))
        if result is not None and (now - stored_at) < CATALOG_TTL:
            return result

    try:
        result = fetch_gateway_models(router_url, router_api_key or get_active_api_key(db_path))
    except Exception:
        # Banco travado, arquivo sumindo no meio da leitura: o cartao cai para o
        # estado vazio em vez de levar a pagina inteira junto.
        result = (CATALOG_UNREACHABLE, [])

    # The first key may be created at any moment: that answer is not worth keeping.
    if result[0] != CATALOG_NO_KEY:
        with _catalog_lock:
            _cached_catalog[router_url] = (now, result)
    return result
