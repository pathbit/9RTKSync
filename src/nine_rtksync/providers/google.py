"""Google credential handler (Antigravity and Gemini CLI)."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from ..credential_check import close_http_error
from ..discovery import same_account
from ..models import ConnectionRecord
from ..normalizer import ms_to_iso, parse_iso_or_str_to_ms, token_lifetime_seconds
from .base import BaseProvider, open_without_redirects


# How long a renewal made because of a running lock is not repeated. One hour
# is the lifetime of the tokens this handler renews: before that the token is
# the one just obtained, and near its end the expiry rule renews it anyway.
LOCK_RENEWAL_INTERVAL_MS = 60 * 60 * 1000


def _lock_until_ms(value: Any) -> Optional[int]:
    """Instant at which a rate-limit lock ends, or None when the value is not an instant.

    The gateway releases a lock by writing the key with JSON null, so the mere
    presence of rateLimitedUntil or of a modelLock_* key says nothing: a lock
    counts only while this instant is in the future.
    """
    try:
        return parse_iso_or_str_to_ms(value)
    except (ValueError, OverflowError):
        return None


class GoogleProvider(BaseProvider):
    """OAuth manager for Google Antigravity and Gemini CLI."""

    OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"

    def __init__(self, credential_paths: Optional[List[str]] = None, discovery: Optional[Any] = None):
        self.credential_paths = credential_paths or []
        self.discovery = discovery

    def can_handle(self, conn: ConnectionRecord) -> bool:
        return conn.provider in ("antigravity", "gemini-cli")

    def find_local_credential_file(self, provider: str = "") -> Optional[str]:
        """Locate host-mounted token file."""
        if self.discovery:
            disc = self.discovery.discover_google(provider)
            if disc and disc.get("source_path"):
                return disc["source_path"]
        for p in self.credential_paths:
            if p and os.path.exists(p) and os.path.isfile(p):
                return p
        return None

    def read_local_credential(self, provider: str = "") -> Optional[Dict[str, Any]]:
        """Read local token file if present."""
        if self.discovery:
            disc = self.discovery.discover_google(provider)
            if disc and disc.get("accessToken"):
                return {
                    "access_token": disc.get("accessToken"),
                    "refresh_token": disc.get("refreshToken"),
                    "client_id": disc.get("clientId"),
                    "client_secret": disc.get("clientSecret"),
                    "expiry": disc.get("expiry"),
                    "email": disc.get("email"),
                    "id_token": disc.get("idToken"),
                }
        path = self.find_local_credential_file(provider)
        if not path:
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            tok = data.get("access_token") or data.get("accessToken") or data.get("token")
            if tok and "access_token" not in data:
                data["access_token"] = tok
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def discover_client_secrets(
        self, conn: ConnectionRecord, local: Optional[Dict[str, Any]] = None
    ) -> Tuple[str, str]:
        """Extract clientId and clientSecret from payload or environment variables.

        Antigravity and Gemini CLI are two OAuth clients: each has its own pair of
        variables, and GOOGLE_CLIENT_ID/SECRET serves whichever has none.
        The host may supply a matching application pair for this provider.
        Only the account-specific path may use its access or refresh token.
        """
        prefix = conn.provider.upper().replace("-", "_")
        client_id = (conn.data.get("clientId") or os.environ.get(f"{prefix}_CLIENT_ID")
                     or os.environ.get("GOOGLE_CLIENT_ID", ""))
        client_secret = (conn.data.get("clientSecret") or os.environ.get(f"{prefix}_CLIENT_SECRET")
                         or os.environ.get("GOOGLE_CLIENT_SECRET", ""))
        if client_id and client_secret:
            return client_id, client_secret

        if local:
            host_id = local.get("client_id") or local.get("clientId")
            host_secret = local.get("client_secret") or local.get("clientSecret")
            if (host_id and host_secret and (not client_id or client_id == host_id)
                    and (not client_secret or client_secret == host_secret)):
                return host_id, host_secret

        # Fallback: discover in the gateway provider files if running in the same container/volume
        data_dir = os.environ.get("DATA_DIR", "/app/data")
        candidate_files = [
            os.path.join(data_dir, "shared.js"),
            "/app/data/shared.js",
            "/app/open-sse/providers/shared.js",
            "/app/open-sse/providers/registry/%s.js" % ("gemini-cli" if conn.provider == "gemini-cli" else "antigravity"),
        ]
        for fpath in candidate_files:
            if os.path.exists(fpath):
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        content = f.read()
                    import re
                    m_id = re.search(r'clientId:\s*["\']([^"\']+)["\']', content)
                    m_sec = re.search(r'clientSecret:\s*["\']([^"\']+)["\']', content)
                    if m_id and not client_id:
                        client_id = m_id.group(1)
                    if m_sec and not client_secret:
                        client_secret = m_sec.group(1)
                    if client_id and client_secret:
                        break
                except Exception:
                    pass

        return client_id or "", client_secret or ""

    def refresh_oauth_token(
        self, refresh_token: str, client_id: str, client_secret: str
    ) -> Tuple[bool, Optional[Dict[str, Any]], str]:
        """Send standard HTTPS request to oauth2.googleapis.com."""
        if not client_id or not client_secret:
            return False, None, "client_id or client_secret not configured in environment nor found in shared.js"
        payload = urllib.parse.urlencode({
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
        }).encode("utf-8")

        req = urllib.request.Request(
            self.OAUTH_TOKEN_URL,
            data=payload,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": "9rtksync/1.0",
            },
            method="POST",
        )

        try:
            with open_without_redirects(req, timeout=20.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return True, data, "OK"
        except urllib.error.HTTPError as e:
            try:
                err_body = e.read().decode("utf-8", errors="replace")[:300]
            finally:
                close_http_error(e)
            return False, None, f"HTTP {e.code}: {err_body}"
        except Exception as e:
            return False, None, str(e)

    def check_and_refresh(
        self, conn: ConnectionRecord, margin_seconds: int = 900, **kwargs
    ) -> Tuple[bool, Optional[Dict[str, Any]], List[str]]:
        messages: List[str] = []
        data = dict(conn.data)
        now_ms = int(time.time() * 1000)

        # 1. If the host holds a login of this very account
        found = self.read_local_credential(conn.provider)
        local = found if found and same_account(data, conn.columns.get("email"), found) else None
        if found and not local:
            messages.append("The login found on this host is not this account's: not applied")
        needs_refresh = False

        if local:
            local_ref = local.get("refresh_token") or local.get("refreshToken")
            if local_ref and data.get("refreshToken") != local_ref:
                data["refreshToken"] = local_ref
                needs_refresh = True
                messages.append("RefreshToken updated from host")

            local_tok = local.get("access_token") or local.get("accessToken")
            local_exp_ms = parse_iso_or_str_to_ms(local.get("expiry"))
            # The margin is in seconds and the instants are in milliseconds.
            local_is_valid = (local_exp_ms is None or local_exp_ms > (now_ms + margin_seconds * 1000))

            if local_tok and local_tok != data.get("accessToken") and local_is_valid and not data.get("rateLimitedUntil") and not data.get("errorCode"):
                data["accessToken"] = local_tok
                data["expiresAt"] = ms_to_iso(local_exp_ms or (now_ms + (3599 * 1000)))
                data["testStatus"] = "active"
                messages.append("Token updated from host local credential file")
                return True, data, messages

        # 2. Evaluate need for renewal
        rem = conn.remaining_seconds

        # Released (null) and expired locks are not a reason to renew anything.
        lock_running = any(
            (_lock_until_ms(v) or 0) > now_ms
            for k, v in data.items()
            if k == "rateLimitedUntil" or k.startswith("modelLock_")
        )

        # A lock that is still running asks for ONE renewal, not one per cycle.
        # The renewal leaves the cooldown where the gateway put it, so without
        # this the reason to renew would be there again in every cycle until
        # the lock expires (measured: a token renewed every cycle for hours).
        renewed_ms = _lock_until_ms(data.get("lastRefreshAt"))
        renewed_lately = renewed_ms is not None and 0 <= now_ms - renewed_ms < LOCK_RENEWAL_INTERVAL_MS

        if data.get("errorCode") in (401, 403) or data.get("lastError") or (lock_running and not renewed_lately):
            needs_refresh = True
            messages.append("Connection has pending error or model lock on gateway; triggering OAuth renewal")

        if rem is None:
            needs_refresh = True
            messages.append("expiresAt missing or corrupted")
        elif rem <= margin_seconds:
            needs_refresh = True
            messages.append(f"Validity near expiration ({rem}s remaining <= {margin_seconds}s)")

        if not needs_refresh:
            messages.append(f"Token valid for another {rem // 60} min")
            return False, None, messages

        # 3. Perform OAuth renewal
        refresh_token = data.get("refreshToken")
        if not refresh_token and local:
            refresh_token = local.get("refresh_token") or local.get("refreshToken")

        if not refresh_token:
            messages.append("refreshToken not available for automated renewal")
            return False, None, messages

        client_id, client_secret = self.discover_client_secrets(conn, found)
        if not client_id or not client_secret:
            messages.append("clientId or clientSecret not found for this provider")
            return False, None, messages

        ok, resp, err = self.refresh_oauth_token(refresh_token, client_id, client_secret)
        token = resp.get("access_token") if ok and isinstance(resp, dict) else None
        if ok and not (isinstance(token, str) and token.strip()):
            # Writing it would erase the stored token and announce a renewal.
            ok, err = False, "the provider answered without an access_token"
        if not ok:
            messages.append(f"OAuth renewal failed: {err}")
            return False, None, messages

        expires_in = token_lifetime_seconds(resp.get("expires_in"), 3599)
        data["accessToken"] = token
        if resp.get("refresh_token"):
            data["refreshToken"] = resp["refresh_token"]
        data["expiresAt"] = ms_to_iso(now_ms + (expires_in * 1000))
        data["testStatus"] = "active"

        # Clean residual locks and errors. A cooldown that is still running is
        # the gateway's and stays in place, with its backoff level: renewing a
        # token does not lift a rate limit. Only released (null) or expired
        # locks are removed; a value that cannot be read is left alone.
        still_cooling = False
        for k in list(data.keys()):
            if k != "rateLimitedUntil" and not k.startswith("modelLock_"):
                continue
            until_ms = _lock_until_ms(data[k])
            if until_ms and until_ms > now_ms:
                still_cooling = True
            elif data[k] is None or until_ms:
                del data[k]
        if not still_cooling:
            data["backoffLevel"] = 0
        if "errorCode" in data:
            del data["errorCode"]
        if "lastError" in data:
            del data["lastError"]
        if "lastErrorAt" in data:
            del data["lastErrorAt"]

        messages.append(f"Access token successfully renewed via Google OAuth ({expires_in}s)")
        return True, data, messages

