from __future__ import annotations

from typing import Dict
import pandas as pd
from sqlalchemy.orm import Session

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


def assess_data_quality(db: Session) -> Dict[str, object]:
    """Audit complet de qualité des données réelles présentes en base SQL."""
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

    currencies = (
        cleaned_prices["currency"].value_counts().to_dict() if not cleaned_prices.empty else {}
    )
    multi_currency_detected = len(currencies) > 1

    # Vérifier combien de produits ont suffisamment d'historique pour la prévision (>= 6 points)
    forecast_eligible = 0
    if not cleaned_prices.empty:
        counts_per_prod = cleaned_prices.groupby(["product_id", "currency"]).size()
        forecast_eligible = int((counts_per_prod >= 6).sum())

    languages = summarize_languages(cleaned_reviews["review_text"].tolist()) if not cleaned_reviews.empty else {}

    warnings = []
    if len(products) == 0:
        warnings.append("Aucun produit en base de données.")
    if len(prices) == 0:
        warnings.append("Aucun relevé de prix en base de données.")
    if len(cleaned_reviews) < 15:
        warnings.append(
            f"Corpus d'avis insuffisant ({len(cleaned_reviews)} avis valides < 15 requis pour entraîner un modèle NLP supervisé)."
        )
    if forecast_eligible == 0:
        warnings.append(
            "Aucun produit n'atteint le seuil minimal de 6 relevés chronologiques pour la prévision temporelle."
        )
    if multi_currency_detected:
        warnings.append(
            f"Plusieurs devises détectées ({list(currencies.keys())}) : séparation stricte par devise appliquée."
        )
    if languages.get("darija", 0) > 0 or languages.get("ar", 0) > 0:
        warnings.append(
            "Présence d'arabe/Darija : un modèle TF-IDF standard FR/EN ne modélise pas sémantiquement la Darija."
        )

    if unverified_prices_count > 0 or unverified_reviews_count > 0:
        warnings.append(
            f"Données non vérifiées exclues des analyses LIVE/ML : {unverified_prices_count} prix, {unverified_reviews_count} avis."
        )

    return {
        "counts": {
            "products": len(products),
            "sellers": len(sellers),
            "price_records": len(prices),
            "reviews": len(reviews),
            "valid_reviews": len(cleaned_reviews),
            "forecast_eligible_series": forecast_eligible,
            "unverified_prices": unverified_prices_count,
            "unverified_reviews": unverified_reviews_count,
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
            "sentiment_training": len(cleaned_reviews) >= 15,
            "clustering": len(products) >= 4 and len(cleaned_prices) >= 4,
            "anomaly_detection": len(cleaned_prices) >= 5,
            "forecasting": forecast_eligible > 0,
        },
        "warnings": warnings,
    }
