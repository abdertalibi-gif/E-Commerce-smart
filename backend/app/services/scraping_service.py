from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.categories import normalize_category
from app.core.config import get_settings
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.scraping_job import ScrapingJob
from app.schemas import DashboardRefreshStatusOut, DataSourceStatusOut, ScrapingJobOut
from app.scrapers import (
    AmazonScraper,
    AuthorizedSourceScraper,
    JumiaScraper,
    ScrapeResult,
    UltraPCScraper,
)
from app.services.monitoring_state import (
    compute_staleness,
    get_all_source_metrics,
    get_job_metrics,
    get_source_metrics,
    record_source_and_job_metrics,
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


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _map_monitor_status(
    raw_status: Optional[str],
    enabled: bool,
    is_executable: bool,
    is_running_now: bool,
) -> str:
    if is_running_now or raw_status == "running":
        return "RUNNING"
    if raw_status == "blocked_policy" or not is_executable:
        return "BLOCKED"
    if raw_status == "rate_limited":
        return "RATE_LIMITED"
    if raw_status in ("source_unavailable", "failed", "interrupted"):
        return "ERROR"
    if not enabled:
        return "DISABLED"
    if raw_status == "completed":
        return "SUCCESS"
    if raw_status == "partial_success":
        return "PARTIAL_SUCCESS"
    return "ACTIVE"


def recover_stale_running_jobs(db: Session, max_age_minutes: int = 15) -> int:
    """Marque comme 'interrupted' les jobs restés bloqués à 'running' après un redémarrage."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=max(1, max_age_minutes))
    stale_jobs = (
        db.execute(select(ScrapingJob).where(ScrapingJob.status == "running"))
        .scalars()
        .all()
    )
    recovered = 0
    for j in stale_jobs:
        lock = get_source_lock(j.source)
        if lock.locked():
            continue
        started_dt = (
            j.started_at.replace(tzinfo=timezone.utc)
            if j.started_at.tzinfo is None
            else j.started_at.astimezone(timezone.utc)
        )
        if started_dt <= cutoff or j.finished_at is None:
            j.status = "interrupted"
            j.finished_at = datetime.now(timezone.utc)
            j.errors = j.errors or "Collecte interrompue (redémarrage processus ou timeout)."
            recovered += 1
    if recovered:
        db.commit()
    return recovered


def run_scraping_job(
    db: Session,
    source: str,
    target_url: Optional[str] = None,
    max_pages: int = 1,
    incremental: bool = False,
) -> ScrapingJob:
    lock = get_source_lock(source)
    acquired = lock.acquire(blocking=False)
    if not acquired:
        raise RuntimeError(
            f"Une collecte est déjà en cours pour la source '{source}'. Exécution simultanée refusée."
        )

    started_at = datetime.now(timezone.utc)
    started_mono = time.monotonic()
    job = ScrapingJob(
        source=source,
        status="running",
        started_at=started_at,
        products_collected=0,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    try:
        cfg = get_settings()
        scraper_kwargs = {
            "timeout_sec": cfg.scraper_request_timeout_sec,
            "min_delay_sec": cfg.scraper_min_delay_sec,
            "max_retries": cfg.scraper_max_retries,
        }
        if source == "amazon":
            scraper = AmazonScraper(**scraper_kwargs)
        elif source == "jumia":
            scraper = JumiaScraper(**scraper_kwargs)
        elif source == "ultrapc":
            scraper = UltraPCScraper(**scraper_kwargs)
        elif source == "authorized_catalog":
            scraper = AuthorizedSourceScraper(**scraper_kwargs)
        else:
            raise ValueError(f"Source inconnue: {source}")

        if source == "jumia":
            result: ScrapeResult = scraper.scrape(
                target_url=target_url,
                max_pages=max_pages,
                fetch_reviews=not incremental,
            )
        else:
            result = scraper.scrape(target_url=target_url, max_pages=max_pages)

        persisted_count = 0
        prices_detected = 0
        price_changes = 0
        prices_unchanged = 0
        latest_change_at: Optional[datetime] = None

        for item in result.products:
            product = upsert_product(
                db=db,
                name=item.name,
                brand=item.brand,
                model_ref=item.model_ref,
                category=normalize_category(item.category),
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
            had_existing_price = (
                db.execute(
                    select(PriceHistory.id)
                    .where(
                        PriceHistory.product_id == product.id,
                        PriceHistory.seller_id == seller.id,
                        PriceHistory.verification_status == item.verification_status,
                    )
                    .limit(1)
                ).scalar_one_or_none()
                is not None
            )
            entry, created = record_price_snapshot(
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
            prices_detected += 1
            if created:
                if had_existing_price:
                    price_changes += 1
                if latest_change_at is None or entry.collected_at > latest_change_at:
                    latest_change_at = entry.collected_at
            else:
                prices_unchanged += 1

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

        finished_at = datetime.now(timezone.utc)
        duration_sec = round(time.monotonic() - started_mono, 2)
        job.status = result.status
        job.products_collected = persisted_count
        job.errors = "\n".join(result.errors) if result.errors else None
        job.finished_at = finished_at
        db.commit()
        db.refresh(job)

        enabled, _, _ = cfg.get_source_schedule(source)
        monitor_status = _map_monitor_status(
            job.status,
            enabled=enabled,
            is_executable=(source != "amazon"),
            is_running_now=False,
        )
        prev_source_meta = get_source_metrics(source)
        record_source_and_job_metrics(
            source=source,
            job_id=job.id,
            metrics={
                "monitor_status": monitor_status,
                "duration_seconds": duration_sec,
                "products_examined": max(result.examined_count, persisted_count + result.rejected_count),
                "prices_detected": prices_detected,
                "price_changes": price_changes,
                "prices_unchanged": prices_unchanged,
                "rejected_count": result.rejected_count,
                "error_count": len(result.errors),
                "http_status": result.http_status,
                "last_checked_at": finished_at.isoformat(),
                "last_changed_at": (
                    latest_change_at.isoformat()
                    if latest_change_at is not None
                    else prev_source_meta.get("last_changed_at")
                ),
            },
        )
        return job

    except Exception as exc:
        logger.exception("Erreur lors du job de collecte '%s'", source)
        db.rollback()
        finished_at = datetime.now(timezone.utc)
        duration_sec = round(time.monotonic() - started_mono, 2)
        failed_job = db.get(ScrapingJob, job.id) or job
        failed_job.status = "failed"
        failed_job.errors = f"{type(exc).__name__}: échec de l'exécution du job de collecte."
        failed_job.finished_at = finished_at
        db.add(failed_job)
        db.commit()
        db.refresh(failed_job)

        prev_source_meta = get_source_metrics(source)
        record_source_and_job_metrics(
            source=source,
            job_id=failed_job.id,
            metrics={
                "monitor_status": "ERROR",
                "duration_seconds": duration_sec,
                "products_examined": 0,
                "prices_detected": 0,
                "price_changes": 0,
                "prices_unchanged": 0,
                "rejected_count": 0,
                "error_count": 1,
                "last_checked_at": finished_at.isoformat(),
                "last_changed_at": prev_source_meta.get("last_changed_at"),
            },
        )
        return failed_job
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


def list_scraping_jobs_enriched(db: Session, limit: int = 25) -> List[ScrapingJobOut]:
    jobs = list_scraping_jobs(db, limit=limit)
    results: List[ScrapingJobOut] = []
    for j in jobs:
        meta = get_job_metrics(j.id)
        duration = meta.get("duration_seconds")
        if duration is None and j.finished_at and j.started_at:
            s_dt = j.started_at.replace(tzinfo=timezone.utc) if j.started_at.tzinfo is None else j.started_at.astimezone(timezone.utc)
            f_dt = j.finished_at.replace(tzinfo=timezone.utc) if j.finished_at.tzinfo is None else j.finished_at.astimezone(timezone.utc)
            duration = round(max(0.0, (f_dt - s_dt).total_seconds()), 2)
        results.append(
            ScrapingJobOut(
                id=j.id,
                source=j.source,
                status=j.status,
                monitor_status=meta.get("monitor_status")
                or _map_monitor_status(
                    j.status,
                    enabled=True,
                    is_executable=(j.source != "amazon"),
                    is_running_now=(j.status == "running"),
                ),
                started_at=j.started_at,
                finished_at=j.finished_at,
                duration_seconds=duration,
                products_collected=j.products_collected,
                products_examined=meta.get("products_examined"),
                prices_detected=meta.get("prices_detected"),
                price_changes=meta.get("price_changes"),
                prices_unchanged=meta.get("prices_unchanged"),
                rejected_count=meta.get("rejected_count"),
                error_count=meta.get("error_count", 1 if j.errors else 0),
                errors=j.errors,
            )
        )
    return results


def get_data_sources_status(
    db: Session, next_runs_map: Optional[Dict[str, Optional[datetime]]] = None
) -> List[DataSourceStatusOut]:
    cfg = get_settings()
    amazon_configured = bool(
        os.getenv("AMAZON_PAAPI_ACCESS_KEY") and os.getenv("AMAZON_PAAPI_SECRET_KEY")
    )

    sources_meta = [
        {
            "id": "jumia",
            "name": "Jumia Maroc (Catalogue & Avis Vérifiés)",
            "platform": "Jumia",
            "base_url": "https://www.jumia.ma",
            "automation_policy": "robots.txt autorise la collecte (<200 req/min) avec User-Agent identifié · Planification 5 min (1 page incrémentale) · Arrêt sur challenge anti-bot",
            "scraper_mode": "JumiaScraper (Requests + BeautifulSoup4)",
            "is_executable": True,
            "notes": "Collecte les prix réels en MAD, SKUs et avis vérifiés ; détection différentielle sans doublon si prix inchangé.",
        },
        {
            "id": "ultrapc",
            "name": "UltraPC Maroc (Matériel Informatique)",
            "platform": "UltraPC",
            "base_url": "https://www.ultrapc.ma",
            "automation_policy": "Catalogue PrestaShop public autorisé par robots.txt · Planification 5 min (1 page incrémentale)",
            "scraper_mode": "UltraPCScraper (Requests + BeautifulSoup4)",
            "is_executable": True,
            "notes": "Prix réels en MAD depuis ultrapc.ma ; aucun avis client textuel disponible sur cette source.",
        },
        {
            "id": "authorized_catalog",
            "name": "Books to Scrape (Catalogue Public GBP)",
            "platform": "BooksToScrape",
            "base_url": "https://books.toscrape.com",
            "automation_policy": "Source ouverte publique dédiée à l'expérimentation scraping (devise GBP, planification configurable 15 min)",
            "scraper_mode": "AuthorizedSourceScraper (Playwright / BeautifulSoup4)",
            "is_executable": True,
            "notes": "Devise réelle GBP conservée sans taux de change fictif ; source académique de référence.",
        },
        {
            "id": "amazon",
            "name": "Amazon (FR / EU Catalogue)",
            "platform": "Amazon",
            "base_url": "https://www.amazon.fr",
            "automation_policy": "API officielle PA-API 5.0 signée requise · Aucun scraping HTML non autorisé",
            "scraper_mode": "AmazonScraper (PA-API officielle requise)",
            "is_executable": False,
            "notes": "BLOCKED par politique ToS tant que le client PA-API 5.0 officiel signé n'est pas configuré.",
        },
    ]

    output: List[DataSourceStatusOut] = []
    for meta in sources_meta:
        src_id = meta["id"]
        enabled, interval_sec, _ = cfg.get_source_schedule(src_id)
        if src_id == "amazon" and amazon_configured:
            # PA-API signée non implémentée dans ce dépôt : reste explicitement bloquée
            enabled = False

        last_job = db.execute(
            select(ScrapingJob)
            .where(ScrapingJob.source == src_id)
            .order_by(ScrapingJob.started_at.desc(), ScrapingJob.id.desc())
            .limit(1)
        ).scalar_one_or_none()

        is_running_now = get_source_lock(src_id).locked()
        if is_running_now:
            conn_status = "running"
        elif last_job:
            if last_job.status == "completed":
                conn_status = "ready"
            elif last_job.status in (
                "blocked_policy",
                "source_unavailable",
                "failed",
                "running",
                "partial_success",
                "rate_limited",
                "interrupted",
            ):
                conn_status = last_job.status
            else:
                conn_status = "configured"
        else:
            conn_status = "blocked_policy" if not meta["is_executable"] else "configured"

        src_metrics = get_source_metrics(src_id)
        last_checked_raw = src_metrics.get("last_checked_at")
        last_checked_dt = _to_utc(
            datetime.fromisoformat(last_checked_raw)
            if last_checked_raw
            else (last_job.finished_at or last_job.started_at if last_job else None)
        )
        last_changed_raw = src_metrics.get("last_changed_at")
        last_changed_dt = _to_utc(datetime.fromisoformat(last_changed_raw)) if last_changed_raw else None
        if last_changed_dt is None:
            last_changed_dt = _to_utc(
                db.execute(
                    select(func.max(PriceHistory.collected_at)).where(
                        PriceHistory.source == src_id,
                        PriceHistory.verification_status == "verified",
                    )
                ).scalar_one_or_none()
            )

        ref_ts = last_checked_dt or (last_job.finished_at if last_job else None)
        is_stale, age_seconds = compute_staleness(ref_ts)

        monitor_status = _map_monitor_status(
            last_job.status if last_job else None,
            enabled=enabled,
            is_executable=meta["is_executable"],
            is_running_now=is_running_now,
        )

        output.append(
            DataSourceStatusOut(
                id=src_id,
                name=meta["name"],
                platform=meta["platform"],
                base_url=meta["base_url"],
                automation_policy=meta["automation_policy"],
                scraper_mode=meta["scraper_mode"],
                is_executable=meta["is_executable"],
                enabled=enabled,
                connection_status=conn_status,
                monitor_status=monitor_status,
                interval_seconds=interval_sec,
                last_collected_at=last_job.finished_at if last_job else None,
                last_checked_at=last_checked_dt,
                last_changed_at=last_changed_dt,
                next_run_at=(next_runs_map or {}).get(src_id),
                stale=is_stale,
                data_age_seconds=age_seconds,
                products_scraped=last_job.products_collected if last_job else 0,
                products_examined=int(src_metrics.get("products_examined", last_job.products_collected if last_job else 0)),
                prices_changed=int(src_metrics.get("price_changes", 0)),
                prices_unchanged=int(src_metrics.get("prices_unchanged", 0)),
                rejected_count=int(src_metrics.get("rejected_count", 0)),
                error_count=int(src_metrics.get("error_count", 1 if (last_job and last_job.errors) else 0)),
                duration_seconds=src_metrics.get("duration_seconds"),
                last_job_status=last_job.status if last_job else None,
                notes=meta["notes"],
            )
        )
    return output


def get_dashboard_refresh_status(
    db: Session,
    next_runs_map: Optional[Dict[str, Optional[datetime]]] = None,
    scheduler_running: bool = False,
) -> DashboardRefreshStatusOut:
    cfg = get_settings()
    sources = get_data_sources_status(db, next_runs_map=next_runs_map)

    active_sources = sum(1 for s in sources if s.monitor_status in ("ACTIVE", "SUCCESS", "RUNNING", "PARTIAL_SUCCESS"))
    unavailable_sources = sum(1 for s in sources if s.monitor_status in ("ERROR", "RATE_LIMITED"))
    blocked_sources = sum(1 for s in sources if s.monitor_status == "BLOCKED")
    disabled_sources = sum(1 for s in sources if s.monitor_status == "DISABLED")

    check_dates = [_to_utc(s.last_checked_at) for s in sources if s.last_checked_at is not None]
    last_collection_at = max(check_dates) if check_dates else None

    last_price_change_at = _to_utc(
        db.execute(
            select(func.max(PriceHistory.collected_at)).where(
                PriceHistory.verification_status == "verified"
            )
        ).scalar_one_or_none()
    )

    next_dates = [_to_utc(s.next_run_at) for s in sources if s.next_run_at is not None]
    next_scheduled_run_at = min(next_dates) if next_dates else None

    verified_count = int(
        db.execute(
            select(func.count(func.distinct(Product.id))).join(
                PriceHistory, PriceHistory.product_id == Product.id
            ).where(PriceHistory.verification_status == "verified")
        ).scalar_one()
        or 0
    )

    all_metrics = get_all_source_metrics()
    prices_changed = sum(int(m.get("price_changes", 0)) for m in all_metrics.values())
    prices_unchanged = sum(int(m.get("prices_unchanged", 0)) for m in all_metrics.values())
    collection_errors = sum(int(s.error_count) for s in sources)
    rejected_records = sum(int(s.rejected_count) for s in sources)

    # Calcul des observations stale sur les produits suivis
    latest_rows = db.execute(
        select(PriceHistory.product_id, func.max(PriceHistory.collected_at))
        .where(PriceHistory.verification_status == "verified")
        .group_by(PriceHistory.product_id)
    ).all()
    stale_obs = sum(1 for _pid, ts in latest_rows if compute_staleness(ts, cfg.stale_observation_hours)[0])

    return DashboardRefreshStatusOut(
        server_time=datetime.now(timezone.utc),
        scheduler_running=scheduler_running,
        scrape_interval_seconds=max(60, int(cfg.scrape_interval_seconds)),
        recommended_poll_seconds=30,
        last_collection_at=last_collection_at,
        last_price_change_at=last_price_change_at,
        next_scheduled_run_at=next_scheduled_run_at,
        active_sources_count=active_sources,
        unavailable_sources_count=unavailable_sources,
        blocked_sources_count=blocked_sources,
        disabled_sources_count=disabled_sources,
        products_verified_count=verified_count,
        prices_changed_count=prices_changed,
        prices_unchanged_count=prices_unchanged,
        collection_errors_count=collection_errors,
        rejected_records_count=rejected_records,
        stale_observations_count=stale_obs,
        stale_threshold_hours=cfg.stale_observation_hours,
        sources=sources,
    )
