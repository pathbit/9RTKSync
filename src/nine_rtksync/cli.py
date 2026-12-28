"""Command line interface (CLI) for this synchronizer."""

import argparse
import sys

from .config import Settings
from .daemon import SyncEngine, run_daemon
from .identidade import NOME_DO_GATEWAY, NOME_DO_PRODUTO
from .gateway import banco_sem_permissao, banco_utilizavel, get_all_combos, get_all_connections
from .logs import setup_logging


# The marker says whether there is something to do: an account nobody has checked
# is not an error, and a refused one is not "ok".
STATUS_MARKERS = {
    "active": "[ok]", "no_expiration": "[ok]",
    "expiring_soon": "[!]", "unknown_expiry": "[!]", "rate_limited": "[!]",
    "not_checked": "[-]", "unknown": "[-]", "disabled": "[-]",
}

def print_status_table(settings: Settings):
    """Render a formatted table displaying the status of all connections in terminal."""
    usable, reason = banco_utilizavel(settings.db_path)
    if not usable:
        print(f"[ERROR] {reason}", file=sys.stderr)
        sys.exit(1)
    try:
        conns = get_all_connections(settings.db_path)
        combos = get_all_combos(settings.db_path)
    except Exception as e:
        # A refusal of access names its cure; any other failure is shown as it is.
        reason = banco_sem_permissao(settings.db_path, e) or e
        print(f"[ERROR] Error querying SQLite database ({settings.db_path}): {reason}", file=sys.stderr)
        sys.exit(1)

    print("\n" + "=" * 76)
    print("[*] 9RTKSYNC · 9ROUTER CONNECTIONS AND COMBOS STATUS")
    print(f"   Database: {settings.db_path}")
    print("=" * 76)

    print(f"\n[*] Registered Connections ({len(conns)}):")
    print(f"  {'PROVIDER':<16} {'NAME':<26} {'TYPE':<10} {'STATUS':<10} {'VALIDITY':<14}")
    print("  " + "-" * 74)

    for c in conns:
        tipo = "OAuth 2.0" if c.is_oauth else ("API Key" if c.has_api_key else "Other")
        rem = c.remaining_seconds
        if c.is_oauth:
            if rem is None:
                val_str = "Unreadable" if c.expiry_unreadable else "No expiry"
            elif rem <= 0:
                val_str = "Expired!"
            else:
                val_str = f"{rem // 60} min ({rem}s)"
        else:
            # Chave de API nao carrega validade; dizer "ilimitada" seria
            # uma afirmacao que nada no dado sustenta.
            val_str = "Not applicable"

        status_icon = STATUS_MARKERS.get(c.health_status, "[ERROR]")
        # The name column is nullable in the gateway's schema.
        print(f"  {c.provider:<16} {(c.name or '')[:25]:<26} {tipo:<10} {status_icon} {c.health_status:<7} {val_str:<14}")

    print(f"\n[*] Resilience & Fallback Combos ({len(combos)}):")
    print(f"  {'COMBO NAME':<26} {'TYPE':<12} {'CASCADE MODELS'}")
    print("  " + "-" * 74)

    for cb in combos:
        models = cb.get("models", [])
        kind = cb["kind"] or "-"
        print(f"  {cb['name']:<26} {kind:<12} {len(models)}: {', '.join(models[:3])}{'...' if len(models) > 3 else ''}")

    print("\n" + "=" * 76 + "\n")

    # Listou, mas nenhum ciclo consegue gravar: sair com 0 escondia isso de um script.
    recusa = banco_sem_permissao(settings.db_path)
    if recusa:
        print(f"[ERROR] {recusa}", file=sys.stderr)
        sys.exit(1)


def recovery_notice(recovery_file: str, recovery_hash: str) -> str:
    """Logging template (one %s, the path) that says where the recovery credential can be read.

    The file is read back before the line is written: when the folder cannot be
    written (wrong uid for the gateway's volume, read-only mount) the credential
    exists only in this process, and telling the operator to ``cat`` a file
    that was never created sends them after something that is not there.
    """
    try:
        with open(recovery_file, encoding="utf-8") as stored:
            saved = stored.read().strip() == recovery_hash
    except OSError:
        saved = False
    if saved:
        return (
            "[AUTH] Recovery credential generated for user 'admin'. Read it with: "
            "docker exec <container> cat %s  (or pin your own with DASHBOARD_RECOVERY_HASH)"
        )
    return (
        "[AUTH] Recovery credential generated for user 'admin', but it could not be saved in "
        "%s (this process cannot write there): it is valid only until this process "
        "ends and cannot be read. Point DATA_DIR at a folder this process can write, or pin your "
        "own with DASHBOARD_RECOVERY_HASH"
    )


def anunciar_recuperacao(settings: Settings, logger) -> bool:
    """Gera, uma vez, a credencial de recuperação e diz onde ela está.

    É a porta de volta ao painel para quem esqueceu a senha definida na tela. O
    valor NÃO vai para o log, que costuma ser coletado e lido por muita gente:
    fica no arquivo com modo 0600. Devolve False enquanto a pasta dele não
    existe -- quem a cria é o gateway.
    """
    if not settings.recovery_folder_ready():
        return False
    recovery_hash, generated_now = settings.ensure_recovery_hash()
    if generated_now and recovery_hash:
        recovery_file = settings.get_recovery_file_path()
        logger.warning(recovery_notice(recovery_file, recovery_hash), recovery_file)
    return True


def main():
    parser = argparse.ArgumentParser(
        prog=NOME_DO_PRODUTO,
        description=f"{NOME_DO_PRODUTO} · {NOME_DO_GATEWAY} Universal Token & Connection Synchronizer",
    )
    parser.add_argument(
        "--db-path",
        dest="db_path",
        help=f"Path to {NOME_DO_GATEWAY} SQLite database (data.sqlite)",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Display formatted table with connection status and exit",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Execute a single synchronization run and exit",
    )
    parser.add_argument(
        "--daemon",
        action="store_true",
        help="Run in continuous daemon mode (default)",
    )
    parser.add_argument(
        "--interval",
        type=int,
        help="Check interval in seconds for daemon mode (default: 300)",
    )
    parser.add_argument(
        "--margin",
        type=int,
        help="Prior renewal margin in seconds (default: 900)",
    )
    parser.add_argument(
        "--no-web",
        action="store_true",
        help="Disable embedded web dashboard",
    )
    parser.add_argument(
        "--port",
        type=int,
        help="Port for embedded web server (default: 9090)",
    )
    parser.add_argument(
        "--user",
        type=str,
        help="Username for web dashboard authentication (default: admin)",
    )
    parser.add_argument(
        "--password",
        type=str,
        help="Password for the web dashboard (no factory default; set it on the screen)",
    )

    args = parser.parse_args()
    try:
        settings = Settings.from_env()
    except ValueError as e:
        # An environment variable that should be a number and is not.
        print(f"[ERROR] {e}", file=sys.stderr)
        raise SystemExit(2)

    # As opcoes de linha de comando sao aplicadas ANTES de qualquer estado
    # persistente ser resolvido. Com --db-path apontando para outro lugar, o log
    # e a credencial de recuperacao nasciam ao lado do banco antigo, e a
    # autenticacao depois procurava o arquivo ao lado do banco novo: a
    # credencial de emergencia gerada e anunciada nunca abria o painel.
    if args.db_path:
        settings.db_path = args.db_path
    if args.interval:
        settings.sync_interval = args.interval
        # O agendador le cron_interval, que ja foi derivado do ambiente antes de
        # as opcoes chegarem aqui. Sem esta linha, --interval 60 aparecia no
        # banner de inicializacao e o cron seguia no intervalo antigo.
        settings.cron_interval = args.interval
    if args.port:
        settings.web_port = args.port

    logger = setup_logging(settings.db_path)

    if args.margin:
        settings.refresh_margin = args.margin
    if args.no_web:
        settings.enable_web = False
    if args.user:
        settings.dashboard_user = args.user
    if args.password:
        settings.dashboard_password = args.password

    if args.status:
        print_status_table(settings)
        return

    recuperacao_pronta = anunciar_recuperacao(settings, logger)

    if args.once:
        engine = SyncEngine(settings)
        res = engine.sync_all()
        if not res["success"]:
            reason = res.get("error") or "one or more connections could not be synchronized; check the log"
            print(f"[ERROR] Synchronization failed: {reason}", file=sys.stderr)
            raise SystemExit(1)
        if res.get("waiting_for_gateway"):
            print("[*] Waiting for the gateway to create its database.")
            return
        print(f"[*] Synchronization completed: {res['total_connections']} connections inspected, {res['normalized']} normalized, {res['refreshed']} renewed.")
        return

    # Daemon mode (default)
    pendente = None if recuperacao_pronta else (lambda: anunciar_recuperacao(settings, logger))
    run_daemon(settings, pendente)


if __name__ == "__main__":
    main()

