"""Everything that knows what THIS gateway stores, and where.

Together with `identity.py`, it is the only module of the package that may
diverge from the siblings: the three dashboards draw the same screens, but one
reads SQLite, another reads SQLite with a different schema and the third talks
HTTP to something with a Postgres behind it. That difference is real and cannot
be erased -- what we do is confine it here, behind a seam with a fixed
signature, so that `web.py` and `render.py` can be the same text in all three.

The seam is `load_dashboard_data(settings)`. It ALWAYS returns the same eight
keys, in the same order, and never omits one: a gateway that does not have one
of them returns an empty list or dictionary, and the screen draws the card in
its empty state -- behavior the three dashboards already have. Omitting the key,
instead of emptying it, would turn a missing piece of data into a `KeyError` in
the middle of the render.

This gateway stores connections, virtual keys and combos in SQLite, and does NOT
store the model catalog in any table: it builds `/v1/models` at request time.
That is why reading the catalog here is HTTP, not SQL.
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

from .credential_check import close_http_error, looks_encrypted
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

# Timeout of the gateway probe. Short on purpose: the page is built on the
# server, and the operator waits for it. A named constant because a timeout
# forgotten here hangs the thread serving the request.
PROBE_TIMEOUT = 3.0

# Lifetime of the memoized catalog. It comes from an HTTP request to this
# gateway and changes hour to hour, not second to second: rereading it on every
# page render would cost a network round trip per F5. The cache is HERE, and not
# in web.py, because the cost it avoids belongs to this gateway -- the sibling
# that keeps the catalog in its own database pays no trip and needs no cache.
CATALOG_TTL = 120.0

_cached_catalog: Dict[str, tuple] = {}
_catalog_lock = threading.Lock()

# Exact text of the `data` column of each row, as THIS thread last read it in
# `get_all_connections` (or wrote it later in `update_connection_data`). The
# payload is rewritten whole, from the snapshot taken at the start of the cycle:
# without checking that the row is still the one that was read, a token the
# gateway refreshed mid-cycle was erased by the old snapshot.
#
# Per thread, not global: the dashboard reads the connections on another thread
# while the cycle runs, and a shared memory would swap the cycle's snapshot for
# the new text -- the check would pass and what the gateway wrote would be
# overwritten just the same.
_rows_read = threading.local()


# The fix for a database that exists but that THIS user cannot reach. Some
# gateway variants run with their own uid and close the data directory to
# themselves; a synchronizer started with another uid does not even see the
# file.
PERMISSION_FIX = (
    "Run the synchronizer with the same uid:gid as the gateway (the user: line of the "
    "compose file) and with the gateway's data volume mounted read-write."
)

# What SQLite answers when the file exists and the system denies this user
# reading or writing it.
SQLITE_REFUSALS = ("unable to open database file", "readonly database")

# Where the gateway kept state before the SQLite database, and where some forks
# (n9router, for example) still keep it: a single JSON in the data folder.
JSON_STATE_FILE = "db.json"


def find_json_state(db_path: str) -> str:
    """Why waiting for the database will not help; "" when it will or it already exists.

    Only answers when the SQLite database does NOT exist and there is a ``db.json``
    in the database folder or in the one above (the database is at
    ``<data>/db/data.sqlite`` and the JSON at ``<data>/db.json``). Such a gateway
    will never create the database: the synchronizer stayed "waiting" forever, with
    ``--once`` exiting 0. Only checks whether the file exists; does not open it.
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
    """Why THIS user cannot use the database, with the fix; "" when it can.

    A database that does not exist yet is NOT a lack of permission: the gateway
    creates it when first used, and waiting is right. A lack of permission is the
    file -- or its directory -- existing and the system denying access.
    ``os.path.exists`` does not tell the two apart: it answers False both for "does
    not exist" and for "I cannot look", and the synchronizer waited forever for a
    database that was already there.

    Without ``error``, the question is put to the system. With ``error`` -- what a
    read or a write raised --, the answer says whether it was an SQLite access
    refusal.
    """
    if os.path.isdir(db_path):
        # A directory in place of the file also "does not open", and not for lack of
        # permission: the fix would be a different one.
        return ""
    if error is None:
        try:
            os.stat(db_path)
        except PermissionError as denied:
            cause = denied.strerror or "Permission denied"
        except OSError:
            return ""  # does not exist yet
        else:
            if os.access(db_path, os.R_OK | os.W_OK):
                return ""
            cause = "not readable and writable by this user"
    elif isinstance(error, sqlite3.Error) and any(r in str(error) for r in SQLITE_REFUSALS):
        cause = str(error)
    else:
        return ""

    # The owner of the closest path that can be looked at is almost always the
    # gateway's uid: that is the number the operator needs to put on the ``user:``
    # line.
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


# Columns of providerConnections that this module reads and writes WITHOUT first
# checking that they exist (get_all_connections, update_connection_data,
# upsert_connection).
USED_COLUMNS = ("id", "provider", "name", "data", "createdAt", "updatedAt")


def db_is_writable(db_path: str) -> bool:
    """Whether this process can read AND write the database: without it no cycle completes.

    It is the ``/healthz`` question. A readable but not writable database (the case
    of ``user:`` different from the gateway's uid) lists connections in ``--status``
    and fails on every cycle; saying "healthy" there hid the defect.
    """
    return not db_permission_error(db_path)


def db_is_usable(db_path: str) -> Tuple[bool, str]:
    """Says whether the file at `db_path` is a database this synchronizer can read.

    Returns `(True, "")` or `(False, reason)`. NEVER creates or modifies anything:
    the file is opened read-only and only the schema is queried. The reason is a
    short sentence, ready for the log, and never carries a credential.

    It exists because a file at the right path is not, for that alone, this
    gateway's database: it can be another project's, a corrupted file or a database
    without the connections table. With those the cycle ended in a raw SQLite
    message, after having already tried the combos.
    """
    if not db_path or not os.path.exists(db_path):
        return False, (
            db_permission_error(db_path)
            or find_json_state(db_path)
            or f"SQLite database not found at: {db_path}"
        )
    if os.path.isdir(db_path):
        return False, f"{db_path} is a directory, not a database file"

    # Read-only, and without leaving a trace: on a WAL database that nobody has
    # open, even a reader makes SQLite create `-shm` and `-wal` next to it. Without
    # `-wal` on disk there is nothing outside the main file to read, and
    # `immutable=1` reads only that file. With `-wal` present (the gateway is up)
    # both already exist and an ordinary read makes use of them.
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


# `/healthz` answers without a session: the answer stays valid for a few
# seconds, so that repeating it does not open SQLite on every request.
READINESS_TTL_SECONDS = 5.0
_readiness: Dict[str, Tuple[float, bool]] = {}


def db_is_ready(db_path: str) -> bool:
    """Whether the database is this gateway's and is writable, with the answer cached briefly."""
    now = time.monotonic()
    cached = _readiness.get(db_path)
    if cached is None or now - cached[0] >= READINESS_TTL_SECONDS:
        ready = bool(db_path) and db_is_usable(db_path)[0] and db_is_writable(db_path)
        cached = _readiness[db_path] = (now, ready)
    return cached[1]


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
        _rows_read.text_columns = {(db_path, r["id"]): r["data"] for r in rows}
        _rows_read.vault = vault = _vault_rows(conn, db_path)
        for record in result:
            record.encrypted_credential = vault.get((db_path, record.id)) or _protected_type(record.data)
        return result
    finally:
        conn.close()


# Columns where the Go rewrites keep, encrypted, the secrets they take out of
# `data` when their vault is on (ROUTER_MASTER_KEY).
VAULT_COLUMNS = ("secretCiphertext", "tokenCiphertext", "refreshCiphertext")

# The `data` fields that are credentials: with one encrypted, the row is only monitored.
CREDENTIAL_FIELDS = ("accessToken", "refreshToken", "apiKey", "clientSecret")


def _protected_type(data: Dict[str, Any]) -> str:
    """"oauth" or "api_key" when a credential field is encrypted in `data`; else ""."""
    values = [data.get(name) for name in CREDENTIAL_FIELDS]
    if not any(credential_is_protected(v) and not empty_envelope(v) for v in values):
        return ""
    return "oauth" if data.get("accessToken") or data.get("refreshToken") else "api_key"


def _vault_rows(conn: sqlite3.Connection, db_path: str) -> Dict[Tuple[str, str], str]:
    """``(db_path, id)`` of rows with a secret in the gateway vault -> ``"oauth"`` or ``"api_key"``."""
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
    """Whether the row, as THIS thread last read it, has a secret in the gateway vault.

    In such a row `data` does not carry the credential: it is encrypted in another
    column, and the gateway ignores whatever is put in `data`. A handler acting on
    the provider name would write there, in plain text, the token found on the host
    -- next to the credential the operator had encrypted.
    """
    return (db_path, connection_id) in getattr(_rows_read, "vault", ())


def _renewal_payload(
    row: sqlite3.Row, snapshot: ConnectionRecord, renewed: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """Keep a rotated token only if the account and its credentials are still the same."""
    if (row["id"] != snapshot.id or row["provider"] != snapshot.provider
            or row["createdAt"] != snapshot.created_at or snapshot.is_disabled):
        return None
    columns = {name: row[name] for name in _ACCOUNT_COLUMNS if name in row.keys()}
    if columns != snapshot.columns or any(row[k] not in (None, "") for k in VAULT_COLUMNS if k in row.keys()):
        return None
    try:
        current = json.loads(row["data"])
    except (ValueError, TypeError):
        return None
    if not isinstance(current, dict) or any(credential_is_protected(current.get(k)) for k in CREDENTIAL_FIELDS):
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
        cached_texts = getattr(_rows_read, "text_columns", None)
        if cached_texts is None:
            cached_texts = _rows_read.text_columns = {}
        key = (db_path, connection_id)
        expected = cached_texts.get(key)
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
        if oauth_snapshot is not None or key in cached_texts:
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
    """Whether the table exists in this gateway install.

    The gateway schema grows between versions. Asking before querying is what makes
    a card fall back to the empty state instead of bringing down the whole page.
    """
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name = ?", (name,)
    )
    return cursor.fetchone() is not None


def get_all_api_keys(db_path: str) -> List[Dict[str, Any]]:
    """Virtual keys issued by the gateway (``apiKeys`` table), WITHOUT the secret.

    A virtual key is the token the client presents to the gateway in place of the
    provider credential -- every gateway in the family issues one, and the
    dashboard needs to show which exist and whether they are still accepted.

    The ``key`` column is NOT in the query: the token material has no reason to
    leave the database to draw a table. Whoever needs it to talk to the gateway
    uses ``get_active_api_key``, which exists precisely to keep that use visible in
    one place.
    """
    conn = get_db_connection(db_path)
    try:
        if not _table_exists(conn, "apiKeys"):
            return []

        # Only asks for what the install really has: a missing column would make the
        # whole query fail and the card vanish from the screen.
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
                # A missing column becomes the gateway's own default (active key). Assuming the
                # opposite would paint every key of an old install red.
                "isActive": bool(item["isActive"]) if item.get("isActive") is not None else True,
            })
        result.sort(key=lambda k: (k["name"] or k["id"]).lower())
        return result
    finally:
        conn.close()


# Keys of the AES-GCM envelope one of the gateway variants uses to encrypt
# credentials at rest.
ENVELOPE_KEYS = ("v", "iv", "tag", "data")


def credential_is_protected(value: Any) -> bool:
    """Whether the gateway encrypted this value at rest, so it is NOT the plain credential.

    There are two shapes in the family: the text starting with ``enc:`` and the
    AES-GCM envelope, an object with the keys ``v``, ``iv``, ``tag`` and ``data``
    -- which the variant using it writes as JSON text inside the field itself. Such
    a value can never go out in a request: it does not authenticate, and the
    refusal that would come back says nothing about the credential.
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


# What some gateway variants store in the ``key`` column in place of the secret,
# when the key is created through their dashboard: only the hash.
HASH_MARKERS = ("argon2id:", "sha256:")

# Signs of a value masked for display ("sk-abc***1234").
MASK_SIGNS = ("*", "...")


def _is_usable_key(value: Any) -> bool:
    """Whether the stored value can be the secret sent in the ``Authorization`` header.

    A key stored only as a hash (a NUL byte followed by ``argon2id:`` in one
    variant, ``sha256:...`` in another) or masked authenticates nobody, and a
    control character in the header makes the gateway refuse the whole request with
    400 -- the dashboard said the gateway had not responded. A non-ASCII character
    does not fit in a header either, and it is what masks with ellipses or markers
    use. And a value encrypted at rest (``credential_is_protected``) does not go
    out in any request.
    """
    if not isinstance(value, str) or not value or credential_is_protected(value):
        return False
    if any(ord(c) < 32 or ord(c) >= 127 for c in value):
        return False
    return not any(marker in value for marker in HASH_MARKERS + MASK_SIGNS)


def get_active_api_key(db_path: str) -> str:
    """One ACTIVE gateway key, and the only place that reads the ``key`` column.

    It exists for a single use: the ``Authorization`` header of the model catalog
    read. The gateway builds ``/v1/models`` at request time, from the static
    registry plus the live connections -- there is no models table to read, so the
    HTTP route is the only source, and it only answers a key that the gateway
    itself issued.

    (The sibling whose gateway stores the catalog reads it straight from the
    database, in the ``syncedAvailableModels`` namespace, and therefore needs no
    key at all. The difference comes from the gateway, not from the criteria.)

    The value leaves here only to become a header: it is not rendered, does not go
    into the log and does not pass through argv. Empty string when there is no
    active key -- the card falls back to the empty state saying exactly that.

    Active keys are walked from oldest to newest, and the first one that CAN be a
    secret is the one returned (see ``_is_usable_key``); a key whose ``expiresAt``
    has already passed is skipped. When all of them are stored only as a hash, the
    answer is the same empty string: whoever needs the catalog on such a gateway
    provides the key in ROUTER_API_KEY.
    """
    conn = get_db_connection(db_path)
    try:
        if not _table_exists(conn, "apiKeys"):
            return ""
        # A key past its deadline stays ``isActive = 1`` in the database, and the
        # gateway refuses it: picking it left the card at "the gateway did not respond"
        # with a valid key just below. The column does not exist in every variant.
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
        # An install without the ``key`` column: no key, no catalog, no crash.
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
# Model catalog: HTTP, not SQL
# ---------------------------------------------------------------------------
#
# The route requires a key that the gateway itself issued. It comes from
# `get_active_api_key`, becomes an `Authorization` header and dies here: it is
# not rendered, does not go into the log and does not pass through argv.

# Possible results of the read. There are three because "empty" explains
# nothing: the operator needs to tell "the gateway publishes no model" from "it
# could not be asked", and the screen says which of the three happened.
CATALOG_OK = "ok"
CATALOG_NO_KEY = "no_key"
CATALOG_UNREACHABLE = "unreachable"

# Short timeout: the page is built on the server and the operator waits for it.
CATALOG_TIMEOUT_SECONDS = 6.0

USER_AGENT = f"{PRODUCT_NAME}/1.0"

# The gateway publishes the combos in the SAME catalog, marked with this owner.
# They are left out here because they already have their own card -- listing
# them twice would make the model count lie.
COMBO_OWNER = "combo"


def fetch_gateway_models(
    router_url: str,
    api_key: str,
    timeout: float = CATALOG_TIMEOUT_SECONDS,
    opener: Optional[Any] = None,
) -> Tuple[str, List[Dict[str, Any]]]:
    """Reads the gateway's ``/v1/models`` and returns ``(state, entries)``.

    Never raises: the whole dashboard cannot go down because one card's catalog did
    not answer.
    """
    if not router_url:
        return CATALOG_UNREACHABLE, []
    if not api_key:
        return CATALOG_NO_KEY, []

    url = f"{router_url.rstrip('/')}/v1/models"
    req = urllib.request.Request(url, method="GET")
    req.add_header("User-Agent", USER_AGENT)
    # A header that does NOT follow redirects: ``urllib`` resends the common
    # headers to the target of a 3xx, and the gateway key would end up on the host
    # the response pointed to, without anyone having decided that.
    req.add_unredirected_header("Authorization", f"Bearer {api_key}")

    send = opener or urllib.request.urlopen
    try:
        with send(req, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
        data = json.loads(body) if body.strip() else {}
    except (urllib.error.URLError, OSError, ValueError) as error:
        if isinstance(error, urllib.error.HTTPError):
            close_http_error(error)
        # URLError covers HTTPError (401 for a refused key, 5xx from the gateway);
        # ValueError, a response that is not JSON. In all of them, the observable fact
        # is the same: there is no catalog to show.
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
    """Ties each model to the connection that serves it, by provider name.

    The ``owned_by`` the gateway returns is the provider alias ("groq", "gemini",
    "ag"), translated to the value of the ``provider`` column in
    ``providerConnections``. With several accounts of the same provider, the best
    one counts: the gateway answers with any one that works.
    When there is no connection with that name, the model comes from the gateway's
    static registry and has no owner -- and then the row says "not checked" instead
    of inheriting someone's health.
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
# The seam: the only function `web.py` calls to know what to draw
# ---------------------------------------------------------------------------


def probe_models(router_url: str) -> Dict[str, Any]:
    """Says whether the gateway responds, and how fast.

    No cache: the one that decides to keep the result is `web.py`, which is common
    to all three. Only what is specific to this gateway lives here -- the address
    that is asked and what counts as "responded".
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
        close_http_error(error)
    except Exception:
        code = 0
    return {
        "url": router_url,
        "online": 0 < code < 500,
        "statusCode": code,
        "latencyMs": int((time.time() - started_at) * 1000),
    }


def load_dashboard_data(settings: Any) -> Dict[str, Any]:
    """Reads from this gateway all the screen needs, with the usual eight keys.

    Signature fixed across the three siblings, and the SAME eight keys always
    present:

        connections   registered provider connections
        keys          virtual keys issued by the gateway, without the secret
        models        catalog of models the gateway publishes
        combos        resilience and fallback combos
        findings      limit coherence findings -- empty here: this gateway has
                      no budget or per-key cap to check
        counters      counts already made, for the metrics card
        probe         result of the probe, or empty if nobody probed
        model_states  state of the catalog read, per source

    A key this gateway does not have comes EMPTY, and never absent: the screen
    draws the card in its empty state, which is behavior all three already have.
    Omitting the key would turn the absence of data into a `KeyError` in the render.
    """
    db_path = getattr(settings, "db_path", "") or ""
    router_url = getattr(settings, "router_url", "") or ""
    db_exists = bool(db_path and os.path.exists(db_path))
    # Nothing is read from a database that is not this gateway's: no connection, no
    # combo, not even the key that authenticates the catalog read.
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
        # This gateway stores no budget or per-key cap: there is nothing to check, and
        # the empty list is the honest answer.
        "findings": [],
        "counters": {
            "connections": len(connections),
            "keys": len(keys),
            "models": len(models),
            "combos": len(combos),
            "findings": 0,
        },
        # The one that probes is `web.py`, which caches the result; here the key exists
        # so that the return shape is the same in all three.
        "probe": {},
        "model_states": {
            "catalog": catalog_state,
            # "missing" when the file does not exist (or cannot be looked at);
            # "incompatible" when it exists and is not this gateway's database.
            "db": "ok" if usable else (
                "incompatible" if db_exists or find_json_state(db_path) else "missing"
            ),
        },
    }


def forget_catalog() -> None:
    """Discards the memoized catalog so that the next read goes to the network.

    Called after an operator action: without this, the dashboard would keep showing
    for up to two minutes the state from before what they just did.
    """
    with _catalog_lock:
        _cached_catalog.clear()


def read_catalog(
    router_url: str, db_path: str, router_api_key: str = ""
) -> Tuple[str, List[Dict[str, Any]]]:
    """Gateway catalog, memoized for `CATALOG_TTL`.

    The key that authenticates the read lives only in this call stack: it goes into
    the `Authorization` header inside `fetch_gateway_models` and is NOT memoized --
    the cache keeps only the result.

    `router_api_key` is the key the operator provided in ROUTER_API_KEY.
    When it exists, it is what goes in the header and the database `key` column is
    not even read: some gateway variants store only the hash there.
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
        # Database locked, file vanishing mid-read: the card falls back to the empty
        # state instead of taking the whole page with it.
        result = (CATALOG_UNREACHABLE, [])

    # The first key may be created at any moment: that answer is not worth keeping.
    if result[0] != CATALOG_NO_KEY:
        with _catalog_lock:
            _cached_catalog[router_url] = (now, result)
    return result
