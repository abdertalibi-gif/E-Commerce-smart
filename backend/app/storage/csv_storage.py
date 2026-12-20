from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from app.cleaning.clean_data import CANONICAL_PRODUCT_FIELDS

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = _PROJECT_ROOT / "data"
DEFAULT_PROCESSED_DIR = DEFAULT_DATA_DIR / "processed"
DEFAULT_PRODUCTS_CSV = DEFAULT_DATA_DIR / "products.csv"
DEFAULT_PRICE_HISTORY_CSV = DEFAULT_DATA_DIR / "price_history.csv"

PRICE_HISTORY_FIELDS: tuple[str, ...] = (
    "observed_at",
    "platform",
    "product_id",
    "title",
    "seller",
    "price",
    "previous_price",
    "price_delta",
    "price_delta_pct",
    "old_price",
    "discount",
    "currency",
    "availability",
    "rating",
    "reviews_count",
    "change_type",
    "product_url",
)


def _format_row(row: Dict[str, Any], fieldnames: tuple[str, ...]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for col in fieldnames:
        val = row.get(col)
        out[col] = "" if val is None else val
    return out


def save_products_csv(
    products: List[Dict[str, Any]],
    path: Optional[Union[str, Path]] = None,
) -> Path:
    target = Path(path) if path is not None else DEFAULT_PRODUCTS_CSV
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(CANONICAL_PRODUCT_FIELDS))
        writer.writeheader()
        for prod in products:
            writer.writerow(_format_row(prod, CANONICAL_PRODUCT_FIELDS))
    return target


def save_processed_csv(
    source: str,
    products: List[Dict[str, Any]],
    *,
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
    target = out_dir / f"{site}_{stamp}_processed.csv"
    counter = 1
    while target.exists():
        target = out_dir / f"{site}_{stamp}_processed_{counter}.csv"
        counter += 1
    return save_products_csv(products, target)


def load_price_history_csv(path: Optional[Union[str, Path]] = None) -> List[Dict[str, Any]]:
    target = Path(path) if path is not None else DEFAULT_PRICE_HISTORY_CSV
    if not target.exists():
        return []
    with open(target, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return [dict(row) for row in reader]


def append_price_history_csv(
    rows: List[Dict[str, Any]],
    path: Optional[Union[str, Path]] = None,
) -> Path:
    target = Path(path) if path is not None else DEFAULT_PRICE_HISTORY_CSV
    target.parent.mkdir(parents=True, exist_ok=True)
    file_exists = target.exists() and target.stat().st_size > 0
    mode = "a" if file_exists else "w"
    with open(target, mode, encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(PRICE_HISTORY_FIELDS))
        if not file_exists:
            writer.writeheader()
        for row in rows:
            writer.writerow(_format_row(row, PRICE_HISTORY_FIELDS))
    return target
