"""Self-healing and format normalization for credentials and rate-limit locks in the gateway store."""

import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

# Expiry text that every gateway variant reads: 'T' separator, seconds, any
# fraction digits and an explicit zone (Z or +hh:mm). The rewrites in Go and
# Rust accept nothing else (RFC 3339), so text in this shape is never rewritten.
_ZONED_ISO = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})"
)


# The longest lifetime taken at face value: a year. Access tokens live hours or days.
_MAX_TOKEN_SECONDS = 366 * 24 * 60 * 60


def token_lifetime_seconds(value: Any, default: int) -> int:
    """The `expires_in` a provider sent, as a number or numeric text; `default` when it is unusable.

    A bad value must not lose the tokens that came with it: some providers
    rotate the refresh token on each renewal, and the old one stops working.
    """
    if isinstance(value, bool):
        return default
    try:
        seconds = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default
    return seconds if 0 < seconds <= _MAX_TOKEN_SECONDS else default


def ms_to_iso(ms: Any) -> str:
    """Render epoch milliseconds as 'YYYY-MM-DDTHH:MM:SS.mmmZ' (UTC, three fraction digits).

    Same shape as JavaScript's toISOString(): it is what the original gateway
    writes and the only expiry shape that all variants of the family read (a
    JSON number is never refreshed by the rewrites and breaks two providers of
    the original). Raises when the instant has no four-digit year.
    """
    seconds, millis = divmod(int(ms), 1000)
    dt = datetime.fromtimestamp(seconds, tz=timezone.utc)
    return (
        f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}"
        f"T{dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}.{millis:03d}Z"
    )


def parse_iso_or_str_to_ms(val: Any) -> Optional[int]:
    """Convert various values (ISO string, numeric string, int, float) to epoch milliseconds."""
    if val is None or isinstance(val, bool):  # True is an int in Python, and is not second 1
        return None
    if isinstance(val, (int, float)):
        try:  # epoch in seconds (e.g. 1.7e9) becomes ms
            v = float(val)
            return None if v <= 0 else int(v * 1000) if v < 1e11 else int(v)
        except (OverflowError, ValueError):  # too large for a float, infinity or NaN
            return None

    if isinstance(val, str):
        val = val.strip()
        if not val:
            return None
        # Try direct numeric conversion
        try:
            number = float(val)
            return int(number * 1000) if number < 1e11 else int(number)
        except (ValueError, OverflowError):
            pass

        # Convert ISO 8601 format (e.g. '2026-09-12T11:54:08.336Z')
        iso_clean = val.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(iso_clean)
        except Exception:
            pass
        else:
            # A timestamp with NO time zone is read as UTC, which is how the gateways write
            # it -- the same rule as `models.parse_instant`. Letting Python assume the
            # machine's time zone made this module and models disagree by hours about the
            # SAME field: one erased the rate-limit lock because it considered it expired
            # while the other still drew it on the screen.
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return int(dt.timestamp() * 1000)

    return None


def normalize_connection_data(raw_data: Dict[str, Any]) -> Tuple[bool, Dict[str, Any], List[str]]:
    """
    Inspect connection data dictionary and apply self-healing:
    1. Rewrite an expiresAt that some gateway variant cannot read (number, numeric
       string, text without zone or with a space separator) as ISO 8601 text with
       milliseconds and Z. Text that already has 'T' and a zone is left untouched.
    2. Remove rate-limit locks (rateLimitedUntil) if cooldown has elapsed.
    3. Clear legacy backoffLevel penalties.

    Returns: (modified: bool, updated_data: dict, notes: list[str])
    """
    data = dict(raw_data)
    modified = False
    notes: List[str] = []
    now_ms = int(time.time() * 1000)

    # 1. Normalization of expiresAt
    expires_at = data.get("expiresAt")
    already_readable = isinstance(expires_at, str) and _ZONED_ISO.fullmatch(expires_at)
    if expires_at is not None and not isinstance(expires_at, bool) and not already_readable:
        # Zero, negative, boolean or unreadable values are left exactly as they
        # are: there is no instant to write, and inventing one would be a lie.
        try:
            converted_ms = parse_iso_or_str_to_ms(expires_at)
            canonical = ms_to_iso(converted_ms) if converted_ms and converted_ms > 0 else None
        except (TypeError, ValueError, OverflowError, OSError):
            canonical = None
        if canonical:
            data["expiresAt"] = canonical
            modified = True
            notes.append(f"expiresAt normalized to ISO 8601 text ({str(expires_at)[:32]} -> {canonical})")

    # If expiresAt is missing but expiresIn exists
    if "expiresAt" not in data and "expiresIn" in data:
        try:
            exp_in = int(data["expiresIn"])
            computed = ms_to_iso(now_ms + (exp_in * 1000))
            data["expiresAt"] = computed
            modified = True
            notes.append(f"expiresAt derived from expiresIn (+{exp_in}s): {computed}")
        except Exception:
            pass

    # 2. Unlock expired rateLimitedUntil
    rate_limited_until = data.get("rateLimitedUntil")
    if rate_limited_until is not None:
        lock_ms = parse_iso_or_str_to_ms(rate_limited_until)
        if lock_ms and lock_ms < now_ms:
            del data["rateLimitedUntil"]
            data["backoffLevel"] = 0
            modified = True
            notes.append("Expired rateLimitedUntil lock successfully cleared")

    # 3. Clean up expired model locks (modelLock_*)
    for k in list(data.keys()):
        if k.startswith("modelLock_"):
            lock_val = data[k]
            lock_ms = parse_iso_or_str_to_ms(lock_val)
            if lock_ms and lock_ms < now_ms:
                del data[k]
                modified = True
                notes.append(f"Temporary model lock {k} expired and removed")

    return modified, data, notes
