from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = _PROJECT_ROOT / "data"
DEFAULT_RAW_DIR = DEFAULT_DATA_DIR / "raw"
DEFAULT_PROCESSED_DIR = DEFAULT_DATA_DIR / "processed"
DEFAULT_PRODUCTS_JSON = DEFAULT_DATA_DIR / "products.json"


def _atomic_write_json(target_path: Path, payload: Any) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(f"{target_path.suffix}.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, target_path)
    return target_path


def load_products_json(path: Optional[Union[str, Path]] = None) -> List[Dict[str, Any]]:
    target = Path(path) if path is not None else DEFAULT_PRODUCTS_JSON
    if not target.exists():
        return []
    with open(target, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and isinstance(data.get("products"), list):
        return list(data["products"])
    if isinstance(data, list):
        return list(data)
    return []


def save_products_json(
    products: List[Dict[str, Any]],
    path: Optional[Union[str, Path]] = None,
) -> Path:
    target = Path(path) if path is not None else DEFAULT_PRODUCTS_JSON
    return _atomic_write_json(target, products)


def save_raw_json(
    source: str,
    records: List[Dict[str, Any]],
    *,
    status: str = "completed",
    errors: Optional[List[str]] = None,
    raw_dir: Optional[Union[str, Path]] = None,
    scraped_at: Optional[datetime] = None,
) -> Path:
    out_dir = Path(raw_dir) if raw_dir is not None else DEFAULT_RAW_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    dt = scraped_at or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    stamp = dt.strftime("%Y-%m-%d_%H%M%S")
    site = str(source).strip().lower().replace(" ", "_")
    target = out_dir / f"{site}_{stamp}_raw.json"
    counter = 1
    while target.exists():
        target = out_dir / f"{site}_{stamp}_raw_{counter}.json"
        counter += 1

    payload = {
        "source": site,
        "scraped_at": dt.isoformat(),
        "status": status,
        "count": len(records),
        "products": records,
        "errors": [str(e) for e in (errors or [])],
    }
    return _atomic_write_json(target, payload)


def save_processed_json(
    source: str,
    cleaned_products: List[Dict[str, Any]],
    *,
    quality_summary: Optional[Dict[str, Any]] = None,
    processed_dir: Optional[Union[str, Path]] = None,
    scraped_at: Optional[datetime] = None,
) -> Path:
    out_dir = Path(processed_dir) if processed_dir is not None else DEFAULT_PROCESSED_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    dt = scraped_at or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    stamp = dt.strftime("%Y-%m-%d_%H%M%S")
    site = str(source).strip().lower().replace(" ", "_")
    target = out_dir / f"{site}_{stamp}_processed.json"
    counter = 1
    while target.exists():
        target = out_dir / f"{site}_{stamp}_processed_{counter}.json"
        counter += 1

    payload = {
        "source": site,
        "processed_at": dt.isoformat(),
        "count": len(cleaned_products),
        "quality_summary": quality_summary or {},
        "products": cleaned_products,
    }
    return _atomic_write_json(target, payload)
