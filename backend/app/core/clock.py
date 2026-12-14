"""Horodatage UTC explicite — aucune correction manuelle de fuseau.

Le décalage de une heure observé pendant l'audit vient de l'horloge de la machine
Windows (l'offset annoncé ne correspondait pas à l'heure réelle). Ce module ne
compense **jamais** ce décalage dans le code : il produit des datetimes
timezone-aware en UTC et expose un diagnostic permettant de le mesurer. La
correction doit être faite au niveau du système (synchronisation NTP), pas en
ajoutant ou en retirant une heure aux données.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional


def utc_now() -> datetime:
    """Heure UTC courante, timezone-aware."""

    return datetime.now(timezone.utc)


def as_utc(value: Optional[datetime]) -> Optional[datetime]:
    """Normalise un datetime en UTC sans changer l'instant représenté."""

    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def iso_utc(value: Optional[datetime]) -> Optional[str]:
    dt = as_utc(value)
    return dt.isoformat() if dt is not None else None


def clock_drift_seconds(app_time: datetime, db_time: datetime) -> float:
    """Écart signé (DB - application) en secondes, arrondi au centième."""

    return round((as_utc(db_time) - as_utc(app_time)).total_seconds(), 2)
