from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from app.storage.csv_storage import (
    DEFAULT_PRICE_HISTORY_CSV,
    DEFAULT_PRODUCTS_CSV,
    append_price_history_csv,
    load_price_history_csv,
    save_products_csv,
)
from app.storage.json_storage import (
    DEFAULT_PRODUCTS_JSON,
    load_products_json,
    save_products_json,
)
from app.utils.logger import get_scraping_logger
from app.utils.validators import resolve_stable_product_id


def _product_key(record: Dict[str, Any]) -> str:
    plat = str(record.get("platform") or "").strip().lower()
    pid = resolve_stable_product_id(record).upper()
    return f"{plat}::{pid}"


def _float_or_none(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        return round(float(val), 2)
    except (ValueError, TypeError):
        return None


class PriceTracker:
    """
    Moteur d'Automatic Price Tracking :
    1. Identifie chaque produit par son identifiant stable `(platform, product_id)`.
    2. Compare les nouvelles données avec l'état enregistré dans `data/products.json`.
    3. Détecte les variations de prix, disponibilité et note.
    4. Met à jour le catalogue sans doublons tout en conservant chaque observation
       dans `data/price_history.csv`.
    5. Ne supprime jamais les anciennes données lorsqu'une collecte échoue.
    """

    def __init__(
        self,
        products_json_path: Optional[Union[str, Path]] = None,
        products_csv_path: Optional[Union[str, Path]] = None,
        price_history_csv_path: Optional[Union[str, Path]] = None,
        log_file: Optional[Union[str, Path]] = None,
    ) -> None:
        self.products_json_path = (
            Path(products_json_path) if products_json_path else DEFAULT_PRODUCTS_JSON
        )
        self.products_csv_path = (
            Path(products_csv_path) if products_csv_path else DEFAULT_PRODUCTS_CSV
        )
        self.price_history_csv_path = (
            Path(price_history_csv_path) if price_history_csv_path else DEFAULT_PRICE_HISTORY_CSV
        )
        self.logger = get_scraping_logger(log_file=log_file)

    def track_and_update(
        self,
        new_records: List[Dict[str, Any]],
        *,
        source_succeeded: bool = True,
        persist_files: bool = True,
    ) -> Dict[str, Any]:
        existing_catalog = load_products_json(self.products_json_path)
        catalog_map: Dict[str, Dict[str, Any]] = {
            _product_key(item): dict(item) for item in existing_catalog
        }

        if not source_succeeded or not new_records:
            self.logger.warning(
                "Tracking ignoré (source_succeeded=%s, records=%d) : données existantes préservées (%d produits).",
                source_succeeded,
                len(new_records),
                len(existing_catalog),
            )
            return {
                "preserved_on_failure": True,
                "total_input": len(new_records),
                "catalog_total": len(existing_catalog),
                "new_products": 0,
                "updated_products": 0,
                "price_changes": 0,
                "availability_changes": 0,
                "rating_changes": 0,
                "unchanged": 0,
                "changes": [],
                "history_rows_appended": 0,
                "current_products": existing_catalog,
            }

        new_products = 0
        updated_products = 0
        price_changes = 0
        availability_changes = 0
        rating_changes = 0
        unchanged = 0
        changes: List[Dict[str, Any]] = []
        history_rows_to_append: List[Dict[str, Any]] = []

        existing_history = load_price_history_csv(self.price_history_csv_path)
        history_by_key: Dict[str, List[Dict[str, Any]]] = {}
        for h in existing_history:
            k = f"{str(h.get('platform') or '').strip().lower()}::{str(h.get('product_id') or '').strip().upper()}"
            history_by_key.setdefault(k, []).append(h)

        for rec in new_records:
            key = _product_key(rec)
            prev = catalog_map.get(key)
            now_iso = str(rec.get("scraped_at") or datetime.now(timezone.utc).isoformat())
            new_price = _float_or_none(rec.get("current_price"))
            new_avail = rec.get("availability")
            new_rating = _float_or_none(rec.get("rating"))

            if prev is None:
                new_products += 1
                catalog_map[key] = dict(rec)
                change_type = "new_product"
                price_delta = None
                price_delta_pct = None
                prev_price = None
                prev_avail = None
                prev_rating = None
                changes.append(
                    {
                        "product_id": rec.get("product_id"),
                        "platform": rec.get("platform"),
                        "title": rec.get("title"),
                        "change_type": change_type,
                        "previous_price": None,
                        "new_price": new_price,
                        "currency": rec.get("currency"),
                        "observed_at": now_iso,
                    }
                )
                history_rows_to_append.append(
                    {
                        "observed_at": now_iso,
                        "platform": rec.get("platform"),
                        "product_id": rec.get("product_id"),
                        "title": rec.get("title"),
                        "seller": rec.get("seller"),
                        "price": new_price,
                        "previous_price": None,
                        "price_delta": None,
                        "price_delta_pct": None,
                        "old_price": rec.get("old_price"),
                        "discount": rec.get("discount"),
                        "currency": rec.get("currency"),
                        "availability": new_avail,
                        "rating": new_rating,
                        "reviews_count": rec.get("reviews_count"),
                        "change_type": change_type,
                        "product_url": rec.get("product_url"),
                    }
                )
            else:
                prev_price = _float_or_none(prev.get("current_price"))
                prev_avail = prev.get("availability")
                prev_rating = _float_or_none(prev.get("rating"))

                has_price_change = (
                    new_price is not None
                    and prev_price is not None
                    and round(new_price, 2) != round(prev_price, 2)
                )
                has_avail_change = new_avail != prev_avail
                has_rating_change = new_rating != prev_rating

                detected_flags: List[str] = []
                if has_price_change:
                    price_changes += 1
                    detected_flags.append("price_changed")
                if has_avail_change:
                    availability_changes += 1
                    detected_flags.append("availability_changed")
                if has_rating_change:
                    rating_changes += 1
                    detected_flags.append("rating_changed")

                if detected_flags:
                    updated_products += 1
                    change_type = "+".join(detected_flags)
                else:
                    unchanged += 1
                    change_type = "unchanged"

                price_delta = (
                    round(new_price - prev_price, 2)
                    if (new_price is not None and prev_price is not None)
                    else None
                )
                price_delta_pct = (
                    round(((new_price - prev_price) / prev_price) * 100.0, 2)
                    if (price_delta is not None and prev_price and prev_price > 0)
                    else None
                )

                # Mettre à jour l'état actuel sans créer de doublon ni perdre les champs non-nuls existants
                merged = dict(prev)
                for field_name, val in rec.items():
                    if val is not None or field_name in ("current_price", "scraped_at", "old_price", "discount"):
                        merged[field_name] = val
                catalog_map[key] = merged

                if detected_flags:
                    changes.append(
                        {
                            "product_id": rec.get("product_id"),
                            "platform": rec.get("platform"),
                            "title": rec.get("title"),
                            "change_type": change_type,
                            "previous_price": prev_price,
                            "new_price": new_price,
                            "price_delta": price_delta,
                            "price_delta_pct": price_delta_pct,
                            "previous_availability": prev_avail,
                            "new_availability": new_avail,
                            "previous_rating": prev_rating,
                            "new_rating": new_rating,
                            "currency": rec.get("currency"),
                            "observed_at": now_iso,
                        }
                    )

                # Toujours conserver une trace historique si changement ou aucune observation historique préalable
                already_has_history = key in history_by_key and len(history_by_key[key]) > 0
                if detected_flags or not already_has_history:
                    history_rows_to_append.append(
                        {
                            "observed_at": now_iso,
                            "platform": rec.get("platform"),
                            "product_id": rec.get("product_id"),
                            "title": rec.get("title"),
                            "seller": rec.get("seller"),
                            "price": new_price,
                            "previous_price": prev_price,
                            "price_delta": price_delta,
                            "price_delta_pct": price_delta_pct,
                            "old_price": rec.get("old_price"),
                            "discount": rec.get("discount"),
                            "currency": rec.get("currency"),
                            "availability": new_avail,
                            "rating": new_rating,
                            "reviews_count": rec.get("reviews_count"),
                            "change_type": change_type,
                            "product_url": rec.get("product_url"),
                        }
                    )

        current_products = sorted(
            catalog_map.values(),
            key=lambda x: (str(x.get("platform") or ""), str(x.get("product_id") or "")),
        )

        if persist_files:
            save_products_json(current_products, self.products_json_path)
            save_products_csv(current_products, self.products_csv_path)
            if history_rows_to_append:
                append_price_history_csv(history_rows_to_append, self.price_history_csv_path)
            elif not self.price_history_csv_path.exists():
                append_price_history_csv([], self.price_history_csv_path)

        self.logger.info(
            "Tracking terminé : %d analysés | +%d nouveaux | %d prix modifiés | %d dispo modifiées | %d notes modifiées | %d inchangés",
            len(new_records),
            new_products,
            price_changes,
            availability_changes,
            rating_changes,
            unchanged,
        )

        return {
            "preserved_on_failure": False,
            "total_input": len(new_records),
            "catalog_total": len(current_products),
            "new_products": new_products,
            "updated_products": updated_products,
            "price_changes": price_changes,
            "availability_changes": availability_changes,
            "rating_changes": rating_changes,
            "unchanged": unchanged,
            "changes": changes,
            "history_rows_appended": len(history_rows_to_append),
            "current_products": current_products,
        }
