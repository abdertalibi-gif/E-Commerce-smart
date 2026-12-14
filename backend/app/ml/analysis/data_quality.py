from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict
import pandas as pd
from sqlalchemy.orm import Session

from app.core.urls import sanitize_public_url
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review
from app.models.seller import Seller
from app.ml.preprocessing.data_cleaning import (
    clean_prices_dataframe,
    clean_products_dataframe,
    clean_reviews_dataframe,
)
from app.ml.preprocessing.text_preprocessing import summarize_languages
from app.ml.sentiment.sentiment_training import MIN_REVIEWS_FOR_TRAINING

STALE_DAYS_BY_SOURCE = {
    "jumia": 7,
    "ultrapc": 7,
    "authorized_catalog": 14,
    "amazon": 7,
}


def _to_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def assess_data_quality(db: Session) -> Dict[str, object]:
    """Audit complet et explicable de qualité des données réelles en base SQL."""
    now_utc = datetime.now(timezone.utc)
    products = db.query(Product).all()
    all_prices = db.query(PriceHistory).all()
    all_reviews = db.query(Review).all()
    prices = [
        ph for ph in all_prices if (ph.verification_status or "").strip().lower() == "verified"
    ]
    reviews = [
        r for r in all_reviews if (r.verification_status or "").strip().lower() == "verified"
    ]
    unverified_prices_count = len(all_prices) - len(prices)
    unverified_reviews_count = len(all_reviews) - len(reviews)
    sellers = db.query(Seller).all()

    df_prod = pd.DataFrame(
        [
            {
                "id": p.id,
                "name": p.name,
                "brand": p.brand,
                "model_ref": p.model_ref,
                "category": p.category,
                "description": p.description,
            }
            for p in products
        ]
    )
    df_price = pd.DataFrame(
        [
            {
                "id": ph.id,
                "product_id": ph.product_id,
                "seller_id": ph.seller_id,
                "price": float(ph.price) if ph.price is not None else None,
                "currency": ph.currency,
                "availability": ph.availability,
                "collected_at": ph.collected_at,
            }
            for ph in prices
        ]
    )
    df_rev = pd.DataFrame(
        [
            {
                "id": r.id,
                "product_id": r.product_id,
                "rating": r.rating,
                "review_text": r.review_text,
            }
            for r in reviews
        ]
    )

    _, prod_issues = clean_products_dataframe(df_prod)
    cleaned_prices, price_issues = clean_prices_dataframe(df_price)
    cleaned_reviews, review_issues = clean_reviews_dataframe(df_rev)

    # Doublons sémantiques sur les noms normalisés + URLs manquantes + observations expirées (STALE)
    duplicate_product_names = 0
    if products:
        norm_names = [ " ".join(p.name.lower().split()) for p in products if p.name ]
        duplicate_product_names = len(norm_names) - len(set(norm_names))

    # Login/checkout pages are not traceable provenance: count them as missing.
    missing_product_urls = sum(
        1 for p in products if sanitize_public_url(p.source_url) is None
    )
    missing_price_urls = sum(
        1 for ph in all_prices if sanitize_public_url(ph.source_url) is None
    )

    stale_observations = 0
    for ph in prices:
        if ph.collected_at is None:
            continue
        max_age_days = STALE_DAYS_BY_SOURCE.get((ph.source or "").lower(), 7)
        if _to_utc(ph.collected_at) < now_utc - timedelta(days=max_age_days):
            stale_observations += 1

    currencies = (
        cleaned_prices["currency"].value_counts().to_dict() if not cleaned_prices.empty else {}
    )
    multi_currency_detected = len(currencies) > 1

    # Séries éligibles : >= 6 relevés pour un même (product_id, seller_id, currency)
    forecast_eligible = 0
    if not cleaned_prices.empty:
        counts_per_series = cleaned_prices.groupby(["product_id", "seller_id", "currency"]).size()
        forecast_eligible = int((counts_per_series >= 6).sum())

    languages = summarize_languages(cleaned_reviews["review_text"].tolist()) if not cleaned_reviews.empty else {}

    # Score explicable de qualité (0-100) basé sur complétude URL, validité prix, fraîcheur et déduplication
    total_prods = max(1, len(products))
    total_pr = max(1, len(all_prices))
    url_score = (1.0 - (missing_product_urls / total_prods)) * 25.0 if products else 0.0
    validity_score = (
        (1.0 - ((price_issues["invalid_prices"] + unverified_prices_count) / total_pr)) * 30.0
        if all_prices
        else 0.0
    )
    freshness_score = (
        (1.0 - (stale_observations / max(1, len(prices)))) * 25.0 if prices else 0.0
    )
    uniqueness_score = (1.0 - (duplicate_product_names / total_prods)) * 20.0 if products else 0.0
    quality_score = round(max(0.0, min(100.0, url_score + validity_score + freshness_score + uniqueness_score)), 1)

    status_breakdown = {
        "VERIFIED": len(prices) - stale_observations,
        "STALE": stale_observations,
        "UNVERIFIED": unverified_prices_count,
        "REJECTED": price_issues["invalid_prices"],
    }

    warnings = []
    if len(products) == 0:
        warnings.append("Aucun produit en base de données.")
    if len(prices) == 0:
        warnings.append("Aucun relevé de prix en base de données.")
    if duplicate_product_names > 0:
        warnings.append(
            f"{duplicate_product_names} doublon(s) potentiel(s) détecté(s) sur le nom normalisé des produits."
        )
    if stale_observations > 0:
        warnings.append(
            f"{stale_observations} observation(s) dépassent le seuil de fraîcheur défini par source."
        )
    if len(cleaned_reviews) < MIN_REVIEWS_FOR_TRAINING:
        warnings.append(
            f"Corpus d'avis insuffisant ({len(cleaned_reviews)} avis valides < {MIN_REVIEWS_FOR_TRAINING} requis pour entraîner un modèle NLP pilote)."
        )
    if forecast_eligible == 0:
        warnings.append(
            "Aucun couple (produit, vendeur, devise) n'atteint 6 relevés chronologiques pour la prévision temporelle."
        )
    if multi_currency_detected:
        warnings.append(
            f"Plusieurs devises détectées ({list(currencies.keys())}) : séparation stricte par devise appliquée."
        )
    if languages.get("darija", 0) > 0 or languages.get("ar", 0) > 0:
        warnings.append(
            "Présence d'arabe/Darija : prédiction abstenue sur ces langues en l'absence de corpus dédié."
        )
    if unverified_prices_count > 0 or unverified_reviews_count > 0:
        warnings.append(
            f"Données non vérifiées exclues des analyses LIVE/ML : {unverified_prices_count} prix, {unverified_reviews_count} avis."
        )

    return {
        "quality_score": quality_score,
        "status_breakdown": status_breakdown,
        "freshness_rules_days": STALE_DAYS_BY_SOURCE,
        "counts": {
            "products": len(products),
            "sellers": len(sellers),
            "price_records": len(prices),
            "reviews": len(reviews),
            "valid_reviews": len(cleaned_reviews),
            "forecast_eligible_series": forecast_eligible,
            "unverified_prices": unverified_prices_count,
            "unverified_reviews": unverified_reviews_count,
            "stale_observations": stale_observations,
            "missing_product_urls": missing_product_urls,
            "missing_price_urls": missing_price_urls,
            "duplicate_product_names": duplicate_product_names,
        },
        "missing_product_names": prod_issues["missing_names"],
        "duplicate_skus": prod_issues["duplicate_model_refs"],
        "invalid_prices": price_issues["invalid_prices"],
        "missing_currency": price_issues["missing_currency"],
        "empty_review_texts": review_issues["empty_texts"],
        "invalid_ratings": review_issues["invalid_ratings"],
        "duplicate_reviews": review_issues["duplicate_reviews"],
        "currencies_present": currencies,
        "multi_currency_detected": multi_currency_detected,
        "review_languages": languages,
        "readiness": {
            "eda": len(products) > 0 and len(prices) > 0,
            "sentiment_training": len(cleaned_reviews) >= MIN_REVIEWS_FOR_TRAINING,
            "clustering": len(products) >= 4 and len(cleaned_prices) >= 4,
            "anomaly_detection": len(cleaned_prices) >= 5,
            "forecasting": forecast_eligible > 0,
        },
        "warnings": warnings,
    }
