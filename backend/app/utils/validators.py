from __future__ import annotations

import hashlib
import math
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse


def validate_price(value: Any) -> Optional[float]:
    """Valide qu'un prix est un nombre fini strictement positif."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
    else:
        raw = str(value).strip()
        if not raw:
            return None
        match = re.search(r"-?\d[\d\s\xa0.,]*", raw)
        if not match:
            return None
        token = match.group(0)
        if token.startswith("-"):
            return None
        cleaned = re.sub(r"[\s\xa0]", "", token).strip(".,")
        if not cleaned:
            return None
        if "," in cleaned and "." in cleaned:
            cleaned = (
                cleaned.replace(",", "")
                if cleaned.rfind(".") > cleaned.rfind(",")
                else cleaned.replace(".", "").replace(",", ".")
            )
        elif "," in cleaned:
            parts = cleaned.split(",")
            if len(parts[-1]) in (1, 2):
                cleaned = "".join(parts[:-1]) + "." + parts[-1]
            elif all(len(p) == 3 for p in parts[1:]):
                cleaned = "".join(parts)
            else:
                return None
        elif "." in cleaned:
            parts = cleaned.split(".")
            if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) <= 3):
                if all(len(p) == 3 for p in parts[1:]):
                    cleaned = "".join(parts)
                else:
                    return None
        try:
            num = float(cleaned)
        except ValueError:
            return None

    if not math.isfinite(num) or num <= 0:
        return None
    return round(num, 2)


def validate_currency(value: Any) -> Optional[str]:
    if value is None:
        return None
    curr = str(value).strip().upper()
    if re.fullmatch(r"[A-Z]{3}", curr):
        return curr
    return None


def validate_http_url(url: Any) -> Optional[str]:
    if url is None:
        return None
    raw = str(url).strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    if parsed.scheme in ("http", "https") and bool(parsed.netloc):
        return raw
    return None


def resolve_stable_product_id(record: Dict[str, Any]) -> str:
    """Construit un identifiant produit stable sans jamais modifier la source réelle."""
    platform = str(record.get("platform") or "unknown").strip().lower()
    explicit_id = str(record.get("product_id") or "").strip()
    if explicit_id:
        return explicit_id
    asin = str(record.get("asin") or "").strip()
    if asin:
        return f"ASIN-{asin}" if platform == "amazon" else asin
    url = validate_http_url(record.get("product_url"))
    if url:
        digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12].upper()
        return f"{platform.upper()}-{digest}"
    title = str(record.get("title") or "").strip().lower()
    digest = hashlib.sha1(f"{platform}|{title}".encode("utf-8")).hexdigest()[:12].upper()
    return f"{platform.upper()}-{digest}"


def deduplicate_records(records: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    """Déduplique les enregistrements par (platform, product_id, seller)."""
    seen: set[tuple[str, str, str]] = set()
    unique: List[Dict[str, Any]] = []
    duplicates = 0
    for rec in records:
        plat = str(rec.get("platform") or "").strip().lower()
        pid = resolve_stable_product_id(rec).upper()
        seller = str(rec.get("seller") or "").strip().lower()
        key = (plat, pid, seller)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        unique.append(rec)
    return unique, duplicates


def check_data_quality(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Calcule des indicateurs de qualité avant sauvegarde."""
    total = len(records)
    if total == 0:
        return {
            "total_records": 0,
            "valid_price_ratio": 0.0,
            "valid_url_ratio": 0.0,
            "with_rating_count": 0,
            "with_old_price_count": 0,
            "platforms": {},
            "currencies": {},
            "quality_ok": False,
        }

    valid_prices = sum(1 for r in records if validate_price(r.get("current_price")) is not None)
    valid_urls = sum(1 for r in records if validate_http_url(r.get("product_url")) is not None)
    with_rating = sum(1 for r in records if r.get("rating") is not None)
    with_old = sum(1 for r in records if r.get("old_price") is not None)

    platforms: Dict[str, int] = {}
    currencies: Dict[str, int] = {}
    for r in records:
        p = str(r.get("platform") or "unknown")
        platforms[p] = platforms.get(p, 0) + 1
        c = str(r.get("currency") or "UNKNOWN")
        currencies[c] = currencies.get(c, 0) + 1

    return {
        "total_records": total,
        "valid_price_ratio": round(valid_prices / total, 4),
        "valid_url_ratio": round(valid_urls / total, 4),
        "with_rating_count": with_rating,
        "with_old_price_count": with_old,
        "platforms": platforms,
        "currencies": currencies,
        "quality_ok": valid_prices == total and total > 0,
    }
