from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.scraping_job import ScrapingJob
from app.schemas import DataSourceStatusOut
from app.scrapers import (
    AmazonScraper,
    AuthorizedSourceScraper,
    JumiaScraper,
    ScrapeResult,
    UltraPCScraper,
)
from app.services.price_service import get_or_create_seller, record_price_snapshot
from app.services.product_service import upsert_product
from app.services.review_service import add_review_if_new

logger = logging.getLogger("smart_ecommerce.scraping_service")

# Verrou par source pour empêcher l'exécution simultanée sur une même plateforme
_SOURCE_LOCKS: Dict[str, threading.Lock] = {
    "amazon": threading.Lock(),
    "jumia": threading.Lock(),
    "ultrapc": threading.Lock(),
    "authorized_catalog": threading.Lock(),
}


def get_source_lock(source: str) -> threading.Lock:
    if source not in _SOURCE_LOCKS:
        _SOURCE_LOCKS[source] = threading.Lock()
    return _SOURCE_LOCKS[source]


def run_scraping_job(
    db: Session,
    source: str,
    target_url: Optional[str] = None,
    max_pages: int = 1,
) -> ScrapingJob:
    lock = get_source_lock(source)
    acquired = lock.acquire(blocking=False)
    if not acquired:
        raise RuntimeError(
            f"Une collecte est déjà en cours pour la source '{source}'. Exécution simultanée refusée."
        )

    job = ScrapingJob(
        source=source,
        status="running",
        started_at=datetime.now(timezone.utc),
        products_collected=0,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    try:
        if source == "amazon":
            scraper = AmazonScraper()
        elif source == "jumia":
            scraper = JumiaScraper()
        elif source == "ultrapc":
            scraper = UltraPCScraper()
        elif source == "authorized_catalog":
            scraper = AuthorizedSourceScraper()
        else:
            raise ValueError(f"Source inconnue: {source}")

        result: ScrapeResult = scraper.scrape(target_url=target_url, max_pages=max_pages)

        persisted_count = 0
        for item in result.products:
            product = upsert_product(
                db=db,
                name=item.name,
                brand=item.brand,
                model_ref=item.model_ref,
                category=item.category,
                description=item.description,
                image_url=item.image_url,
                source=source,
                source_url=item.source_url,
            )
            seller = get_or_create_seller(
                db=db,
                name=item.seller_name,
                platform=item.platform,
                website_url=item.website_url,
            )
            record_price_snapshot(
                db=db,
                product_id=product.id,
                seller_id=seller.id,
                price=item.price,
                currency=item.currency,
                availability=item.availability,
                collected_at=item.collected_at,
                source=source,
                source_url=item.source_url,
                verification_status=item.verification_status,
            )
            for rev in item.reviews:
                add_review_if_new(
                    db=db,
                    product_id=product.id,
                    seller_id=seller.id,
                    rating=rev.rating,
                    review_text=rev.review_text,
                    review_date=rev.review_date,
                    author=rev.author,
                    source=source,
                    source_url=rev.source_url or item.source_url,
                    verification_status=rev.verification_status,
                    collected_at=item.collected_at,
                )
            persisted_count += 1

        job.status = result.status
        job.products_collected = persisted_count
        job.errors = "\n".join(result.errors) if result.errors else None
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(job)
        return job

    except Exception as exc:
        logger.exception("Erreur lors du job de collecte '%s'", source)
        job.status = "failed"
        job.errors = str(exc)
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(job)
        return job
    finally:
        lock.release()


def list_scraping_jobs(db: Session, limit: int = 25) -> List[ScrapingJob]:
    return (
        db.execute(
            select(ScrapingJob).order_by(ScrapingJob.started_at.desc(), ScrapingJob.id.desc()).limit(limit)
        )
        .scalars()
        .all()
    )


def get_data_sources_status(db: Session) -> List[DataSourceStatusOut]:
    amazon_configured = bool(
        os.getenv("AMAZON_PAAPI_ACCESS_KEY") and os.getenv("AMAZON_PAAPI_SECRET_KEY")
    )

    sources_meta = [
        {
            "id": "jumia",
            "name": "Jumia Maroc (Catalogue & Avis Vérifiés)",
            "platform": "Jumia",
            "base_url": "https://www.jumia.ma",
            "automation_policy": "robots.txt autorise la collecte (<200 req/min) avec User-Agent identifié · Arrêt sur challenge anti-bot",
            "scraper_mode": "JumiaScraper (Requests + BeautifulSoup4)",
            "is_executable": True,
            "notes": "Collecte les prix réels en MAD, SKUs et avis clients vérifiés (/catalog/productratingsreviews/sku/...).",
        },
        {
            "id": "ultrapc",
            "name": "UltraPC Maroc (Matériel Informatique)",
            "platform": "UltraPC",
            "base_url": "https://www.ultrapc.ma",
            "automation_policy": "Catalogue PrestaShop public autorisé par robots.txt (sans avis textuels)",
            "scraper_mode": "UltraPCScraper (Requests + BeautifulSoup4)",
            "is_executable": True,
            "notes": "Prix réels en MAD depuis ultrapc.ma ; aucun avis client textuel disponible sur cette source.",
        },
        {
            "id": "authorized_catalog",
            "name": "Books to Scrape (Catalogue Public GBP)",
            "platform": "BooksToScrape",
            "base_url": "https://books.toscrape.com",
            "automation_policy": "Source ouverte publique dédiée à l'expérimentation scraping (devise GBP, sans avis textuels)",
            "scraper_mode": "AuthorizedSourceScraper (Playwright / BeautifulSoup4)",
            "is_executable": True,
            "notes": "Devise réelle GBP conservée sans taux de change fictif ; aucun avis synthétique généré.",
        },
        {
            "id": "amazon",
            "name": "Amazon (FR / EU Catalogue)",
            "platform": "Amazon",
            "base_url": "https://www.amazon.fr",
            "automation_policy": "API officielle PA-API requise · Pas de contournement CAPTCHA",
            "scraper_mode": "AmazonScraper (PA-API officielle)",
            "is_executable": amazon_configured,
            "notes": "blocked_policy sans identifiants Amazon PA-API officiels (conformité ToS).",
        },
    ]

    output: List[DataSourceStatusOut] = []
    for meta in sources_meta:
        last_job = db.execute(
            select(ScrapingJob)
            .where(ScrapingJob.source == meta["id"])
            .order_by(ScrapingJob.started_at.desc(), ScrapingJob.id.desc())
            .limit(1)
        ).scalar_one_or_none()

        if last_job:
            if last_job.status == "completed":
                conn_status = "ready"
            elif last_job.status in ("blocked_policy", "source_unavailable", "failed", "running"):
                conn_status = last_job.status
            else:
                conn_status = "configured"
        else:
            conn_status = "blocked_policy" if (meta["id"] == "amazon" and not amazon_configured) else "configured"

        output.append(
            DataSourceStatusOut(
                id=meta["id"],
                name=meta["name"],
                platform=meta["platform"],
                base_url=meta["base_url"],
                automation_policy=meta["automation_policy"],
                scraper_mode=meta["scraper_mode"],
                is_executable=meta["is_executable"],
                connection_status=conn_status,
                last_collected_at=last_job.finished_at if last_job else None,
                products_scraped=last_job.products_collected if last_job else 0,
                last_job_status=last_job.status if last_job else None,
                notes=meta["notes"],
            )
        )
    return output
