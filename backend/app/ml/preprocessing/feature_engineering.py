from __future__ import annotations

from typing import Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review


def build_product_feature_matrix(
    db: Session,
    target_currency: Optional[str] = None,
) -> Tuple[pd.DataFrame, Dict[str, object]]:
    """
    Construit la matrice de variables par produit à partir des données réelles uniquement.
    - Ne compare jamais des devises différentes : filtre sur la devise cible ou majoritaire.
    - N'invente jamais un prix factice (exclut les produits sans relevé de prix valide).
    """
    products = db.query(Product).all()
    prices = (
        db.query(PriceHistory)
        .filter(PriceHistory.verification_status == "verified")
        .order_by(PriceHistory.collected_at.asc(), PriceHistory.id.asc())
        .all()
    )
    reviews = db.query(Review).filter(Review.verification_status == "verified").all()

    if not products or not prices:
        return pd.DataFrame(), {
            "reason": "no_products_or_prices",
            "total_products": len(products),
            "total_prices": len(prices),
        }

    # Détermine la devise majoritaire sans jamais inventer 'MAD' par défaut
    curr_counts: Dict[str, int] = {}
    for ph in prices:
        c = (ph.currency or "").upper().strip()
        if c:
            curr_counts[c] = curr_counts.get(c, 0) + 1
    if not curr_counts:
        return pd.DataFrame(), {
            "reason": "missing_currencies",
            "total_products": len(products),
            "total_prices": len(prices),
        }
    dominant_currency = target_currency.upper().strip() if target_currency else max(curr_counts, key=curr_counts.get)

    rows: List[Dict[str, object]] = []
    excluded_no_price = 0
    excluded_missing_rating = 0

    for p in products:
        valid_prices = [
            float(ph.price)
            for ph in prices
            if ph.product_id == p.id and (ph.currency or "").upper().strip() == dominant_currency and float(ph.price) > 0
        ]
        if not valid_prices:
            excluded_no_price += 1
            continue

        prod_reviews = [r for r in reviews if r.product_id == p.id]
        avg_rating = float(np.mean([r.rating for r in prod_reviews])) if prod_reviews else np.nan
        if np.isnan(avg_rating):
            excluded_missing_rating += 1

        avg_price = float(np.mean(valid_prices))
        price_spread = float(np.max(valid_prices) - np.min(valid_prices)) if len(valid_prices) > 1 else 0.0
        latest_price = float(valid_prices[-1])

        in_stock_count = sum(
            1
            for ph in prices
            if ph.product_id == p.id
            and (ph.currency or "").upper().strip() == dominant_currency
            and ph.availability == "in_stock"
        )
        availability_ratio = float(in_stock_count / len(valid_prices))

        rows.append(
            {
                "product_id": p.id,
                "name": p.name,
                "category": p.category,
                "currency": dominant_currency,
                "avg_price": avg_price,
                "latest_price": latest_price,
                "price_spread": price_spread,
                "price_observations": len(valid_prices),
                "avg_rating": avg_rating,
                "review_count": len(prod_reviews),
                "availability_ratio": availability_ratio,
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        return df, {
            "currency": dominant_currency,
            "excluded_no_price": excluded_no_price,
            "usable_products": 0,
        }

    # Imputation transparente de la note manquante uniquement s'il existe d'autres notes réelles
    # Sinon, on ne conserve que les variables fiables (sans inventer une note = 4.0)
    has_any_rating = bool(df["avg_rating"].notna().any())
    if has_any_rating:
        median_rating = float(df["avg_rating"].median())
        df["avg_rating_imputed"] = df["avg_rating"].fillna(median_rating)
    else:
        median_rating = None
        df["avg_rating_imputed"] = 0.0

    # Indice relatif à la moyenne de la catégorie (dans la même devise)
    cat_means = df.groupby("category")["avg_price"].transform("mean")
    df["price_vs_category_ratio"] = df["avg_price"] / cat_means.replace(0, np.nan)
    df["price_vs_category_ratio"] = df["price_vs_category_ratio"].fillna(1.0)

    metadata = {
        "currency": dominant_currency,
        "currencies_present": curr_counts,
        "total_products_in_db": len(products),
        "usable_products": len(df),
        "excluded_no_price": excluded_no_price,
        "products_without_reviews": excluded_missing_rating,
        "has_any_rating": has_any_rating,
        "rating_median_imputation": median_rating,
    }
    return df, metadata
