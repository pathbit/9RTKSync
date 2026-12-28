"""Static API key connection handler."""

from typing import Any, Dict, List, Optional, Tuple

from ..credential_check import (
    DEFAULT_TIMEOUT_SECONDS,
    STATE_INVALID,
    STATE_RATE_LIMITED,
    STATE_UNREACHABLE,
    STATE_VALID,
    check_api_key,
)
from ..models import ConnectionRecord
from .base import BaseProvider

# What the live check writes on a row, and the start of the error it records.
CHECK_FIELDS = ("credentialState", "credentialDetail", "credentialHttpStatus",
                "credentialLatencyMs", "credentialCheckedAt")
REJECTED_ERROR = "API key rejected by the provider"


class ApiKeyProvider(BaseProvider):
    """Health monitor for static API key providers.

    Validation is off by default in constructors that do not ask for it, so a
    test or a dry run never reaches out to the internet by accident.
    """

    def __init__(
        self,
        discovery: Optional[Any] = None,
        validate_credentials: bool = False,
        validation_timeout: float = DEFAULT_TIMEOUT_SECONDS,
        opener: Optional[Any] = None,
    ):
        self.discovery = discovery
        self.validate_credentials = validate_credentials
        self.validation_timeout = validation_timeout
        self.opener = opener

    def can_handle(self, conn: ConnectionRecord) -> bool:
        # Uma instancia local carrega uma chave de fachada, entao `has_api_key`
        # sozinho tambem casaria com ela. Como este provider vem antes do
        # LocalProvider na lista, o laco daria break aqui e o catalogo local
        # nunca seria descoberto -- e por isso que o Ollama local aparecia sem
        # modelo nenhum no painel.
        return conn.has_api_key and not conn.is_local

    def check_and_refresh(
        self, conn: ConnectionRecord, margin_seconds: int = 900, **kwargs
    ) -> Tuple[bool, Optional[Dict[str, Any]], List[str]]:
        messages: List[str] = []
        data = dict(conn.data)
        # Checking a key is never a renewal: the first element is always False.
        modified = False

        # 1. A different key for this provider on the host is reported, never
        # written: a key names no account, and written over every connection of
        # the provider it would destroy the keys of the other accounts.
        if self.discovery:
            local = self.discovery.get_credential_for_provider(conn.provider)
            if local and local.get("apiKey") and local.get("apiKey") != data.get("apiKey"):
                src = local.get("source_path", "host")
                messages.append(f"The API key on the host differs from this connection's; not written ({src})")

        # 2. A rateLimitedUntil that is still running is the gateway's cooldown
        # and stays where it is, with its backoffLevel; the normalizer already
        # removes the expired ones.

        # 3. Ask the provider whether the key still works.
        #
        # This used to stamp testStatus = "ok" unconditionally, which is why the
        # panel showed every API key as healthy: nothing had ever been verified,
        # and a revoked key stayed green until a real request failed.
        checked_at = data.get("credentialCheckedAt")
        own_rejection = (
            str(data.get("lastError", "")).startswith(REJECTED_ERROR + " (")
            and (not checked_at or not data.get("lastErrorAt") or data["lastErrorAt"] == checked_at)
        )
        clear_rejection = not self.validate_credentials
        if self.validate_credentials:
            result = check_api_key(
                conn.provider,
                str(data.get("apiKey") or conn.api_key or ""),
                base_url=conn.base_url,
                timeout=self.validation_timeout,
                opener=self.opener,
            )
            if own_rejection and result.state not in (STATE_VALID, STATE_INVALID):
                # A timeout or throttle does not make the key usable again.
                messages.append("Keeping the previous key rejection: no conclusive response")
                return False, None, messages
            data.update(result.to_dict())
            data["lastTested"] = result.checked_at
            modified = True
            if result.state == STATE_VALID:
                clear_rejection = True
                data["testStatus"] = "active"
                # A 4xx other than 401/403 still proves authentication went
                # through -- the probe sends an empty body on purpose, and the
                # provider only gets to complain about the body after it has
                # accepted the key. Saying just "accepted (HTTP 400)" made the
                # screen look wrong; the sentence now explains the number.
                messages.append(
                    f"Authentication accepted by the provider ({result.detail})"
                    if result.detail and "200" in str(result.detail)
                    else f"Authentication accepted; the probe request itself was refused ({result.detail})"
                )
            elif result.state == STATE_INVALID:
                # Do not claim health the provider just denied.
                data["testStatus"] = "error"
                # The gateway shows this next to the account.
                data["lastError"] = f"{REJECTED_ERROR} ({result.detail})"
                data["lastErrorAt"] = result.checked_at
                messages.append(f"API key REJECTED by the provider ({result.detail})")
            elif result.state == STATE_RATE_LIMITED:
                messages.append(f"Provider rate limited the validation ({result.detail})")
            elif result.state == STATE_UNREACHABLE:
                messages.append(f"Key not verified: {result.detail}")
            else:
                messages.append(result.detail or "Credential not verifiable")
        elif data.get("credentialState"):
            if checked_at and data.get("lastTested") == checked_at:
                data.pop("lastTested")
            # The check is off: the old verdict would stay on screen for ever.
            for name in CHECK_FIELDS:
                data.pop(name, None)
            modified = True

        if own_rejection and clear_rejection:
            # Only a positive check or an explicit opt-out retires our refusal.
            data.pop("lastError", None)
            data.pop("lastErrorAt", None)
            if data.get("testStatus") == "error":
                data.pop("testStatus")
            modified = True

        if not messages:
            messages.append("API key unchanged")

        return False, data if modified else None, messages

