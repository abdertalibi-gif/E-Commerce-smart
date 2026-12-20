from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.product import Product
from app.models.review import Review
from app.models.seller import Seller
from app.schemas import PaginatedResponse, ReviewOut


def add_review_if_new(
    db: Session,
    product_id: int,
    seller_id: int,
    rating: int,
    review_text: str,
    review_date: Optional[datetime] = None,
    author: Optional[str] = None,
    source: str = "manual",
    source_url: Optional[str] = None,
    verification_status: str = "verified",
    collected_at: Optional[datetime] = None,
) -> tuple[Review, bool]:
    if not (1 <= rating <= 5):
        raise ValueError("La note d'avis doit être comprise entre 1 et 5.")
    clean_text = review_text.strip()
    if not clean_text:
        raise ValueError("Le texte de l'avis ne peut pas être vide.")

    existing = db.execute(
        select(Review).where(
            Review.product_id == product_id,
            Review.seller_id == seller_id,
            Review.review_text == clean_text,
        )
    ).scalar_one_or_none()
    if existing:
        return existing, False

    now = datetime.now(timezone.utc)
    review = Review(
        product_id=product_id,
        seller_id=seller_id,
        rating=rating,
        review_text=clean_text,
        author=author.strip() if author else None,
        source=source or "manual",
        source_url=source_url,
        verification_status=verification_status or "verified",
        review_date=review_date or now,
        collected_at=collected_at or now,
    )
    db.add(review)
    db.flush()
    return review, True


def list_reviews(
    db: Session,
    search: Optional[str] = None,
    rating: Optional[int] = None,
    product_id: Optional[int] = None,
    platform: Optional[str] = None,
    page: int = 1,
    page_size: int = 10,
) -> PaginatedResponse[ReviewOut]:
    stmt = (
        select(Review, Product, Seller)
        .join(Product, Product.id == Review.product_id)
        .join(Seller, Seller.id == Review.seller_id)
        .where(Review.verification_status == "verified")
    )

    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            Review.review_text.ilike(pattern) | Product.name.ilike(pattern)
        )
    if rating is not None:
        stmt = stmt.where(Review.rating == rating)
    if product_id is not None:
        stmt = stmt.where(Review.product_id == product_id)
    if platform:
        stmt = stmt.where(Seller.platform == platform)

    rows = db.execute(stmt.order_by(Review.review_date.desc(), Review.id.desc())).all()
    total = len(rows)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size
    page_rows = rows[offset : offset + page_size]

    items = [
        ReviewOut(
            id=rev.id,
            product_id=prod.id,
            product_name=prod.name,
            seller_id=sel.id,
            seller_name=sel.name,
            platform=sel.platform,
            rating=rev.rating,
            review_text=rev.review_text,
            author=rev.author,
            source=rev.source or prod.source or "manual",
            source_url=rev.source_url or prod.source_url,
            verification_status=rev.verification_status or "verified",
            review_date=rev.review_date,
            collected_at=rev.collected_at,
        )
        for rev, prod, sel in page_rows
    ]

    return PaginatedResponse[ReviewOut](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )
