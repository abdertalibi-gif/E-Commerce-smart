from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.seller import Seller
from app.schemas import PriceHistoryPointOut, PriceHistoryResponse


def get_or_create_seller(
    db: Session, name: str, platform: str, website_url: str
) -> Seller:
    existing = db.execute(
        select(Seller).where(Seller.name == name, Seller.platform == platform)
    ).scalar_one_or_none()
    if existing:
        return existing
    seller = Seller(name=name, platform=platform, website_url=website_url)
    db.add(seller)
    db.flush()
    return seller


def record_price_snapshot(
    db: Session,
    product_id: int,
    seller_id: int,
    price: float,
    currency: str = "MAD",
    availability: str = "in_stock",
    collected_at: Optional[datetime] = None,
    skip_if_unchanged: bool = True,
    source: str = "manual",
    source_url: Optional[str] = None,
    verification_status: str = "verified",
) -> tuple[PriceHistory, bool]:
    """
    Enregistre un relevé de prix horodaté et vérifié tout en conservant l'historique existant.
    Valide prix (> 0), devise ISO à 3 lettres et cohérence temporelle avant persistance.
    Retourne `(PriceHistory, created: bool)`.
    """
    if price is None or float(price) <= 0:
        raise ValueError("Le prix doit être strictement supérieur à 0.")

    curr = (currency or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", curr):
        raise ValueError(f"Devise invalide '{currency}'. Code ISO 3 lettres requis (ex: MAD, GBP, EUR).")

    now = datetime.now(timezone.utc)
    ts = collected_at or now
    ts_utc = ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)
    if ts_utc > now + timedelta(minutes=5):
        raise ValueError("La date de collecte ne peut pas être dans le futur.")

    verif_status = (verification_status or "verified").strip().lower()
    last_entry = db.execute(
        select(PriceHistory)
        .where(
            PriceHistory.product_id == product_id,
            PriceHistory.seller_id == seller_id,
            PriceHistory.verification_status == verif_status,
        )
        .order_by(PriceHistory.collected_at.desc(), PriceHistory.id.desc())
        .limit(1)
    ).scalar_one_or_none()

    if (
        skip_if_unchanged
        and last_entry is not None
        and round(float(last_entry.price), 2) == round(float(price), 2)
        and last_entry.currency == curr
        and last_entry.availability == availability
    ):
        return last_entry, False

    entry = PriceHistory(
        product_id=product_id,
        seller_id=seller_id,
        price=round(float(price), 2),
        currency=curr,
        availability=availability,
        source=source or "manual",
        source_url=source_url,
        verification_status=verification_status or "verified",
        collected_at=ts_utc,
    )
    db.add(entry)
    db.flush()
    return entry, True


def get_price_history_for_product(
    db: Session, product_id: int, seller_id: Optional[int] = None
) -> Optional[PriceHistoryResponse]:
    product = db.get(Product, product_id)
    if not product:
        return None

    stmt = (
        select(PriceHistory, Seller)
        .join(Seller, Seller.id == PriceHistory.seller_id)
        .where(
            PriceHistory.product_id == product_id,
            PriceHistory.verification_status == "verified",
        )
    )
    if seller_id is not None:
        stmt = stmt.where(PriceHistory.seller_id == seller_id)

    rows = db.execute(
        stmt.order_by(PriceHistory.collected_at.asc(), PriceHistory.id.asc())
    ).all()

    last_price_by_seller_currency: dict[tuple[int, str], float] = {}
    points: list[PriceHistoryPointOut] = []

    for price_row, seller_row in rows:
        current_val = float(price_row.price)
        curr_key = (seller_row.id, price_row.currency)
        prev_val = last_price_by_seller_currency.get(curr_key)
        var_amount = round(current_val - prev_val, 2) if prev_val is not None else None
        var_pct = (
            round(((current_val - prev_val) / prev_val) * 100, 2)
            if prev_val is not None and prev_val > 0
            else None
        )
        last_price_by_seller_currency[curr_key] = current_val

        points.append(
            PriceHistoryPointOut(
                id=price_row.id,
                product_id=price_row.product_id,
                seller_id=seller_row.id,
                seller_name=seller_row.name,
                platform=seller_row.platform,
                price=current_val,
                currency=price_row.currency,
                availability=price_row.availability,
                source=price_row.source or product.source or "manual",
                source_url=price_row.source_url or product.source_url,
                verification_status=price_row.verification_status or "verified",
                collected_at=price_row.collected_at,
                variation_amount=var_amount,
                variation_pct=var_pct,
            )
        )

    return PriceHistoryResponse(
        product_id=product.id,
        product_name=product.name,
        model_ref=product.model_ref,
        total_points=len(points),
        history=points,
    )
