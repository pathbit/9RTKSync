"""Manager for resilience and fallback combos in the gateway SQLite database."""

import json
import sqlite3
from typing import List, Set, Tuple

from .gateway import PROVIDER_IDS_OF_ALIAS, get_all_connections, get_db_connection, upsert_combos
from .models import HEALTH_INVALID, ConnectionRecord

# Combo models are prefixed by the gateway plan ("ag/..." for Antigravity),
# while the connections table records the vendor. Map between the two so a
# combo never references a provider that has no connection in the database.
# The prefixes are the aliases of the gateway's own provider registry: the
# Gemini CLI is "gc" there, not "ag", so a Gemini CLI connection alone does not
# keep the "ag/..." models, which only an Antigravity account can serve.
CONNECTION_PROVIDERS_OF_PREFIX = {alias: set(PROVIDER_IDS_OF_ALIAS[alias]) for alias in ("ag", "gc")}


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    """Whether the table exists in this gateway install (schema grows between versions)."""
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name = ?", (name,))
    return cursor.fetchone() is not None


def _usable(connection: ConnectionRecord) -> bool:
    """Switched on, and not refused by its provider."""
    return not connection.is_disabled and connection.health_status != HEALTH_INVALID


def offline_model(connections: List[ConnectionRecord]) -> str:
    """A model a local Ollama serves on its own machine, a coder one first; "" when none."""
    names = [str(name) for c in connections if c.provider == "ollama-local" and _usable(c)
             for name in c.data.get("discoveredModels") or []]
    # "-cloud" and ":cloud" models are answered by ollama.com.
    names = [name for name in names if not name.endswith("cloud")]
    return next((name for name in names if "coder" in name), names[0] if names else "")


def available_combo_prefixes(db_path: str) -> Set[str]:
    """Provider prefixes with at least one usable connection or custom node registered.

    Reads both stores: OAuth/API-key connections live in ``providerConnections``
    (vendor names), and custom OpenAI-compatible endpoints (e.g. a local model
    server) live in ``providerNodes`` with the combo prefix as the node id.
    """
    prefixes: Set[str] = set()
    unusable: Set[str] = set()
    for connection in get_all_connections(db_path):
        provider = (connection.provider or "").strip()
        if not provider:
            continue
        if not _usable(connection):
            unusable.add(provider)
            continue
        for prefix, vendors in CONNECTION_PROVIDERS_OF_PREFIX.items():
            if provider in vendors:
                prefixes.add(prefix)
                break
        else:
            prefixes.add(provider)

    conn = get_db_connection(db_path)
    try:
        if _table_exists(conn, "providerNodes"):
            for (node_id,) in conn.execute("SELECT id FROM providerNodes"):
                # A node whose every account is off or refused serves nothing.
                if node_id and (node_id in prefixes or node_id not in unusable):
                    prefixes.add(node_id)
    finally:
        conn.close()
    return prefixes


def filter_combos_to_available(
    combos: List[Tuple[str, str, str, str]], available: Set[str]
) -> Tuple[List[Tuple[str, str, str, str]], List[str]]:
    """Drop models whose provider is not registered; report combos left empty.

    Returns (combos to upsert, ids of standard combos that lost every model).
    """
    kept: List[Tuple[str, str, str, str]] = []
    emptied: List[str] = []
    for c_id, c_name, c_kind, c_models in combos:
        models = [m for m in json.loads(c_models) if m.split("/", 1)[0] in available]
        if models:
            kept.append((c_id, c_name, c_kind, json.dumps(models)))
        else:
            emptied.append(c_id)
    return kept, emptied


def remove_combos(db_path: str, combo_ids: List[str]) -> int:
    """Remove guardian-managed combos by id; user-created combos are never touched here."""
    if not combo_ids:
        return 0
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        removed = 0
        for combo_id in combo_ids:
            cursor.execute("DELETE FROM combos WHERE id = ?", (combo_id,))
            removed += cursor.rowcount
        conn.commit()
        return removed
    finally:
        conn.close()


def sync_combos(db_path: str, module: str = "all") -> int:
    """Insert or update standard combos, keeping only models with a registered provider.

    Returns how many combos were inserted, updated or removed; zero when the
    stored combos already are the wanted ones.
    """
    combos = get_default_combos(module, local_model=offline_model(get_all_connections(db_path)))
    available = available_combo_prefixes(db_path)
    kept, emptied = filter_combos_to_available(combos, available)
    removed = remove_combos(db_path, emptied)
    return upsert_combos(db_path, kept) + removed


def get_default_combos(module: str = "all", local_model: str = "") -> List[Tuple[str, str, str, str]]:
    """
    Return list of standard resilience combos.
    Format: (id, name, kind, models_json)

    ``local_model`` is what the gateway's own local Ollama provider serves; the
    custom node entry is for databases that define that node.
    """
    offline = ["openai-compatible-chat-ollama-local/qwen2.5-coder:latest"]
    if local_model:
        offline.append(f"ollama-local/{local_model}")
    combos = [
        (
            "claudegravity-fallback",
            "claudegravity-fallback",
            "llm",
            json.dumps([
                "ag/gemini-3.8-flash-high",
                "ag/gemini-3.7-flash-high",
                "ag/gemini-3.6-flash-high",
                "ag/claude-sonnet-4-6",
                "ag/gpt-oss-120b-medium",
            ]),
        ),
        (
            "claudegravity-thinking",
            "claudegravity-thinking",
            "llm",
            json.dumps([
                "ag/claude-opus-4-6-thinking",
                "ag/claude-sonnet-4-6",
                "ag/gemini-3.8-flash-high",
                "ag/gemini-3.7-flash-high",
            ]),
        ),
    ]

    if module in ("all", "0003"):
        combos.extend([
            (
                "arsenal-supremo",
                "arsenal-supremo",
                "llm",
                json.dumps([
                    "ag/gemini-3.8-flash-high",
                    "ag/gemini-3.7-flash-high",
                    "ag/gemini-3.6-flash-high",
                    "openrouter/cohere/north-mini-code:free",
                    "groq/openai/gpt-oss-120b",
                    "mistral/codestral-latest",
                    *offline,
                ]),
            ),
            (
                "arsenal-rapido",
                "arsenal-rapido",
                "llm",
                json.dumps([
                    "groq/openai/gpt-oss-120b",
                    "mistral/codestral-latest",
                    "ag/gemini-3.7-flash-high",
                    "ag/gemini-3.6-flash-high",
                ]),
            ),
            (
                "arsenal-offline",
                "arsenal-offline",
                "llm",
                json.dumps(offline),
            ),
        ])

    return combos

