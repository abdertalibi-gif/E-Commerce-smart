"""Identité stable des produits — prévention des nouveaux doublons.

La table `product_identities` est additive et n'existe qu'après migration
approuvée. Lorsqu'elle est absente, le comportement historique (UPSERT sur
`model_ref`) est conservé : aucun doublon existant n'est fusionné ou supprimé.
"""

from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utc_now
from app.core.identity import source_identity_key
from app.core.schema_extra import table_exists
from app.core.schema_extra import product_identities
from app.models.product import Product

logger = logging.getLogger("smart_ecommerce.identity")


def is_enabled(db: Session) -> bool:
    try:
        return table_exists(db, "product_identities")
    except Exception:  # pragma: no cover
        return False


def find_product_by_identity(
    db: Session, source: str, source_url: Optional[str], external_id: Optional[str] = None
) -> Optional[Product]:
    if not is_enabled(db):
        return None
    key = source_identity_key(source, source_url, external_id)
    if not key:
        return None
    row = db.execute(
        select(product_identities.c.product_id, product_identities.c.source).where(
            product_identities.c.identity_key == key
        )
    ).first()
    if row is None:
        return None
    if (row.source or "").lower() != (source or "").lower():
        # Identité ambiguë : ne jamais fusionner automatiquement.
        logger.warning(
            "Identité %s déjà rattachée à la source '%s' ; fusion refusée pour '%s'.",
            key,
            row.source,
            source,
        )
        return None
    return db.get(Product, int(row.product_id))


def register_identity(
    db: Session,
    product_id: int,
    source: str,
    source_url: Optional[str],
    external_id: Optional[str] = None,
) -> bool:
    if not is_enabled(db):
        return False
    key = source_identity_key(source, source_url, external_id)
    if not key:
        return False
    existing = db.execute(
        select(product_identities.c.product_id).where(
            product_identities.c.identity_key == key
        )
    ).scalar_one_or_none()
    if existing is not None:
        return int(existing) == int(product_id)
    db.execute(
        product_identities.insert().values(
            identity_key=key,
            product_id=int(product_id),
            source=source,
            source_url=source_url,
            created_at=utc_now(),
        )
    )
    return True
