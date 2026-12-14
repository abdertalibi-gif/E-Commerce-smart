from __future__ import annotations

import math
import re
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.categories import normalize_category
from app.models.category import Category
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review
from app.models.seller import Seller
from app.schemas import PaginatedResponse, ProductCreate, ProductDetailOut, ProductOut, PriceOfferOut


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "categorie"


def get_or_create_category(db: Session, name: str) -> Category:
    existing = db.execute(select(Category).where(Category.name == name)).scalar_one_or_none()
    if existing:
        return existing
    cat = Category(name=name, slug=_slugify(name))
    db.add(cat)
    db.flush()
    return cat


def create_product(db: Session, payload: ProductCreate) -> Product:
    existing = db.execute(
        select(Product).where(Product.model_ref == payload.model_ref)
    ).scalar_one_or_none()
    if existing:
        raise ValueError(f"Un produit avec la référence '{payload.model_ref}' existe déjà.")

    cat = get_or_create_category(db, payload.category)
    product = Product(
        name=payload.name.strip(),
        brand=payload.brand.strip(),
        model_ref=payload.model_ref.strip(),
        category=payload.category.strip(),
        category_id=cat.id,
        description=payload.description,
        image_url=payload.image_url,
        source="manual",
        source_url=payload.source_url,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


def upsert_product(
    db: Session,
    name: str,
    brand: str,
    model_ref: str,
    category: str,
    description: Optional[str] = None,
    image_url: Optional[str] = None,
    source: str = "manual",
    source_url: Optional[str] = None,
) -> Product:
    # Identité stable en priorité : une même ressource d'une même source ne doit
    # plus créer un nouveau produit lorsque le model_ref dérivé du HTML change.
    from app.services import identity_service

    external_id = model_ref.split("-", 1)[-1] if "-" in model_ref else None
    product = identity_service.find_product_by_identity(db, source, source_url, external_id)
    if product is None:
        product = db.execute(
            select(Product).where(Product.model_ref == model_ref)
        ).scalar_one_or_none()
    if product:
        was_manual = product.source == "manual"
        if description and not product.description:
            product.description = description
        if image_url and not product.image_url:
            product.image_url = image_url
        if source and source != "manual" and was_manual:
            product.source = source
        if source_url and (not product.source_url or was_manual):
            product.source_url = source_url
        db.flush()
        identity_service.register_identity(db, product.id, source, source_url, external_id)
        return product

    cat = get_or_create_category(db, category)
    product = Product(
        name=name,
        brand=brand,
        model_ref=model_ref,
        category=category,
        category_id=cat.id,
        description=description,
        image_url=image_url,
        source=source or "manual",
        source_url=source_url,
    )
    db.add(product)
    db.flush()
    identity_service.register_identity(db, product.id, source, source_url, external_id)
    return product


def _build_products_out_bulk(db: Session, products: list[Product]) -> list[ProductOut]:
    if not products:
        return []
    product_ids = [p.id for p in products]

    price_rows = db.execute(
        select(PriceHistory, Seller)
        .join(Seller, Seller.id == PriceHistory.seller_id)
        .where(
            PriceHistory.product_id.in_(product_ids),
            PriceHistory.verification_status == "verified",
            PriceHistory.price > 0,
        )
        .order_by(PriceHistory.collected_at.desc(), PriceHistory.id.desc())
    ).all()
    prices_by_pid: dict[int, list[tuple[PriceHistory, Seller]]] = {}
    for ph, sel in price_rows:
        prices_by_pid.setdefault(ph.product_id, []).append((ph, sel))

    rev_rows = db.execute(
        select(Review.product_id, func.avg(Review.rating), func.count(Review.id))
        .where(
            Review.product_id.in_(product_ids),
            Review.verification_status == "verified",
        )
        .group_by(Review.product_id)
    ).all()
    review_stats_by_pid: dict[int, tuple[Optional[float], int]] = {
        pid: (round(float(avg_r), 2) if avg_r is not None else None, int(cnt or 0))
        for pid, avg_r, cnt in rev_rows
    }

    output: list[ProductOut] = []
    for prod in products:
        latest_prices = prices_by_pid.get(prod.id, [])
        latest_price = None
        previous_price = None
        currency = None
        platform = None
        seller_name = None
        availability = "unverified"
        source = prod.source or "manual"
        source_url = prod.source_url
        verification_status = "unverified"
        last_collected_at = None

        if latest_prices:
            p0, s0 = latest_prices[0]
            latest_price = float(p0.price)
            currency = p0.currency.upper() if p0.currency else None
            platform = s0.platform
            seller_name = s0.name
            availability = p0.availability
            source = p0.source or prod.source or "manual"
            source_url = p0.source_url or prod.source_url
            verification_status = p0.verification_status or "unverified"
            last_collected_at = p0.collected_at
            for p_prev, _ in latest_prices[1:]:
                if p_prev.seller_id == p0.seller_id and (p_prev.currency or "").upper() == (currency or ""):
                    previous_price = float(p_prev.price)
                    break

        avg_rating, review_count = review_stats_by_pid.get(prod.id, (None, 0))
        output.append(
            ProductOut(
                id=prod.id,
                name=prod.name,
                brand=prod.brand,
                model_ref=prod.model_ref,
                category=normalize_category(prod.category),
                description=prod.description,
                image_url=prod.image_url,
                source=source,
                source_url=source_url,
                created_at=prod.created_at,
                latest_price=latest_price,
                previous_price=previous_price,
                currency=currency,
                platform=platform,
                seller_name=seller_name,
                availability=availability,
                verification_status=verification_status,
                avg_rating=avg_rating,
                review_count=review_count,
                last_collected_at=last_collected_at,
            )
        )
    return output


def _build_product_out(db: Session, prod: Product) -> ProductOut:
    return _build_products_out_bulk(db, [prod])[0]


def list_products(
    db: Session,
    search: Optional[str] = None,
    category: Optional[str] = None,
    platform: Optional[str] = None,
    brand: Optional[str] = None,
    currency: Optional[str] = None,
    sort_by: str = "created_at_desc",
    page: int = 1,
    page_size: int = 12,
) -> PaginatedResponse[ProductOut]:
    stmt = select(Product)

    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(pattern),
                Product.brand.ilike(pattern),
                Product.model_ref.ilike(pattern),
            )
        )
    if category:
        stmt = stmt.where(Product.category == category)
    if brand:
        stmt = stmt.where(Product.brand == brand)
    if platform:
        sub = (
            select(PriceHistory.product_id)
            .join(Seller, Seller.id == PriceHistory.seller_id)
            .where(
                Seller.platform == platform,
                PriceHistory.verification_status == "verified",
                PriceHistory.price > 0,
            )
        )
        stmt = stmt.where(Product.id.in_(sub))
    if currency:
        curr_code = currency.strip().upper()
        sub_curr = select(PriceHistory.product_id).where(
            PriceHistory.currency == curr_code,
            PriceHistory.verification_status == "verified",
            PriceHistory.price > 0,
        )
        stmt = stmt.where(Product.id.in_(sub_curr))

    if sort_by == "created_at_desc":
        total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one() or 0)
        total_pages = max(1, math.ceil(total / page_size))
        offset = (page - 1) * page_size
        paged_products = (
            db.execute(stmt.order_by(Product.id.desc()).offset(offset).limit(page_size))
            .scalars()
            .all()
        )
        items = _build_products_out_bulk(db, list(paged_products))
        return PaginatedResponse[ProductOut](
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    all_products = db.execute(stmt.order_by(Product.id.desc())).scalars().all()
    enriched = _build_products_out_bulk(db, list(all_products))

    if sort_by == "price_asc":
        # Isoler les devises lors du tri pour éviter d'intercaler MAD, EUR et GBP numériquement
        enriched.sort(
            key=lambda x: (
                x.latest_price is None,
                x.currency or "ZZZ",
                x.latest_price or 0.0,
            )
        )
    elif sort_by == "price_desc":
        enriched.sort(
            key=lambda x: (
                x.latest_price is None,
                x.currency or "ZZZ",
                -(x.latest_price or 0.0),
            )
        )
    elif sort_by == "rating_desc":
        enriched.sort(key=lambda x: (x.avg_rating is None, -(x.avg_rating or 0.0)))

    total = len(enriched)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size
    items = enriched[offset : offset + page_size]

    return PaginatedResponse[ProductOut](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_product_detail(db: Session, product_id: int) -> Optional[ProductDetailOut]:
    prod = db.get(Product, product_id)
    if not prod:
        return None

    base = _build_product_out(db, prod)
    rows = db.execute(
        select(PriceHistory, Seller)
        .join(Seller, Seller.id == PriceHistory.seller_id)
        .where(
            PriceHistory.product_id == prod.id,
            PriceHistory.verification_status == "verified",
        )
        .order_by(PriceHistory.collected_at.desc(), PriceHistory.id.desc())
    ).all()

    by_seller: dict[int, list[tuple[PriceHistory, Seller]]] = {}
    for price_row, seller_row in rows:
        by_seller.setdefault(seller_row.id, []).append((price_row, seller_row))

    offers: list[PriceOfferOut] = []
    for seller_rows in by_seller.values():
        latest_p, seller_obj = seller_rows[0]
        prev_p = None
        for p_hist, _ in seller_rows[1:]:
            if p_hist.currency == latest_p.currency:
                prev_p = float(p_hist.price)
                break
        cur_p = float(latest_p.price)
        var_pct = (
            round(((cur_p - prev_p) / prev_p) * 100, 2)
            if prev_p and prev_p > 0
            else None
        )
        offers.append(
            PriceOfferOut(
                id=latest_p.id,
                seller_id=seller_obj.id,
                seller_name=seller_obj.name,
                platform=seller_obj.platform,
                price=cur_p,
                previous_price=prev_p,
                variation_pct=var_pct,
                currency=latest_p.currency,
                availability=latest_p.availability,
                source=latest_p.source or prod.source or "manual",
                source_url=latest_p.source_url or prod.source_url,
                verification_status=latest_p.verification_status or "verified",
                collected_at=latest_p.collected_at,
            )
        )

    return ProductDetailOut(**base.model_dump(), offers=offers)
