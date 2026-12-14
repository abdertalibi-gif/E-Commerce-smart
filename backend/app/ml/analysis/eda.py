from __future__ import annotations

import os
from typing import Any, Dict, List
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from sqlalchemy.orm import Session

from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review
from app.models.seller import Seller
from app.ml.analysis.data_quality import assess_data_quality


def run_eda_analysis(db: Session, generate_charts: bool = False, charts_dir: str | None = None) -> Dict[str, Any]:
    """
    Analyse exploratoire complète (EDA) sans jamais mélanger des devises différentes.
    """
    products = db.query(Product).all()
    prices = db.query(PriceHistory).filter(PriceHistory.verification_status == "verified").all()
    reviews = db.query(Review).filter(Review.verification_status == "verified").all()
    sellers = {s.id: s for s in db.query(Seller).all()}
    prod_map = {p.id: p for p in products}

    quality = assess_data_quality(db)

    df_prod = pd.DataFrame(
        [
            {
                "id": p.id,
                "name": p.name,
                "brand": p.brand,
                "category": p.category,
                "model_ref": p.model_ref,
            }
            for p in products
        ]
    )

    df_price = pd.DataFrame(
        [
            {
                "product_id": ph.product_id,
                "category": prod_map[ph.product_id].category if ph.product_id in prod_map else "Inconnue",
                "seller_name": sellers[ph.seller_id].name if ph.seller_id in sellers else f"Seller #{ph.seller_id}",
                "platform": sellers[ph.seller_id].platform if ph.seller_id in sellers else "Inconnue",
                "price": float(ph.price),
                "currency": ph.currency.upper().strip(),
                "availability": ph.availability,
                "collected_at": ph.collected_at,
            }
            for ph in prices
            if ph.price is not None and float(ph.price) > 0 and ph.currency and ph.currency.strip()
        ]
    )

    df_review = pd.DataFrame(
        [
            {
                "product_id": r.product_id,
                "rating": r.rating,
                "review_length": len(r.review_text or ""),
            }
            for r in reviews
        ]
    )

    # Statistiques de prix STRICTEMENT groupées par devise
    price_by_currency: Dict[str, Dict[str, float]] = {}
    price_by_platform_currency: List[Dict[str, Any]] = []
    price_by_category_currency: List[Dict[str, Any]] = []
    temporal_variations: Dict[str, Any] = {"products_with_changes": 0, "avg_abs_variation_pct": None}

    if not df_price.empty:
        for curr, grp in df_price.groupby("currency"):
            price_by_currency[str(curr)] = {
                "count": int(len(grp)),
                "mean": round(float(grp["price"].mean()), 2),
                "median": round(float(grp["price"].median()), 2),
                "min": round(float(grp["price"].min()), 2),
                "max": round(float(grp["price"].max()), 2),
                "std": round(float(grp["price"].std()), 2) if len(grp) > 1 else 0.0,
            }

        for (plat, curr), grp in df_price.groupby(["platform", "currency"]):
            price_by_platform_currency.append(
                {
                    "platform": str(plat),
                    "currency": str(curr),
                    "count": int(len(grp)),
                    "mean_price": round(float(grp["price"].mean()), 2),
                    "median_price": round(float(grp["price"].median()), 2),
                }
            )

        for (cat, curr), grp in df_price.groupby(["category", "currency"]):
            price_by_category_currency.append(
                {
                    "category": str(cat),
                    "currency": str(curr),
                    "count": int(len(grp)),
                    "mean_price": round(float(grp["price"].mean()), 2),
                    "min_price": round(float(grp["price"].min()), 2),
                    "max_price": round(float(grp["price"].max()), 2),
                }
            )

        # Variation temporelle par (product_id, currency)
        df_sorted = df_price.sort_values("collected_at")
        abs_pct_changes = []
        changed_prods = 0
        for (_, _), grp in df_sorted.groupby(["product_id", "currency"]):
            if len(grp) >= 2:
                first_p = float(grp["price"].iloc[0])
                last_p = float(grp["price"].iloc[-1])
                if first_p > 0 and last_p != first_p:
                    changed_prods += 1
                    abs_pct_changes.append(abs((last_p - first_p) / first_p) * 100.0)
        temporal_variations = {
            "products_with_changes": changed_prods,
            "avg_abs_variation_pct": round(float(sum(abs_pct_changes) / len(abs_pct_changes)), 2)
            if abs_pct_changes
            else None,
        }

    # Compatibilité rétro avec le champ price_summary (uniquement sur la devise majoritaire, identifiée)
    dominant_summary: Dict[str, Any] = {}
    if price_by_currency:
        dom_curr = max(price_by_currency.keys(), key=lambda c: price_by_currency[c]["count"])
        dominant_summary = {"currency": dom_curr, **price_by_currency[dom_curr]}

    generated_charts: List[str] = []
    if generate_charts and not df_price.empty:
        out_dir = charts_dir or os.path.abspath(os.path.join(os.path.dirname(__file__), "../artifacts/eda"))
        os.makedirs(out_dir, exist_ok=True)
        dom_curr = dominant_summary["currency"]
        sub_df = df_price[df_price["currency"] == dom_curr]

        if not sub_df.empty:
            fig, ax = plt.subplots(figsize=(7, 4))
            sns.histplot(sub_df["price"], kde=len(sub_df) > 2, ax=ax, color="#6366F1")
            ax.set_title(f"Distribution des prix ({dom_curr})")
            ax.set_xlabel(f"Prix ({dom_curr})")
            chart_path = os.path.join(out_dir, "price_distribution.png")
            fig.tight_layout()
            fig.savefig(chart_path, dpi=120)
            plt.close(fig)
            generated_charts.append(chart_path)

    return {
        "total_products": len(df_prod),
        "total_price_records": len(df_price),
        "total_reviews": len(df_review),
        "total_sellers": len(sellers),
        "categories": df_prod["category"].value_counts().to_dict() if not df_prod.empty else {},
        "brands": df_prod["brand"].value_counts().head(10).to_dict() if not df_prod.empty else {},
        "availability_distribution": df_price["availability"].value_counts().to_dict() if not df_price.empty else {},
        "price_summary": dominant_summary,
        "price_by_currency": price_by_currency,
        "price_by_platform": price_by_platform_currency,
        "price_by_category": price_by_category_currency,
        "temporal_variations": temporal_variations,
        "review_rating_distribution": (
            {str(k): int(v) for k, v in df_review["rating"].value_counts().sort_index().items()}
            if not df_review.empty
            else {}
        ),
        "data_quality": quality,
        "generated_charts": generated_charts,
    }
