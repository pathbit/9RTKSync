"""Continuous synchronization and universal self-healing daemon for the gateway."""

import json
import os
import signal
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from .combos import sync_combos
from .config import Settings
from . import legacy
from .cron import CronScheduler
from .identity import PRODUCT_NAME
from .gateway import (
    CREDENTIAL_FIELDS,
    find_json_state,
    db_permission_error,
    db_is_usable,
    credential_is_protected,
    empty_envelope,
    get_all_connections,
    row_in_vault,
    update_connection_data,
)
from .discovery import HostDiscoveryEngine
from .logs import get_logger
from .models import host_of
from .normalizer import normalize_connection_data
from .providers import ApiKeyProvider, BaseProvider, GenericOAuthProvider, GoogleProvider, LocalProvider
from .web import start_web_server


# Prefixes that describe a failure. Emitting everything at INFO meant that
# LOG_LEVEL=WARNING hid exactly the events the persistent log exists for:
# raising the level to cut noise silently dropped every failure.
ERROR_PREFIXES = {"FAILURE", "ERROR", *legacy.ERROR_TAGS}
WARNING_PREFIXES = {"WARNING", "WARN", *legacy.WARNING_TAGS}

# The whole payload of a connection is rewritten from the snapshot read at the
# start of the cycle. When the gateway changed the row in the meantime (a token
# it refreshed, a lock it wrote), nothing is written over it.
ROW_LEFT_FOR_NEXT_CYCLE = "Row changed by the gateway during the cycle; nothing written, left for the next cycle"

# Credential fields a handler may send over the network. When the gateway keeps
# any of them encrypted at rest, the value stored is not the credential: the
# connection is only monitored, and that value never leaves in a request.
ENCRYPTED_BY_GATEWAY = "Credential encrypted at rest by the gateway; monitored only"

# A payload that is not a JSON object (a list, null, text that is not JSON) is
# not understood: it is left exactly as the gateway wrote it. Writing a handler's
# result over it would put an object where there was something else.
PAYLOAD_NOT_AN_OBJECT = "Stored data is not a JSON object; row left untouched"

# The operator switched the connection off: its credential is not used by anyone.
DISABLED_IN_GATEWAY = "Connection disabled in the gateway: not renewed and not checked"


def _payload_is_object(conn: Any) -> bool:
    """Whether the stored payload of the row is a JSON object (or nothing at all)."""
    raw = getattr(conn, "data_raw", "")
    if not raw:
        return isinstance(conn.data, dict)
    try:
        return isinstance(json.loads(raw), dict)
    except (TypeError, ValueError):
        return False


def log_msg(prefix: str, text: str):
    """Record an event in the persistent log (and on stdout, if LOG_TO_STDOUT allows).

    The level follows the prefix: failures go out as ERROR, warnings as WARNING,
    everything else as INFO.
    """
    logger = get_logger()
    marker = str(prefix).upper()
    # The logger writes the level itself: a tag that repeats it says nothing.
    message = text if marker in ("INFO", "ERROR", "WARNING") else f"[{prefix}] {text}"
    if marker in ERROR_PREFIXES:
        logger.error(message)
    elif marker in WARNING_PREFIXES:
        logger.warning(message)
    else:
        logger.info(message)


class SyncEngine:
    """Connection orchestration and synchronization engine."""

    def __init__(self, settings: Settings):
        self.settings = settings
        # O botao da tela e o cron chamam esta mesma instancia, e o servidor web
        # atende cada requisicao em uma thread. Duas passagens simultaneas leem e
        # regravam o mesmo JSON de conexao de forma independente: duas renovacoes
        # OAuth concorrentes podem sobrescrever um token recem-rotacionado. Uma
        # execucao por vez.
        self._sync_lock = threading.Lock()
        self.discovery = HostDiscoveryEngine(
            host_home=settings.host_home,
            extra_paths=settings.credential_paths,
        )
        if self.discovery.no_host:
            log_msg("WARNING", f"HOST_HOME points to {self.discovery.host_home}, which does not exist "
                               "or cannot be entered: no host credential will be discovered")
        self.providers: List[BaseProvider] = [
            GoogleProvider(credential_paths=settings.credential_paths, discovery=self.discovery),
            GenericOAuthProvider(discovery=self.discovery),
            ApiKeyProvider(
                discovery=self.discovery,
                validate_credentials=settings.validate_credentials,
                validation_timeout=settings.validation_timeout,
            ),
            LocalProvider(),
        ]

    def sync_all(self) -> Dict[str, Any]:
        """Execute a full synchronization cycle across all registered accounts.

        Serialized: a manual run from the dashboard and a scheduled run must
        never overlap, or two concurrent OAuth renewals can overwrite each
        other's freshly rotated token.
        """
        with self._sync_lock:
            return self._sync_all_locked()

    def _denied(self, error: Optional[BaseException] = None) -> Optional[Dict[str, Any]]:
        """Result that ends the cycle when this user cannot read and write the database.

        Without `error`, the system is asked; with the exception a read or a
        write raised, SQLite is the one that said so. None when access was not
        the problem.
        """
        reason = db_permission_error(self.settings.db_path, error)
        if not reason:
            return None
        log_msg("ERROR", reason)
        return {"success": False, "error": reason}

    def _sync_combos(self, summary: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Bring the combos in line with the connections as stored now.

        Returns the result that ends the cycle, when the database may not be
        written. COMBOS_SYNC_ENABLED=0 leaves the combos of the gateway alone.
        """
        if not self.settings.combos_sync_enabled:
            return None
        try:
            summary["combos_synced"] += sync_combos(self.settings.db_path, module=self.settings.module)
        except Exception as e:
            denied = self._denied(e)
            if denied:
                return denied
            log_msg("WARNING", f"Failed to synchronize combos: {e}")
        return None

    def _sync_all_locked(self) -> Dict[str, Any]:
        # A database that exists but that this user cannot read and write is
        # not one the gateway is still to create: the wait would never end, and
        # a token renewed in the meantime could not be stored.
        denied = self._denied()
        if denied:
            return denied

        if not os.path.exists(self.settings.db_path):
            # A gateway that keeps its state in a JSON file never creates the
            # database: the wait below would never end.
            json_state = find_json_state(self.settings.db_path)
            if json_state:
                log_msg("ERROR", json_state)
                return {"success": False, "error": json_state}

            # O gateway cria o banco ao ser usado pela primeira vez. Ate la,
            # o arquivo nao existir e o estado NORMAL de uma stack recem
            # subida -- nao uma falha. Relatar como erro pintava o painel de
            # vermelho no primeiro minuto de uso e ensinava o operador a
            # ignorar o indicador, que e o oposto do que ele serve.
            log_msg("INFO", f"Aguardando o gateway criar o banco em: {self.settings.db_path}")
            return {"success": True, "waiting_for_gateway": True,
                    "total_connections": 0, "refreshed": 0, "normalized": 0,
                    "combos_synced": 0, "details": [],
                    "timestamp": datetime.now(timezone.utc).isoformat()}

        # A file that is there but is not a database of this gateway (another
        # project's store, a corrupt file, no connections table) is refused
        # before anything is read from it or written to it.
        usable, reason = db_is_usable(self.settings.db_path)
        if not usable:
            log_msg("ERROR", reason)
            return {"success": False, "error": reason}

        summary = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "total_connections": 0,
            "normalized": 0,
            "refreshed": 0,
            "combos_synced": 0,
            "details": [],
        }

        # 1. Synchronize resilience and fallback combos with what is stored now:
        # an account switched off or refused since the last cycle leaves them
        # before anything else is done.
        stopped = self._sync_combos(summary)
        if stopped:
            return stopped

        # 2. Scan registered connections
        try:
            conns = get_all_connections(self.settings.db_path)
            summary["total_connections"] = len(conns)
        except Exception as e:
            denied = self._denied(e)
            if denied:
                return denied
            log_msg("ERROR", f"Failed to read connections from SQLite: {e}")
            return {"success": False, "error": str(e)}

        encrypted = 0
        for conn in conns:
            conn_detail = {
                "id": conn.id,
                "provider": conn.provider,
                "name": conn.name,
                "actions": [],
            }

            # One connection that cannot be read or handled must not stop the
            # cycle for the ones after it: everything done for a row happens
            # inside this try.
            step = "Normalization"
            handled = False
            try:
                if not _payload_is_object(conn):
                    log_msg("WARNING", f"[{conn.provider} · {conn.name}] {PAYLOAD_NOT_AN_OBJECT}")
                    conn_detail["actions"].append(PAYLOAD_NOT_AN_OBJECT)
                    summary["details"].append(conn_detail)
                    continue

                # A. Self-healing and format normalization
                normalized, new_data, norm_notes = normalize_connection_data(conn.data)
                if normalized:
                    # Only what reached the database counts as normalized. A row
                    # whose write did not happen is left as it is until the next
                    # cycle: its handler would act on a snapshot that is no longer
                    # the row.
                    try:
                        saved = update_connection_data(self.settings.db_path, conn.id, new_data)
                    except Exception as e:
                        denied = self._denied(e)
                        if denied:
                            return denied
                        log_msg("ERROR", f"[{conn.provider} · {conn.name}] Failed to persist normalization to database: {e}")
                        summary.setdefault("errors", []).append(
                            f"[{conn.provider} · {conn.name}] {e}"
                        )
                        conn_detail["actions"].append(f"Normalization not saved: {e}")
                        summary["details"].append(conn_detail)
                        continue
                    if not saved:
                        log_msg("INFO", f"[{conn.provider} · {conn.name}] {ROW_LEFT_FOR_NEXT_CYCLE}")
                        conn_detail["actions"].append(ROW_LEFT_FOR_NEXT_CYCLE)
                        summary["details"].append(conn_detail)
                        continue
                    summary["normalized"] += 1
                    conn.data = new_data
                    for note in norm_notes:
                        log_msg("HEAL", f"[{conn.provider} · {conn.name}] {note}")
                        conn_detail["actions"].append(note)

                if conn.is_disabled:
                    conn_detail["actions"].append(DISABLED_IN_GATEWAY)
                    summary["details"].append(conn_detail)
                    continue

                # A connection whose credential the gateway encrypted at rest (in
                # the field itself, or moved out of the payload into the vault
                # columns) is not handed to any handler: no host credential is
                # copied over it, nothing is renewed or probed and no status is
                # written. Its plain fields were normalized above like those of
                # any other row.
                protected = [
                    conn.data.get(name) for name in CREDENTIAL_FIELDS
                    if credential_is_protected(conn.data.get(name))
                ]
                # A local instance with no key has nothing to protect: it is still probed.
                keyless_local = conn.is_local and all(empty_envelope(value) for value in protected)
                if row_in_vault(self.settings.db_path, conn.id) or (protected and not keyless_local):
                    encrypted += 1
                    conn_detail["actions"].append(ENCRYPTED_BY_GATEWAY)
                    summary["details"].append(conn_detail)
                    continue

                # B. OAuth renewal or liveness check
                step = "Provider"
                for p in self.providers:
                    if p.can_handle(conn):
                        handled = True
                        renewed, refreshed_data, ref_notes = p.check_and_refresh(
                            conn, margin_seconds=self.settings.refresh_margin
                        )
                        for note in ref_notes:
                            log_msg("STATUS", f"[{conn.provider} · {conn.name}] {note}")
                            conn_detail["actions"].append(note)

                        # Gravar e contar sao decisoes separadas. Sondagem de
                        # chave e de instancia local muda a linha (horario da
                        # verificacao, catalogo, estado) sem renovar nada: se o
                        # mesmo booleano decidisse os dois, ou o painel relia
                        # linha velha, ou o ciclo anunciava renovacao que nao
                        # houve.
                        saved = True
                        if refreshed_data:
                            if renewed:
                                # Carimbar aqui, e nao dentro de cada provider,
                                # faz qualquer handler futuro ja nascer certo. O
                                # painel lia `lastRefreshAt` e nenhum provider o
                                # escrevia, entao "ultima renovacao" mostrava na
                                # verdade o horario da ultima verificacao.
                                refreshed_data["lastRefreshAt"] = datetime.now(
                                    timezone.utc
                                ).isoformat(timespec="milliseconds").replace("+00:00", "Z")
                            saved = update_connection_data(self.settings.db_path, conn.id, refreshed_data)
                            if not saved:
                                log_msg("INFO", f"[{conn.provider} · {conn.name}] {ROW_LEFT_FOR_NEXT_CYCLE}")
                                conn_detail["actions"].append(ROW_LEFT_FOR_NEXT_CYCLE)
                        if renewed and saved:
                            summary["refreshed"] += 1
                            log_msg("SUCCESS", f"[{conn.provider} · {conn.name}] Credentials updated successfully in SQLite")
                        break

                if not handled:
                    reason = "Provider without specific handler; format preserved"
                    if conn.base_url and not (conn.has_api_key or conn.is_oauth):
                        # The reason an instance is not checked, where the operator looks.
                        reason = (
                            f"Not checked: {host_of(str(conn.base_url))} is not recognised as a local instance "
                            "(localhost, a loopback address, host.docker.internal, a .local name "
                            "or a single-word name such as a Docker service)"
                        )
                        conn_detail["actions"].append(reason)
                    log_msg("INFO", f"[{conn.provider} · {conn.name}] {reason}")
            except Exception as e:
                denied = self._denied(e)
                if denied:
                    return denied
                log_msg("FAILURE", f"[{conn.provider} · {conn.name}] {step} error: {e}")
                # Sem isto a excecao some do resumo: o agendador marca o
                # ciclo como bem-sucedido e o historico da tela nao
                # mostra a falha que acabou de acontecer.
                summary.setdefault("errors", []).append(
                    f"[{conn.provider} · {conn.name}] {e}"
                )
                conn_detail["actions"].append(f"{step} error: {e}")

            summary["details"].append(conn_detail)

        if encrypted:
            log_msg(
                "WARNING",
                f"{encrypted} connection(s) have credentials encrypted at rest by the gateway "
                "and are only monitored: no renewal, no host credential, no credential check",
            )

        # 3. The combos again, so that they follow the verdicts of this cycle. The
        # connections are read once more: a row the gateway changed meanwhile
        # counts as the gateway left it.
        stopped = self._sync_combos(summary)
        if stopped:
            return stopped

        # O agendador deriva o resultado do ciclo de summary["success"]. Sem
        # isto, um provider que levantou excecao aparecia no historico e o ciclo
        # ainda era anunciado como bem-sucedido.
        summary["success"] = not summary.get("errors")
        return summary


def run_daemon(settings: Settings, pending_request: Optional[Callable[[], bool]] = None):
    """Run the continuous daemon loop with signal handling and optional web server.

    `pendente` is called once a second until it returns True: what has to wait for
    the gateway to create its database folder.
    """
    engine = SyncEngine(settings)
    running = True

    def handle_signal(sig, frame):
        nonlocal running
        print(f"\n[!] Signal {sig} received. Shutting down {PRODUCT_NAME} gracefully...", flush=True)
        running = False

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    print("=" * 70, flush=True)
    print("[*] 9RTKSYNC · 9ROUTER UNIVERSAL TOKEN & CONNECTION SYNCHRONIZER", flush=True)
    print(f"   SQLite DB:    {settings.db_path}", flush=True)
    print(f"   Gateway URL:  {settings.router_url}", flush=True)
    print(f"   Host Home:    {engine.discovery.host_home}", flush=True)
    print(f"   Interval:     {settings.sync_interval}s · Refresh Margin: {settings.refresh_margin}s", flush=True)
    print("=" * 70, flush=True)

    # Initial scan of available host credentials
    discovered = engine.discovery.discover_all()
    found_any = False
    for prov, info in discovered.items():
        if info:
            found_any = True
            log_msg("DISCOVERY", f"Host credential detected: [{prov}] -> {info.get('source_path')}")
    if not found_any:
        log_msg("DISCOVERY", f"No pre-existing local credentials detected in {engine.discovery.host_home}")

    # Initialize dedicated CronScheduler for continuous OAuth renewal
    cron_scheduler = CronScheduler(
        sync_callback=engine.sync_all,
        interval_seconds=settings.cron_interval,
        name=f"{PRODUCT_NAME}-CronScheduler",
    )

    # Start embedded web server if enabled
    if settings.enable_web:
        try:
            start_web_server(
                host=settings.web_host,
                port=settings.web_port,
                db_path=settings.db_path,
                router_url=settings.router_url,
                sync_callback=engine.sync_all,
                settings=settings,
                cron_scheduler=cron_scheduler,
            )
            print(f"[*] Web Dashboard active at: http://{settings.web_host}:{settings.web_port}", flush=True)
        except Exception as e:
            print(f"[!] Could not start web dashboard on port {settings.web_port}: {e}", flush=True)

    # Start background scheduler
    if settings.cron_enabled:
        cron_scheduler.start()
    else:
        print("[*] Automatic scheduler disabled (CRON_ENABLED=0); use manual trigger.", flush=True)

    while running:
        if pending_request and pending_request():
            pending_request = None
        time.sleep(1)

    cron_scheduler.stop()
    print(f"[*] {PRODUCT_NAME} terminated cleanly.", flush=True)

