"""Stable category labels.

Marketplaces sometimes expose the same category under different spellings
depending on the page locale ("Electronics" vs "Électronique"). Displaying them
as two different segments would double-count the same market, so equivalent
labels are mapped to one canonical value. Unknown/custom categories are kept
verbatim — nothing is invented.
"""

from __future__ import annotations

import unicodedata
from typing import Optional

_CANONICAL_EQUIVALENTS = {
    "electronics": "Électronique",
    "electronique": "Électronique",
}


def _ascii_key(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold().strip()


def normalize_category(value: Optional[str]) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        return "Non classé"
    return _CANONICAL_EQUIVALENTS.get(_ascii_key(cleaned), cleaned)
