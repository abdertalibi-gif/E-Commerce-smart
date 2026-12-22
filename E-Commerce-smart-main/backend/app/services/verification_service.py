"""Persistance des traces de vérification dans Neon.

Une observation vérifiée est enregistrée **même quand le prix est inchangé** :
c'est la seule façon de distinguer « produit revu récemment, prix stable » de
« produit plus jamais vérifié ». Les anciennes lignes de `prices` ne sont jamais
modifiées ni supprimées.

Écriture conditionnelle : la table `verification_observations` n'existe qu'après
application de la migration additive proposée. Tant que la migration n'est pas
approuvée, `is_enabled()` renvoie False et aucun write n'est tenté.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core.clock import as_utc, utc_now
from app.core.schema_extra import table_exists, verification_observations

logger = logging.getLogger("smart_ecommerce.verification")


def is_enabled(db: Session) -> bool:
    """Vrai uniquement si la table additive existe réellement dans la base courante."""

    try:
        return table_exists(db, "verification_observations")
    except Exception:  # pragma: no cover - dépend du driver
        return False


def classify_comparison(
    *,
    price: Optional[float],
    previous_price: Optional[float],
    availability: str,
    source_status: str = "completed",
) -> str:
    """Classe le résultat de comparaison sans jamais inventer de prix."""

    if source_status in {
        "source_unavailable",
        "blocked_policy",
        "rate_limited",
        "failed",
    }:
        return "source_unavailable"
    if price is None or price <= 0:
        return "invalid"
    if (availability or "").strip().lower() not in {"in_stock", "available", "disponible"}:
        return "unavailable"
    if previous_price is not None and round(float(previous_price), 2) == round(float(price), 2):
        return "unchanged"
    return "changed"


def record_observation(
    db: Session,
    *,
    product_id: int,
    seller_id: int,
    source: str,
    checked_at: Optional[datetime] = None,
    observed_at: Optional[datetime] = None,
    price: Optional[float] = None,
    previous_price: Optional[float] = None,
    currency: Optional[str] = None,
    availability: str = "unverified",
    verification_status: str = "verified",
    source_url: Optional[str] = None,
    source_status: str = "completed",
    note: Optional[str] = None,
    job_id: Optional[int] = None,
) -> Optional[str]:
    """Insère une trace de vérification. Retourne le résultat de comparaison ou None."""

    if not is_enabled(db):
        return None
    comparison = classify_comparison(
        price=price,
        previous_price=previous_price,
        availability=availability,
        source_status=source_status,
    )
    checked = as_utc(checked_at) or utc_now()
    observed = as_utc(observed_at) or checked
    values: dict[str, Any] = {
        "product_id": int(product_id),
        "seller_id": int(seller_id),
        "source": source,
        "source_url": source_url,
        "checked_at": checked,
        "observed_at": observed,
        "price": round(float(price), 2) if price is not None and float(price) > 0 else None,
        "previous_price": (
            round(float(previous_price), 2)
            if previous_price is not None and float(previous_price) > 0
            else None
        ),
        "currency": (currency or "").upper() or None,
        "verification_status": verification_status or "verified",
        "comparison_result": comparison,
        "note": note,
        "job_id": job_id,
    }
    db.execute(verification_observations.insert().values(**values))
    return comparison


def latest_checked_at(db: Session, source: Optional[str] = None) -> Optional[datetime]:
    """Dernière vérification persistée (source de vérité pour le dashboard)."""

    if not is_enabled(db):
        return None
    from sqlalchemy import select, func

    stmt = select(func.max(verification_observations.c.checked_at))
    if source:
        stmt = stmt.where(verification_observations.c.source == source)
    return as_utc(db.execute(stmt).scalar_one_or_none())
