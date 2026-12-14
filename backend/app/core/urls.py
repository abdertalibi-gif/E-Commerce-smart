"""URL provenance helpers.

Only public, traceable source pages may be exposed as provenance. Authentication
and checkout pages are never a valid product/review source, so they are removed
instead of being shown as if they linked to the observed item.
"""

from __future__ import annotations

from typing import Optional
from urllib.parse import urlparse

# Path fragments that never identify a catalog product or a review page.
_BLOCKED_PATH_MARKERS = (
    "/login",
    "/signin",
    "/sign-in",
    "/register",
    "/customer/account",
    "/checkout",
    "/cart",
)


def sanitize_public_url(value: Optional[str]) -> Optional[str]:
    """Return a usable public http(s) URL, or ``None`` when it is not traceable."""

    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    path = parsed.path.lower()
    if any(marker in path for marker in _BLOCKED_PATH_MARKERS):
        return None
    return cleaned
