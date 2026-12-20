from __future__ import annotations

from typing import Dict, List, Tuple
import pandas as pd


def clean_products_dataframe(df_products: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """Nettoie les fiches produits sans inventer de valeurs manquantes."""
    if df_products.empty:
        return df_products.copy(), {"missing_names": 0, "duplicate_model_refs": 0}

    cleaned = df_products.copy()
    missing_names = int(cleaned["name"].isna().sum() + (cleaned["name"].astype(str).str.strip() == "").sum())
    cleaned = cleaned[cleaned["name"].notna() & (cleaned["name"].astype(str).str.strip() != "")]
    dup_refs = int(cleaned["model_ref"].duplicated().sum())
    cleaned = cleaned.drop_duplicates(subset=["model_ref"], keep="first")

    return cleaned, {
        "missing_names": missing_names,
        "duplicate_model_refs": dup_refs,
    }


def clean_prices_dataframe(df_prices: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """Valide les prix (> 0, non nuls) et normalise les devises sans mélanger les monnaies."""
    if df_prices.empty:
        return df_prices.copy(), {"invalid_prices": 0, "missing_currency": 0}

    cleaned = df_prices.copy()
    cleaned["price"] = pd.to_numeric(cleaned["price"], errors="coerce")
    invalid_mask = cleaned["price"].isna() | (cleaned["price"] <= 0)
    invalid_prices = int(invalid_mask.sum())
    cleaned = cleaned[~invalid_mask]

    missing_curr = int(cleaned["currency"].isna().sum() + (cleaned["currency"].astype(str).str.strip() == "").sum())
    cleaned["currency"] = cleaned["currency"].fillna("UNKNOWN").astype(str).str.upper().str.strip()
    return cleaned, {
        "invalid_prices": invalid_prices,
        "missing_currency": missing_curr,
    }


def clean_reviews_dataframe(df_reviews: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """Nettoie les avis : supprime textes vides et doublons exacts par produit."""
    if df_reviews.empty:
        return df_reviews.copy(), {"empty_texts": 0, "invalid_ratings": 0, "duplicate_reviews": 0}

    cleaned = df_reviews.copy()
    empty_mask = cleaned["review_text"].isna() | (cleaned["review_text"].astype(str).str.strip() == "")
    empty_texts = int(empty_mask.sum())

    cleaned["rating"] = pd.to_numeric(cleaned["rating"], errors="coerce")
    invalid_rating_mask = cleaned["rating"].isna() | (cleaned["rating"] < 1) | (cleaned["rating"] > 5)
    invalid_ratings = int(invalid_rating_mask.sum())

    cleaned = cleaned[~empty_mask & ~invalid_rating_mask].copy()
    dup_reviews = int(cleaned.duplicated(subset=["product_id", "review_text"]).sum())
    cleaned = cleaned.drop_duplicates(subset=["product_id", "review_text"], keep="first")

    return cleaned, {
        "empty_texts": empty_texts,
        "invalid_ratings": invalid_ratings,
        "duplicate_reviews": dup_reviews,
    }
