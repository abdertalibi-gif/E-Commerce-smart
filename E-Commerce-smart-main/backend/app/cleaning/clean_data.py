from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.core.categories import normalize_category
from app.utils.validators import (
    check_data_quality,
    deduplicate_records,
    resolve_stable_product_id,
    validate_currency,
    validate_http_url,
    validate_price,
)

CANONICAL_PRODUCT_FIELDS: tuple[str, ...] = (
    "platform",
    "product_id",
    "asin",
    "title",
    "brand",
    "category",
    "description",
    "current_price",
    "old_price",
    "discount",
    "currency",
    "rating",
    "reviews_count",
    "seller",
    "availability",
    "image_url",
    "product_url",
    "scraped_at",
)

_AVAILABILITY_MAP = {
    "in_stock": "in_stock",
    "en stock": "in_stock",
    "disponible": "in_stock",
    "available": "in_stock",
    "low_stock": "low_stock",
    "out_of_stock": "out_of_stock",
    "rupture": "out_of_stock",
    "épuisé": "out_of_stock",
    "indisponible": "out_of_stock",
    "unverified": "unverified",
}


def _clean_text_or_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    cleaned = " ".join(str(value).split())
    if not cleaned or cleaned.lower() in ("none", "null", "n/a", "non spécifiée"):
        return None
    return cleaned


def _coerce_raw_dict(item: Any) -> Dict[str, Any]:
    if isinstance(item, dict):
        return dict(item)
    if hasattr(item, "to_export_dict"):
        return item.to_export_dict()
    collected_at = getattr(item, "collected_at", None) or getattr(item, "scraped_at", None)
    return {
        "platform": getattr(item, "platform", None),
        "product_id": getattr(item, "model_ref", None) or getattr(item, "product_id", None),
        "asin": getattr(item, "external_id", None) or getattr(item, "asin", None),
        "title": getattr(item, "name", None) or getattr(item, "title", None),
        "brand": getattr(item, "brand", None),
        "category": getattr(item, "category", None),
        "description": getattr(item, "description", None),
        "current_price": getattr(item, "price", None) or getattr(item, "current_price", None),
        "old_price": getattr(item, "old_price", None),
        "discount": getattr(item, "discount", None),
        "currency": getattr(item, "currency", None),
        "rating": getattr(item, "rating", None),
        "reviews_count": getattr(item, "reviews_count", None),
        "seller": getattr(item, "seller_name", None) or getattr(item, "seller", None),
        "availability": getattr(item, "availability", None),
        "image_url": getattr(item, "image_url", None),
        "product_url": getattr(item, "source_url", None) or getattr(item, "product_url", None),
        "scraped_at": collected_at.isoformat() if isinstance(collected_at, datetime) else collected_at,
    }


def clean_product_record(item: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Nettoie et normalise un produit collecté.
    Ne fabrique jamais les champs absents : utilise explicitement None (JSON null).
    """
    raw = _coerce_raw_dict(item)

    title = _clean_text_or_none(raw.get("title") or raw.get("name"))
    if not title:
        return None, "missing_title"

    current_price = validate_price(
        raw.get("current_price") if raw.get("current_price") is not None else raw.get("price")
    )
    if current_price is None:
        return None, "invalid_or_missing_price"

    currency = validate_currency(raw.get("currency"))
    if currency is None:
        return None, "invalid_or_missing_currency"

    platform = _clean_text_or_none(raw.get("platform"))
    if not platform:
        return None, "missing_platform"

    raw_old_price = validate_price(raw.get("old_price"))
    old_price = raw_old_price if (raw_old_price is not None and raw_old_price > current_price) else None

    discount = _clean_text_or_none(raw.get("discount"))
    if discount is None and old_price is not None and old_price > current_price:
        pct = round(((old_price - current_price) / old_price) * 100.0, 1)
        discount = f"-{pct}%"

    rating: Optional[float] = None
    if raw.get("rating") is not None:
        try:
            r_val = float(str(raw.get("rating")).replace(",", ".").strip())
            if 0.0 <= r_val <= 5.0:
                rating = round(r_val, 2)
        except (ValueError, TypeError):
            rating = None

    reviews_count: Optional[int] = None
    if raw.get("reviews_count") is not None:
        try:
            cnt_val = int(raw.get("reviews_count"))
            if cnt_val >= 0:
                reviews_count = cnt_val
        except (ValueError, TypeError):
            reviews_count = None

    product_url = validate_http_url(raw.get("product_url") or raw.get("source_url"))
    image_url = validate_http_url(raw.get("image_url") or raw.get("image"))

    raw_cat = _clean_text_or_none(raw.get("category"))
    category = normalize_category(raw_cat) if raw_cat else None
    if category == "Non spécifiée":
        category = None

    raw_avail = str(raw.get("availability") or "").strip().lower()
    availability = _AVAILABILITY_MAP.get(raw_avail, "unverified") if raw_avail else None

    scraped_at_raw = raw.get("scraped_at") or raw.get("collected_at")
    if isinstance(scraped_at_raw, datetime):
        dt = scraped_at_raw if scraped_at_raw.tzinfo else scraped_at_raw.replace(tzinfo=timezone.utc)
        scraped_at = dt.isoformat()
    elif isinstance(scraped_at_raw, str) and scraped_at_raw.strip():
        scraped_at = scraped_at_raw.strip()
    else:
        scraped_at = datetime.now(timezone.utc).isoformat()

    cleaned: Dict[str, Any] = {
        "platform": platform,
        "product_id": resolve_stable_product_id({**raw, "platform": platform, "product_url": product_url, "title": title}),
        "asin": _clean_text_or_none(raw.get("asin") or raw.get("external_id")),
        "title": title,
        "brand": _clean_text_or_none(raw.get("brand")),
        "category": category,
        "description": _clean_text_or_none(raw.get("description")),
        "current_price": current_price,
        "old_price": old_price,
        "discount": discount,
        "currency": currency,
        "rating": rating,
        "reviews_count": reviews_count,
        "seller": _clean_text_or_none(raw.get("seller") or raw.get("seller_name")),
        "availability": availability,
        "image_url": image_url,
        "product_url": product_url,
        "scraped_at": scraped_at,
    }
    return cleaned, None


def clean_scraped_products(items: List[Any]) -> Dict[str, Any]:
    """
    Pipeline de nettoyage complet :
    - Normalisation et validation stricte des champs.
    - Suppression des doublons.
    - Rapport qualité sans aucune donnée simulée.
    """
    cleaned_list: List[Dict[str, Any]] = []
    rejected_list: List[Dict[str, Any]] = []

    for item in items:
        cleaned, reason = clean_product_record(item)
        if cleaned is not None:
            cleaned_list.append(cleaned)
        else:
            rejected_list.append({"reason": reason, "raw": _coerce_raw_dict(item)})

    deduped, duplicates_removed = deduplicate_records(cleaned_list)
    quality = check_data_quality(deduped)
    quality["rejected_count"] = len(rejected_list)
    quality["duplicates_removed"] = duplicates_removed

    return {
        "cleaned_products": deduped,
        "rejected_records": rejected_list,
        "quality_summary": quality,
    }
