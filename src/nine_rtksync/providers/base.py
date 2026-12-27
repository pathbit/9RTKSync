"""Base interface for authentication and credential providers."""

import urllib.request
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from ..models import ConnectionRecord


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A 3xx comes back as an error: a token answered by another address is never stored."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def open_without_redirects(request: urllib.request.Request, timeout: float) -> Any:
    """`urlopen` for the renewal requests, without following redirects."""
    return _OPENER.open(request, timeout=timeout)


class BaseProvider(ABC):
    """Base class for credential provider handlers."""

    @abstractmethod
    def can_handle(self, conn: ConnectionRecord) -> bool:
        """Determine whether this provider handles the specified connection."""
        pass

    @abstractmethod
    def check_and_refresh(
        self, conn: ConnectionRecord, margin_seconds: int = 900, **kwargs
    ) -> Tuple[bool, Optional[Dict[str, Any]], List[str]]:
        """
        Verify connection and perform proactive renewal if necessary.
        Returns: (renewed: bool, updated_data: Optional[dict], messages: list[str])
        """
        pass

