from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review
from app.models.seller import Seller
from app.schemas import (
    ComparisonOfferOut,
    ComparisonResponse,
    CompetitorOut,
    MarketTrendsOut,
    OverviewStatisticsOut,
)


def _is_valid_observation(pr: PriceHistory, now_utc: Optional[datetime] = None) -> bool:
    if pr.price is None or float(pr.price) <= 0:
        return False
    curr = (pr.currency or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", curr):
        return False
    if pr.collected_at is None:
        return False
    ref_now = now_utc or datetime.now(timezone.utc)
    ts = (
        pr.collected_at.replace(tzinfo=timezone.utc)
        if pr.collected_at.tzinfo is None
        else pr.collected_at.astimezone(timezone.utc)
    )
    if ts > ref_now + timedelta(minutes=5):
        return False
    verif = (pr.verification_status or "").strip().lower()
    if verif != "verified":
        return False
    return True


def _pick_dominant_currency(counts: Dict[str, int]) -> Optional[str]:
    if not counts:
        return None
    max_count = max(counts.values())
    top = sorted([c for c, n in counts.items() if n == max_count])
    if "MAD" in top:
        return "MAD"
    return top[0]


def _build_comparison_from_rows(
    product: Product,
    rows: list[tuple[PriceHistory, Seller]],
    now_utc: datetime,
) -> ComparisonResponse:
    warnings: List[str] = []
    skipped_invalid = 0
    by_seller: dict[int, list[tuple[PriceHistory, Seller]]] = {}
    for pr, sel in rows:
        if not _is_valid_observation(pr, now_utc):
            skipped_invalid += 1
            continue
        by_seller.setdefault(sel.id, []).append((pr, sel))

    if skipped_invalid > 0:
        warnings.append(
            f"{skipped_invalid} relevé(s) invalide(s) (prix <= 0, devise ou date incohérente) exclu(s)."
        )

    all_offers: List[ComparisonOfferOut] = []
    for seller_rows in by_seller.values():
        latest, seller_obj = seller_rows[0]
        prev = None
        for p_hist, _ in seller_rows[1:]:
            if p_hist.currency == latest.currency:
                prev = float(p_hist.price)
                break
        all_offers.append(
            ComparisonOfferOut(
                platform=seller_obj.platform,
                seller_name=seller_obj.name,
                price=float(latest.price),
                previous_price=prev,
                currency=latest.currency.upper(),
                availability=latest.availability,
                source=latest.source or product.source or "manual",
                source_url=latest.source_url or product.source_url,
                verification_status=latest.verification_status or "verified",
                collected_at=latest.collected_at,
            )
        )

    if not all_offers:
        return ComparisonResponse(
            model_ref=product.model_ref,
            product_id=product.id,
            product_name=product.name,
            brand=product.brand,
            category=product.category,
            comparable=False,
            coherence_warnings=warnings or ["Aucune offre valide disponible pour ce produit."],
            offers=[],
        )

    curr_counts: Dict[str, int] = {}
    for o in all_offers:
        curr_counts[o.currency] = curr_counts.get(o.currency, 0) + 1

    primary_currency = _pick_dominant_currency(curr_counts)
    comparable = True
    offers = all_offers
    if len(curr_counts) > 1 and primary_currency:
        warnings.append(
            f"Devises hétérogènes détectées ({', '.join(sorted(curr_counts))}) : comparaison isolée sur {primary_currency}."
        )
        offers = [o for o in all_offers if o.currency == primary_currency]
        if len(offers) < 2:
            comparable = False

    offers.sort(key=lambda o: o.price)
    min_offer = offers[0]
    max_offer = offers[-1]
    spread_amount = round(max_offer.price - min_offer.price, 2)
    spread_pct = (
        round((spread_amount / min_offer.price) * 100, 2)
        if min_offer.price > 0
        else 0.0
    )
    last_collected = max(o.collected_at for o in offers)

    return ComparisonResponse(
        model_ref=product.model_ref,
        product_id=product.id,
        product_name=product.name,
        brand=product.brand,
        category=product.category,
        currency=primary_currency,
        comparable=comparable,
        coherence_warnings=warnings,
        offers=offers,
        min_price=min_offer.price,
        max_price=max_offer.price,
        spread_amount=spread_amount,
        spread_pct=spread_pct,
        cheapest_platform=min_offer.platform,
        last_collected_at=last_collected,
    )


def get_comparison_by_model_ref(
    db: Session, model_ref: str
) -> Optional[ComparisonResponse]:
    product = db.execute(
        select(Product).where(Product.model_ref == model_ref)
    ).scalar_one_or_none()
    if not product:
        return None

    rows = db.execute(
        select(PriceHistory, Seller)
        .join(Seller, Seller.id == PriceHistory.seller_id)
        .where(
            PriceHistory.product_id == product.id,
            PriceHistory.verification_status == "verified",
        )
        .order_by(PriceHistory.collected_at.desc(), PriceHistory.id.desc())
    ).all()

    return _build_comparison_from_rows(product, list(rows), datetime.now(timezone.utc))


def list_comparisons_bulk(
    db: Session,
    category: Optional[str] = None,
    search: Optional[str] = None,
) -> List[ComparisonResponse]:
    stmt = select(Product)
    if category:
        stmt = stmt.where(Product.category == category)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            Product.name.ilike(pattern) | Product.model_ref.ilike(pattern)
        )
    products = db.execute(stmt.order_by(Product.id.asc())).scalars().all()
    if not products:
        return []

    product_ids = [p.id for p in products]
    price_rows = db.execute(
        select(PriceHistory, Seller)
        .join(Seller, Seller.id == PriceHistory.seller_id)
        .where(
            PriceHistory.product_id.in_(product_ids),
            PriceHistory.verification_status == "verified",
        )
        .order_by(PriceHistory.collected_at.desc(), PriceHistory.id.desc())
    ).all()

    rows_by_pid: dict[int, list[tuple[PriceHistory, Seller]]] = {}
    for pr, sel in price_rows:
        rows_by_pid.setdefault(pr.product_id, []).append((pr, sel))

    now_utc = datetime.now(timezone.utc)
    comparisons: List[ComparisonResponse] = []
    for p in products:
        cmp_item = _build_comparison_from_rows(p, rows_by_pid.get(p.id, []), now_utc)
        if cmp_item.offers:
            comparisons.append(cmp_item)
    return comparisons


def list_competitors(db: Session) -> List[CompetitorOut]:
    sellers = db.execute(select(Seller).order_by(Seller.id.asc())).scalars().all()
    if not sellers:
        return []

    price_rows = db.execute(
        select(PriceHistory, Product)
        .join(Product, Product.id == PriceHistory.product_id)
        .order_by(PriceHistory.collected_at.desc(), PriceHistory.id.desc())
    ).all()

    now_utc = datetime.now(timezone.utc)
    # Dernier prix valide connu par (product_id, seller_id)
    latest_map: dict[tuple[int, int], tuple[PriceHistory, Product]] = {}
    for pr, prod in price_rows:
        if not _is_valid_observation(pr, now_utc):
            continue
        key = (pr.product_id, pr.seller_id)
        if key not in latest_map:
            latest_map[key] = (pr, prod)

    # Moyenne de marché strictement isolée par devise (aucun mélange MAD / GBP / EUR)
    market_prices_by_currency: Dict[str, List[float]] = {}
    for pr, _ in latest_map.values():
        curr = pr.currency.upper()
        market_prices_by_currency.setdefault(curr, []).append(float(pr.price))
    market_avg_by_currency: Dict[str, float] = {
        curr: float(np.mean(vals)) for curr, vals in market_prices_by_currency.items() if vals
    }

    reviews = (
        db.execute(select(Review).where(Review.verification_status == "verified"))
        .scalars()
        .all()
    )
    results: List[CompetitorOut] = []

    for sel in sellers:
        sel_items = [
            (pr, prod)
            for (pid, sid), (pr, prod) in latest_map.items()
            if sid == sel.id
        ]
        sel_curr_counts: Dict[str, int] = {}
        for pr, _ in sel_items:
            c = pr.currency.upper()
            sel_curr_counts[c] = sel_curr_counts.get(c, 0) + 1
        sel_curr = _pick_dominant_currency(sel_curr_counts)

        same_curr_items = [
            (pr, prod)
            for pr, prod in sel_items
            if sel_curr is not None and pr.currency.upper() == sel_curr
        ]
        sel_prices = [float(pr.price) for pr, _ in same_curr_items]
        avg_price = round(float(np.mean(sel_prices)), 2) if sel_prices else 0.0
        market_avg = market_avg_by_currency.get(sel_curr, 0.0) if sel_curr else 0.0
        price_index = (
            round((avg_price / market_avg) * 100, 1) if market_avg > 0 and avg_price > 0 else 100.0
        )

        in_stock_count = sum(1 for pr, _ in sel_items if pr.availability == "in_stock")
        stock_pct = (
            round((in_stock_count / len(sel_items)) * 100, 1) if sel_items else 0.0
        )

        sel_reviews = [r for r in reviews if r.seller_id == sel.id]
        avg_rating = (
            round(float(np.mean([r.rating for r in sel_reviews])), 2)
            if sel_reviews
            else None
        )
        categories = sorted({prod.category for _, prod in sel_items})[:3]

        results.append(
            CompetitorOut(
                seller_id=sel.id,
                seller_name=sel.name,
                platform=sel.platform,
                website_url=sel.website_url,
                products_tracked=len(sel_items),
                avg_price=avg_price,
                currency=sel_curr,
                price_index_vs_market=price_index,
                avg_rating=avg_rating,
                total_reviews=len(sel_reviews),
                top_categories=categories,
                stock_reliability_pct=stock_pct,
            )
        )

    return results


def get_overview_statistics(db: Session) -> OverviewStatisticsOut:
    products = db.execute(select(Product)).scalars().all()
    sellers = db.execute(select(Seller)).scalars().all()
    reviews = (
        db.execute(select(Review).where(Review.verification_status == "verified"))
        .scalars()
        .all()
    )
    prices = db.execute(
        select(PriceHistory, Seller)
        .join(Seller, Seller.id == PriceHistory.seller_id)
        .order_by(PriceHistory.collected_at.desc(), PriceHistory.id.desc())
    ).all()

    now_utc = datetime.now(timezone.utc)
    latest_by_pair: dict[tuple[int, int], tuple[PriceHistory, Seller]] = {}
    history_by_pair_curr: dict[tuple[int, int, str], list[float]] = {}
    valid_prices: list[tuple[PriceHistory, Seller]] = []
    for pr, sel in prices:
        if not _is_valid_observation(pr, now_utc):
            continue
        valid_prices.append((pr, sel))
        curr = pr.currency.upper()
        key = (pr.product_id, pr.seller_id)
        if key not in latest_by_pair:
            latest_by_pair[key] = (pr, sel)
        history_by_pair_curr.setdefault((pr.product_id, pr.seller_id, curr), []).append(float(pr.price))

    curr_groups: Dict[str, List[float]] = {}
    curr_products: Dict[str, set[int]] = {}
    for pr, _ in latest_by_pair.values():
        curr = pr.currency.upper()
        curr_groups.setdefault(curr, []).append(float(pr.price))
        curr_products.setdefault(curr, set()).add(pr.product_id)

    curr_counts = {c: len(vals) for c, vals in curr_groups.items()}
    primary_currency = _pick_dominant_currency(curr_counts)

    primary_vals = curr_groups.get(primary_currency, []) if primary_currency else []
    avg_price = round(float(np.mean(primary_vals)), 2) if primary_vals else None
    min_price = round(float(np.min(primary_vals)), 2) if primary_vals else None
    max_price = round(float(np.max(primary_vals)), 2) if primary_vals else None

    currency_breakdown = [
        {
            "currency": curr,
            "offers": len(vals),
            "products": len(curr_products[curr]),
            "avg_price": round(float(np.mean(vals)), 2),
            "min_price": round(float(np.min(vals)), 2),
            "max_price": round(float(np.max(vals)), 2),
        }
        for curr, vals in sorted(curr_groups.items())
    ]

    avg_rating = (
        round(float(np.mean([r.rating for r in reviews])), 2) if reviews else None
    )

    changes_detected = sum(
        1 for vals in history_by_pair_curr.values() if len(vals) >= 2 and vals[0] != vals[1]
    )

    last_updated = max((pr.collected_at for pr, _ in valid_prices), default=None)

    cat_df = pd.DataFrame([{"category": p.category} for p in products])
    cat_dist = (
        [
            {"name": str(cat), "value": int(cnt)}
            for cat, cnt in cat_df["category"].value_counts().items()
        ]
        if not cat_df.empty
        else []
    )

    plat_curr_map: dict[tuple[str, str], list[float]] = {}
    for pr, sel in latest_by_pair.values():
        plat_curr_map.setdefault((sel.platform, pr.currency.upper()), []).append(float(pr.price))
    platform_summary = [
        {
            "platform": plat,
            "currency": curr,
            "offers": len(vals),
            "avg_price": round(float(np.mean(vals)), 2),
        }
        for (plat, curr), vals in plat_curr_map.items()
    ]

    return OverviewStatisticsOut(
        total_products=len(products),
        primary_currency=primary_currency,
        avg_price=avg_price,
        min_price=min_price,
        max_price=max_price,
        avg_rating=avg_rating,
        total_reviews=len(reviews),
        competitors_monitored=len(sellers),
        price_changes_detected=changes_detected,
        last_updated_at=last_updated,
        category_distribution=cat_dist,
        platform_summary=platform_summary,
        currency_breakdown=currency_breakdown,
    )


def get_market_trends(db: Session) -> MarketTrendsOut:
    rows = db.execute(
        select(PriceHistory, Product)
        .join(Product, Product.id == PriceHistory.product_id)
        .order_by(PriceHistory.collected_at.asc())
    ).all()

    now_utc = datetime.now(timezone.utc)
    valid_rows = [(pr, prod) for pr, prod in rows if _is_valid_observation(pr, now_utc)]

    if not valid_rows:
        return MarketTrendsOut(
            primary_currency=None, series=[], category_variations=[], last_updated_at=None
        )

    curr_counts: Dict[str, int] = {}
    for pr, _ in valid_rows:
        c = pr.currency.upper()
        curr_counts[c] = curr_counts.get(c, 0) + 1
    primary_currency = _pick_dominant_currency(curr_counts)

    filtered_rows = [
        (pr, prod) for pr, prod in valid_rows if pr.currency.upper() == primary_currency
    ]

    df = pd.DataFrame(
        [
            {
                "date": pr.collected_at.strftime("%Y-%m-%d"),
                "category": prod.category,
                "product_id": prod.id,
                "seller_id": pr.seller_id,
                "price": float(pr.price),
                "collected_at": pr.collected_at,
            }
            for pr, prod in filtered_rows
        ]
    )

    grouped = df.groupby(["date", "category"])["price"].mean().unstack(fill_value=None)
    series = []
    for dt, row in grouped.iterrows():
        entry: dict = {"date": str(dt)}
        for cat, val in row.items():
            if pd.notna(val):
                entry[str(cat)] = round(float(val), 2)
        series.append(entry)

    # Calculer les variations uniquement pour un même produit & même vendeur (jamais entre produits distincts)
    variations = []
    for cat, cat_df in df.groupby("category"):
        product_deltas: List[float] = []
        for (_, _), prod_df in cat_df.groupby(["product_id", "seller_id"]):
            ordered = prod_df.sort_values("collected_at")["price"].tolist()
            if len(ordered) >= 2 and ordered[0] > 0:
                product_deltas.append(((ordered[-1] - ordered[0]) / ordered[0]) * 100.0)
        if product_deltas:
            variations.append(
                {
                    "category": str(cat),
                    "avg_delta_pct": round(float(np.mean(product_deltas)), 2),
                    "samples": int(len(product_deltas)),
                }
            )

    variations.sort(key=lambda x: abs(x["avg_delta_pct"]), reverse=True)
    last_updated = max(pr.collected_at for pr, _ in filtered_rows)

    return MarketTrendsOut(
        primary_currency=primary_currency,
        series=series,
        category_variations=variations,
        last_updated_at=last_updated,
    )
