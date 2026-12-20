"""Identité stable d'une ressource collectée.

Le `model_ref` est dérivé de la page HTML et peut changer (ex. `AUTH-C1000INDEXHTML`
puis `AUTH-BK-1000`) sans que le produit change réellement. L'identité persistante
est donc calculée à partir de la source et de l'URL source normalisée.

Aucune fusion de produits existants n'est effectuée ici : cette fonction sert
uniquement à empêcher la création de **nouveaux** doublons.
"""

from __future__ import annotations

import hashlib
from urllib.parse import urlsplit, urlunsplit


def normalize_source_url(url: str | None) -> str:
    """Canonicalise une URL source : hôte/schéma en minuscules, query et fragment ignorés."""

    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return raw.lower()
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if not host:
        return raw.lower()
    netloc = host
    if parts.port is not None and parts.port not in (80, 443):
        netloc = f"{host}:{parts.port}"
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((scheme, netloc, path, "", ""))


def source_identity_key(
    source: str,
    source_url: str | None = None,
    external_id: str | None = None,
) -> str | None:
    """Clé stable `source|URL normalisée` (ou `source|external:<id>` en secours)."""

    src = (source or "").strip().lower()
    if not src:
        return None
    canonical = normalize_source_url(source_url)
    if canonical:
        material = f"{src}|{canonical}"
    elif (external_id or "").strip():
        material = f"{src}|external:{external_id.strip().upper()}"
    else:
        # Identité ambiguë : ne pas inventer de clé.
        return None
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]
