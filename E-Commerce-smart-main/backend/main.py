from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

_BACKEND_DIR = Path(__file__).resolve().parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.cleaning.clean_data import clean_scraped_products
from app.scrapers import (
    AmazonScraper,
    JumiaScraper,
    ScrapeResult,
)
from app.storage.csv_storage import save_processed_csv
from app.storage.database import persist_scraped_products_to_db
from app.storage.json_storage import save_processed_json, save_raw_json
from app.tracking.price_tracker import PriceTracker
from app.utils.logger import setup_scraping_logger

_PROJECT_ROOT = _BACKEND_DIR.parent
DEFAULT_DATA_DIR = _PROJECT_ROOT / "data"


def _build_scraper(source: str, *, timeout_sec: float = 12.0, min_delay_sec: float = 1.5, max_retries: int = 2):
    src = source.strip().lower()
    kwargs = {
        "timeout_sec": timeout_sec,
        "min_delay_sec": min_delay_sec,
        "max_retries": max_retries,
    }
    if src == "jumia":
        return JumiaScraper(**kwargs)
    if src == "amazon":
        return AmazonScraper(**kwargs)
    raise ValueError(f"Source inconnue : {source}")


def run_pipeline(
    sources: Sequence[str] = ("jumia",),
    *,
    max_pages: int = 1,
    data_dir: Optional[Path] = None,
    persist_db: bool = True,
    fetch_reviews: bool = False,
) -> Dict[str, Any]:
    """
    Exécute le pipeline complet Smart E-Commerce sans aucune clé API payante ni SCRAPER_API_KEY :
    1. Collecte réelle (Requests + BeautifulSoup4, respect robots.txt & rate limit).
    2. Sauvegarde brute (`data/raw/`).
    3. Nettoyage & normalisation (`cleaning/clean_data.py`).
    4. Suivi automatique des prix & historique (`tracking/price_tracker.py`).
    5. Export UTF-8 (`data/processed/`, `data/products.json`, `data/products.csv`, `data/price_history.csv`).
    6. Persistance PostgreSQL / Neon si configurée.
    """
    root_data = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    root_data.mkdir(parents=True, exist_ok=True)
    log_path = root_data / "scraping_logs.log"
    logger = setup_scraping_logger(log_file=log_path)

    tracker = PriceTracker(
        products_json_path=root_data / "products.json",
        products_csv_path=root_data / "products.csv",
        price_history_csv_path=root_data / "price_history.csv",
        log_file=log_path,
    )

    summary: Dict[str, Any] = {
        "sources": {},
        "total_collected": 0,
        "total_cleaned": 0,
        "db_persisted": 0,
        "data_dir": str(root_data),
    }

    for src in sources:
        src_clean = src.strip().lower()
        logger.info("Démarrage du pipeline pour la source '%s' (max_pages=%d)", src_clean, max_pages)
        scraper = _build_scraper(src_clean)

        if src_clean == "jumia":
            result: ScrapeResult = scraper.scrape(max_pages=max_pages, fetch_reviews=fetch_reviews)
        else:
            result = scraper.scrape(max_pages=max_pages)

        raw_dicts = [p.to_export_dict() for p in result.products]
        raw_file = save_raw_json(
            src_clean,
            raw_dicts,
            status=result.status,
            errors=result.errors,
            raw_dir=root_data / "raw",
        )

        if result.status not in ("completed", "partial_success") or not result.products:
            # Préserver strictement les données antérieures en cas d'échec ou restriction
            track_res = tracker.track_and_update([], source_succeeded=False, persist_files=True)
            logger.warning(
                "Source '%s' terminée avec statut '%s' (%d produits) — erreurs: %s",
                src_clean,
                result.status,
                len(result.products),
                " | ".join(result.errors) or "aucune",
            )
            summary["sources"][src_clean] = {
                "status": result.status,
                "collected": len(result.products),
                "cleaned": 0,
                "raw_file": str(raw_file),
                "tracking": {
                    "preserved_on_failure": track_res["preserved_on_failure"],
                    "catalog_total": track_res["catalog_total"],
                },
                "errors": list(result.errors),
            }
            continue

        cleaning_out = clean_scraped_products(result.products)
        cleaned_products = cleaning_out["cleaned_products"]
        quality_summary = cleaning_out["quality_summary"]

        proc_json = save_processed_json(
            src_clean,
            cleaned_products,
            quality_summary=quality_summary,
            processed_dir=root_data / "processed",
        )
        proc_csv = save_processed_csv(
            src_clean,
            cleaned_products,
            processed_dir=root_data / "processed",
        )

        track_res = tracker.track_and_update(
            cleaned_products,
            source_succeeded=True,
            persist_files=True,
        )

        db_stats: Dict[str, Any] = {"skipped": True}
        db_configured = bool(os.getenv("DATABASE_URL", "").strip())
        if not db_configured:
            try:
                from app.core.config import get_settings

                db_configured = bool(get_settings().database_url.strip())
            except Exception:
                db_configured = False
        if persist_db and db_configured:
            try:
                db_stats = persist_scraped_products_to_db(result.products, source=src_clean)
                summary["db_persisted"] += db_stats.get("persisted_products", 0)
            except Exception as exc:  # noqa: BLE001
                db_stats = {"error": str(exc)}
                logger.warning("Persistance DB ignorée pour '%s': %s", src_clean, exc)

        summary["total_collected"] += len(result.products)
        summary["total_cleaned"] += len(cleaned_products)
        summary["sources"][src_clean] = {
            "status": result.status,
            "collected": len(result.products),
            "cleaned": len(cleaned_products),
            "quality_summary": quality_summary,
            "raw_file": str(raw_file),
            "processed_json": str(proc_json),
            "processed_csv": str(proc_csv),
            "tracking": {
                "new_products": track_res["new_products"],
                "updated_products": track_res["updated_products"],
                "price_changes": track_res["price_changes"],
                "availability_changes": track_res["availability_changes"],
                "rating_changes": track_res["rating_changes"],
                "catalog_total": track_res["catalog_total"],
            },
            "db": db_stats,
            "errors": list(result.errors),
        }

    return summary


def load_amazon_local_file(file_path: Path, website_url: str = "https://www.amazon.fr") -> List[Any]:
    """Importe un fichier local autorisé Amazon (.html, .json, .csv) via AmazonScraper.parse_html() ou parseur structuré."""
    import csv
    import json
    from app.scrapers.base_scraper import ScrapedProduct

    path_obj = Path(file_path)
    if not path_obj.exists():
        raise FileNotFoundError(f"Fichier Amazon introuvable : {path_obj}")

    raw_text = path_obj.read_text(encoding="utf-8-sig")
    suffix = path_obj.suffix.lower()

    if suffix in (".html", ".htm"):
        return AmazonScraper().parse_html(raw_text, website_url=website_url)

    records: List[Dict[str, Any]] = []
    if suffix == ".json":
        parsed = json.loads(raw_text)
        if isinstance(parsed, list):
            records = [r for r in parsed if isinstance(r, dict)]
        elif isinstance(parsed, dict):
            if isinstance(parsed.get("products"), list):
                records = [r for r in parsed["products"] if isinstance(r, dict)]
            else:
                records = [parsed]
    elif suffix == ".csv":
        reader = csv.DictReader(raw_text.splitlines())
        records = [dict(row) for row in reader]
    else:
        raise ValueError(f"Format non supporté : {suffix} (utilisez .html, .json ou .csv)")

    scraper = AmazonScraper()
    products: List[ScrapedProduct] = []
    for rec in records:
        title = str(rec.get("title") or rec.get("name") or "").strip()
        raw_price = rec.get("current_price") if rec.get("current_price") is not None else rec.get("price")
        price: Optional[float]
        if isinstance(raw_price, (int, float)):
            price = float(raw_price) if float(raw_price) > 0 else None
        else:
            price = scraper.parse_price(str(raw_price or ""))
        if not title or price is None:
            continue

        asin = str(rec.get("asin") or rec.get("product_id") or "").strip()
        model_ref = asin.upper() if asin.upper().startswith("ASIN-") else (f"ASIN-{asin.upper()}" if asin else f"ASIN-{title[:12].upper()}")
        raw_price_str = str(raw_price or "")
        currency = str(rec.get("currency") or "").strip().upper()
        if not currency:
            currency = "USD" if "$" in raw_price_str else ("GBP" if "£" in raw_price_str else "EUR")
        src_url = str(rec.get("product_url") or rec.get("url") or rec.get("source_url") or "").strip() or None
        img_url = str(rec.get("image_url") or rec.get("image") or "").strip() or None

        candidate = ScrapedProduct(
            name=title,
            brand=str(rec.get("brand") or "Non spécifiée").strip() or "Non spécifiée",
            model_ref=model_ref,
            external_id=asin.removeprefix("ASIN-").removeprefix("asin-") or None,
            category=str(rec.get("category") or "Non spécifiée").strip() or "Non spécifiée",
            price=price,
            currency=currency,
            seller_name=str(rec.get("seller") or rec.get("seller_name") or "Amazon EU Sarl").strip(),
            platform="Amazon",
            website_url=website_url,
            source_url=src_url,
            availability=str(rec.get("availability") or "unverified").strip() or "unverified",
            description=(str(rec["description"]).strip() or None) if rec.get("description") else None,
            image_url=img_url,
        )
        validated = scraper.validate_product(candidate)
        if validated:
            products.append(validated)

    return scraper.deduplicate_products(products)


def run_amazon_local_import(
    file_path: Path,
    *,
    data_dir: Optional[Path] = None,
    persist_db: bool = True,
    website_url: str = "https://www.amazon.fr",
) -> Dict[str, Any]:
    root_data = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    root_data.mkdir(parents=True, exist_ok=True)
    log_path = root_data / "scraping_logs.log"
    logger = setup_scraping_logger(log_file=log_path)

    products = load_amazon_local_file(file_path, website_url=website_url)
    logger.info("Import local Amazon conforme depuis %s : %d produit(s) valide(s)", file_path, len(products))

    raw_dicts = [p.to_export_dict() for p in products]
    raw_file = save_raw_json(
        "amazon",
        raw_dicts,
        status="completed" if products else "failed",
        errors=[] if products else [f"Aucun produit Amazon valide dans {file_path}"],
        raw_dir=root_data / "raw",
    )

    if not products:
        return {
            "source": "amazon",
            "status": "failed",
            "collected": 0,
            "cleaned": 0,
            "raw_file": str(raw_file),
            "db_persisted": 0,
        }

    cleaning_out = clean_scraped_products(products)
    cleaned_products = cleaning_out["cleaned_products"]
    quality_summary = cleaning_out["quality_summary"]

    proc_json = save_processed_json(
        "amazon",
        cleaned_products,
        quality_summary=quality_summary,
        processed_dir=root_data / "processed",
    )
    proc_csv = save_processed_csv(
        "amazon",
        cleaned_products,
        processed_dir=root_data / "processed",
    )

    tracker = PriceTracker(
        products_json_path=root_data / "products.json",
        products_csv_path=root_data / "products.csv",
        price_history_csv_path=root_data / "price_history.csv",
        log_file=log_path,
    )
    track_res = tracker.track_and_update(
        cleaned_products,
        source_succeeded=True,
        persist_files=True,
    )

    db_stats: Dict[str, Any] = {"skipped": True}
    db_persisted = 0
    if persist_db and bool(os.getenv("DATABASE_URL", "").strip()):
        try:
            db_stats = persist_scraped_products_to_db(products, source="amazon")
            db_persisted = int(db_stats.get("persisted_products", 0))
        except Exception as exc:  # noqa: BLE001
            db_stats = {"error": str(exc)}
            logger.warning("Persistance DB ignorée pour import Amazon : %s", exc)

    return {
        "source": "amazon",
        "status": "completed",
        "collected": len(products),
        "cleaned": len(cleaned_products),
        "raw_file": str(raw_file),
        "processed_json": str(proc_json),
        "processed_csv": str(proc_csv),
        "tracking": track_res,
        "db": db_stats,
        "db_persisted": db_persisted,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Smart E-Commerce — Pipeline Python de Web Scraping, Nettoyage et Price Tracking"
    )
    parser.add_argument(
        "--source",
        action="append",
        dest="sources",
        choices=["jumia", "amazon"],
        help="Source(s) à collecter (peut être répété). Par défaut : jumia.",
    )
    parser.add_argument(
        "--import-amazon",
        dest="import_amazon",
        default=None,
        help="Importer localement un fichier Amazon autorisé (.html, .json, .csv) dans le pipeline.",
    )
    parser.add_argument("--max-pages", type=int, default=1, help="Nombre maximal de pages par source (1-5).")
    parser.add_argument("--no-db", action="store_true", help="Désactiver l'écriture PostgreSQL/Neon.")
    parser.add_argument("--with-reviews", action="store_true", help="Collecter aussi les avis Jumia autorisés.")

    args = parser.parse_args(argv)
    if args.import_amazon:
        imp_res = run_amazon_local_import(
            Path(args.import_amazon),
            persist_db=not args.no_db,
        )
        print("=== Import Local Amazon Conforme ===")
        print(
            f"- amazon: status={imp_res['status']}, collected={imp_res['collected']}, "
            f"cleaned={imp_res['cleaned']}, db={imp_res['db_persisted']}"
        )
        return 0 if imp_res["status"] == "completed" else 1

    selected = args.sources or ["jumia"]
    max_pages = max(1, min(5, int(args.max_pages)))

    res = run_pipeline(
        selected,
        max_pages=max_pages,
        persist_db=not args.no_db,
        fetch_reviews=bool(args.with_reviews),
    )

    print("=== Résumé Pipeline Smart E-Commerce ===")
    print(f"Dossier données : {res['data_dir']}")
    print(f"Total collectés : {res['total_collected']} | Nettoyés : {res['total_cleaned']} | DB : {res['db_persisted']}")
    for src, info in res["sources"].items():
        print(
            f"- {src}: status={info['status']}, collected={info['collected']}, "
            f"cleaned={info['cleaned']}, errors={info['errors']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
