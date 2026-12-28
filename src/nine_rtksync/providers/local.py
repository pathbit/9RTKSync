"""Handler for local and OpenAI-compatible providers (Ollama, vLLM, LMStudio)."""

import http.client
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from ..credential_check import STATE_UNREACHABLE, close_http_error
from ..gateway import credential_is_protected
from ..identity import PRODUCT_NAME
from ..models import ConnectionRecord
from .base import BaseProvider

# Catalog endpoints, in attempt order: Ollama-native and the OpenAI standard.
MODEL_CATALOG_PATHS = ("/api/tags", "/v1/models", "/models")
# A busy Ollama takes seconds to list its models; a short wait paints a healthy one down.
PROBE_TIMEOUT_SECONDS = 10.0

# Added to the error of a path that answered after a redirect, when the
# connection has a key: the key goes to the stored address only.
KEY_NOT_SENT_AFTER_REDIRECT = (
    " (after a redirect: the key is not sent to the address the instance pointed at; "
    "store the final address in baseUrl)"
)


class LocalProvider(BaseProvider):
    """Health monitor for local instances and OpenAI-compatible proxies."""

    def can_handle(self, conn: ConnectionRecord) -> bool:
        return conn.is_local

    def discover_models(self, base_url: str, api_key: str = "") -> Tuple[List[str], str]:
        """Query the local instance catalog.

        Returns ``(models, error)``. An **empty error means the instance
        answered**, even with an empty catalog: a freshly installed Ollama with
        no model pulled is online, and reporting it as unreachable would light
        up the dashboard for a service that is working.
        """
        if not base_url:
            return [], "baseUrl not declared on the connection"

        root = base_url.rstrip("/")
        # An OpenAI-shaped baseUrl already ends in /v1; the root serves /api/tags.
        origin = root[: -len("/v1")] if root.endswith("/v1") else root
        last_error = ""
        answered = False
        if api_key and ("\n" in api_key or "\r" in api_key):
            # The HTTP client refuses such a header and quotes the whole value
            # in its error, which would land in the log and on the page.
            return [], "the stored key holds a line break: it was not sent"

        for path in MODEL_CATALOG_PATHS:
            target = f"{origin}{path}" if path.startswith("/api") else f"{root}{path}"
            try:
                req = urllib.request.Request(target, headers={"User-Agent": f"{PRODUCT_NAME}-LocalProbe/1.0"})
                if api_key:
                    # Unredirected: urllib repeats every other header at the
                    # target of a 3xx, and the key is for this address only.
                    req.add_unredirected_header("Authorization", f"Bearer {api_key}")
                with urllib.request.urlopen(req, timeout=PROBE_TIMEOUT_SECONDS) as resp:
                    body = resp.read()
            except urllib.error.HTTPError as e:
                # The host answered, this path just is not the right one — keep trying.
                last_error = str(e)
                close_http_error(e)
                if api_key and getattr(req, "redirect_dict", None):
                    # urllib followed a 3xx, and the key stayed behind.
                    last_error += KEY_NOT_SENT_AFTER_REDIRECT
                continue
            except (urllib.error.URLError, OSError) as e:
                # Nothing is listening: trying the remaining paths only multiplies the
                # timeout (once per endpoint) on every sweep. Give up now.
                return [], str(e)
            except (ValueError, http.client.InvalidURL) as e:
                # Raised while the request was being put together. The text
                # quotes the address or a character of the key: only the kind.
                return [], f"the request could not be built ({type(e).__name__})"
            except http.client.HTTPException as e:
                # Something answered and did not speak HTTP, or cut the answer
                # short. Only the kind: the text is what the other side sent.
                last_error = f"the answer is not HTTP ({type(e).__name__})"
                continue
            try:
                payload = json.loads(body.decode("utf-8"))
            except ValueError as e:
                last_error = str(e)
                continue

            # Getting here means a valid HTTP response and parseable JSON: the service is
            # up, with or without a model.
            answered = True
            models = self._extract_model_names(payload)
            if models:
                return models, ""

        if answered:
            return [], ""
        return [], last_error or "no model returned by the local instance"

    @staticmethod
    def _extract_model_names(payload: Any) -> List[str]:
        """Extract model names from the Ollama (/api/tags) and OpenAI (/v1/models) shapes."""
        if not isinstance(payload, dict):
            return []
        entries = payload.get("models") or payload.get("data") or []
        names = []
        for entry in entries:
            if isinstance(entry, str):
                names.append(entry)
            elif isinstance(entry, dict):
                name = entry.get("name") or entry.get("id") or entry.get("model")
                if name:
                    names.append(str(name))
        return names

    def check_and_refresh(
        self, conn: ConnectionRecord, margin_seconds: int = 900, **kwargs
    ) -> Tuple[bool, Optional[Dict[str, Any]], List[str]]:
        messages: List[str] = []
        data = dict(conn.data)
        modified = False

        # A rateLimitedUntil that is still running is the gateway's cooldown and
        # stays where it is; the normalizer already removes the expired ones.

        # Discover the models the local instance serves, so the dashboard can show them.
        # An envelope is never a bearer: a keyless connection is probed without one.
        api_key = "" if credential_is_protected(conn.api_key) else conn.api_key or ""
        models, probe_error = self.discover_models(conn.base_url or "", api_key)
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

        # An empty error means the instance responded -- with a full or empty catalog.
        # A freshly made install, with no model downloaded, is up.
        if models or not probe_error:
            # Includes the case of emptying: an instance that had models and now has none
            # must stop showing them, otherwise the screen shows forever a catalog that no
            # longer exists.
            if data.get("discoveredModels") != models:
                data["discoveredModels"] = models
                modified = True
            if models:
                messages.append(
                    f"Local instance answered with {len(models)} model(s): {', '.join(models[:5])}"
                )
            else:
                messages.append("Local instance answered with an empty model catalog")

            marked = (data.get("testStatus") == "unreachable"
                       or data.get("credentialState") == STATE_UNREACHABLE)
            # An error of a request the gateway made carries errorCode and is its
            # own. Without one, the text left is a connection error just disproved.
            stale = bool(data.get("lastError")) and not data.get("errorCode")
            if marked or stale or data.get("testStatus") != "active":
                if marked:
                    data.pop("credentialState", None)
                if marked or stale:
                    for key in ("lastError", "lastErrorAt"):
                        data.pop(key, None)
                data["testStatus"] = "active"
                data["lastTested"] = now_iso
                modified = True
                messages.append("Local status marked as operational (active)")
        else:
            # With no catalog response the connection is not assumed healthy: this is
            # exactly the "the local Ollama went down and nobody noticed" case.
            messages.append(f"Local instance did not answer the model catalog: {probe_error}")
            # Not "error": the gateway leaves an account in "error" out of model
            # discovery, and this probe runs from the synchronizer's network,
            # which may not reach an instance the gateway does reach.
            if data.get("testStatus") != "unreachable" or data.get("credentialState") != STATE_UNREACHABLE:
                data["testStatus"] = "unreachable"
                data["credentialState"] = STATE_UNREACHABLE
                data["lastError"] = probe_error
                data["lastErrorAt"] = now_iso
                data["lastTested"] = now_iso
                modified = True

        # A local probe never refreshes a credential: it discovers catalog and state.
        # The first element is the refresh count of the cycle, so here it is always
        # False; the data goes on to be written anyway.
        return False, data if modified else None, messages

