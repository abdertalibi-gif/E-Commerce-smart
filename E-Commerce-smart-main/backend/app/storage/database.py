from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.categories import normalize_category
from app.core.database import SessionLocal
from app.scrapers.base_scraper import ScrapedProduct
from app.services.price_service import get_or_create_seller, record_price_snapshot
from app.services.product_service import upsert_product
from app.services.review_service import add_review_if_new

logger = logging.getLogger("smart_ecommerce.storage.database")


def persist_scraped_products_to_db(
    products: List[ScrapedProduct],
    *,
    source: str,
    db: Optional[Session] = None,
) -> Dict[str, int]:
    """
    Enregistre les produits et prix réellement scrapés dans PostgreSQL / Neon
    lorsqu'une connexion SQL est configurée, sans jamais effacer les observations existantes.
    """
    if not products:
        return {"persisted_products": 0, "price_changes": 0, "reviews_added": 0}

    own_session = db is None
    session = db or SessionLocal()
    persisted = 0
    price_changes = 0
    reviews_added = 0

    try:
        for item in products:
            prod = upsert_product(
                db=session,
                name=item.name,
                brand=item.brand or "Non spécifiée",
                model_ref=item.model_ref,
                category=normalize_category(item.category),
                description=item.description,
                image_url=item.image_url,
                source=source,
                source_url=item.source_url,
            )
            seller = get_or_create_seller(
                db=session,
                name=item.seller_name,
                platform=item.platform,
                website_url=item.website_url,
            )
            _, created = record_price_snapshot(
                db=session,
                product_id=prod.id,
                seller_id=seller.id,
                price=item.price,
                currency=item.currency,
                availability=item.availability,
                collected_at=item.collected_at or datetime.now(timezone.utc),
                source=source,
                source_url=item.source_url,
                verification_status=item.verification_status,
            )
            if created:
                price_changes += 1

            for rev in item.reviews:
                _, rev_created = add_review_if_new(
                    db=session,
                    product_id=prod.id,
                    seller_id=seller.id,
                    rating=rev.rating,
                    review_text=rev.review_text,
                    review_date=rev.review_date,
                    author=rev.author,
                    source=source,
                    source_url=rev.source_url or item.source_url,
                    verification_status=rev.verification_status,
                    collected_at=item.collected_at,
                )
                if rev_created:
                    reviews_added += 1

            persisted += 1

        session.commit()
        return {
            "persisted_products": persisted,
            "price_changes": price_changes,
            "reviews_added": reviews_added,
        }
    except Exception as exc:
        session.rollback()
        logger.warning("Échec persistance PostgreSQL (%s) : %s", source, exc)
        raise
    finally:
        if own_session:
            session.close()
