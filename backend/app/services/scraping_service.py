from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.categories import normalize_category
from app.core.clock import as_utc, utc_now
from app.core.config import get_settings
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.scraping_job import ScrapingJob
from app.schemas import DashboardRefreshStatusOut, DataSourceStatusOut, ScrapingJobOut
from app.scrapers import (
    AmazonScraper,
    AuthorizedSourceScraper,
    CancelledByWatchdog,
    JumiaScraper,
    ScrapeResult,
    UltraPCScraper,
)
from app.services import job_runtime, verification_service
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
    runtime_state: Optional[Dict[str, Any]] = None,
) -> str:
    # Un verrou mémoire seul ne prouve pas qu'une collecte avance : un thread
    # bloqué conserve son verrou. Le heartbeat fait donc autorité.
    if runtime_state and runtime_state.get("state") in ("STALLED", "ORPHANED"):
        return "STALLED"
    if runtime_state and runtime_state.get("state") == "RUNNING":
        return "RUNNING"
    if raw_status == "running":
        return "STALLED"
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
    """Récupère uniquement les jobs dont l'exécuteur est mort.

    La vérification du registre permet de ne jamais qualifier un job vivant
    d'``INTERRUPTED``, y compris quand la récupération est lancée depuis un
    autre processus que celui qui exécute la collecte.
    """

    return job_runtime.recover_stale_running_jobs(
        db,
        max_age_minutes=max_age_minutes,
        is_source_locked=lambda source: get_source_lock(source).locked(),
    )


def run_scraping_job(
    db: Session,
    source: str,
    target_url: Optional[str] = None,
    max_pages: int = 1,
    incremental: bool = False,
    deadline_sec: Optional[float] = None,
    cancel_event: Optional[threading.Event] = None,
    start_page: Optional[int] = None,
) -> ScrapingJob:
    """Exécute une collecte avec timeout global et annulation coopérative.

    Le verrou de source reste détenu jusqu'au ``finally`` du thread qui l'a pris :
    le watchdog demande seulement l'annulation, il ne libère jamais ce verrou.
    """

    lock = get_source_lock(source)
    acquired = lock.acquire(blocking=False)
    if not acquired:
        raise RuntimeError(
            f"Une collecte est déjà en cours pour la source '{source}'. Exécution simultanée refusée."
        )

    cfg = get_settings()
    timeout_sec = float(
        deadline_sec if deadline_sec is not None else getattr(cfg, "scraper_job_timeout_sec", 600.0)
    )
    timeout_sec = max(1.0, timeout_sec)
    cancel_event = cancel_event or threading.Event()
    deadline_at = utc_now() + timedelta(seconds=timeout_sec)

    started_at = utc_now()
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

    job_runtime.register_job(job.id, source, deadline_at)
    job_runtime.update_job_columns(
        db,
        job.id,
        {
            "status": "running",
            "owner_pid": os.getpid(),
            "started_at": started_at,
            "heartbeat_at": started_at,
            "deadline_at": deadline_at,
            "products_examined": 0,
        },
    )

    try:
        job_runtime.heartbeat(job.id, "init")
        scraper_kwargs = {
            "timeout_sec": cfg.scraper_request_timeout_sec,
            "min_delay_sec": cfg.scraper_min_delay_sec,
            "max_retries": cfg.scraper_max_retries,
            "cancel_event": cancel_event,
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

        # Rotation de couverture : optionnelle, jamais agressive par défaut.
        resolved_start_page = start_page or 1
        if start_page is None and getattr(cfg, "scraper_page_rotation_enabled", False):
            previous_runs = db.execute(
                select(func.count(ScrapingJob.id)).where(ScrapingJob.source == source)
            ).scalar_one()
            resolved_start_page = (int(previous_runs) % max(1, int(max_pages))) + 1

        job_runtime.heartbeat(job.id, "fetch")
        scrape_kwargs: Dict[str, Any] = {
            "target_url": target_url,
            "max_pages": max_pages,
            "start_page": resolved_start_page,
        }
        if source == "jumia":
            scrape_kwargs["fetch_reviews"] = not incremental
        elif source == "authorized_catalog" and getattr(cfg, "scraper_use_playwright", False):
            scrape_kwargs["use_playwright"] = True
        # N'envoyer que les arguments réellement acceptés (scrapers de test inclus).
        import inspect as pyinspect

        accepted = pyinspect.signature(scraper.scrape).parameters
        result: ScrapeResult = scraper.scrape(
            **{k: v for k, v in scrape_kwargs.items() if k in accepted}
        )
        job_runtime.heartbeat(job.id, "validate")

        persisted_count = 0
        prices_detected = 0
        price_changes = 0
        prices_unchanged = 0
        verification_writes = 0
        verification_ready = verification_service.is_enabled(db)
        if not verification_ready:
            logger.warning(
                "Table verification_observations absente : les vérifications ne sont pas "
                "persistées en Neon. Appliquer la migration additive approuvée."
            )
        latest_change_at: Optional[datetime] = None

        for index, item in enumerate(result.products, start=1):
            if cancel_event.is_set():
                raise CancelledByWatchdog(
                    "Annulation coopérative pendant la validation des produits."
                )
            if index % 10 == 0:
                job_runtime.heartbeat(job.id, f"persist:{index}")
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
            last_price_row = db.execute(
                select(PriceHistory.price, PriceHistory.collected_at)
                .where(
                    PriceHistory.product_id == product.id,
                    PriceHistory.seller_id == seller.id,
                    PriceHistory.verification_status == item.verification_status,
                )
                .order_by(PriceHistory.collected_at.desc(), PriceHistory.id.desc())
                .limit(1)
            ).first()
            had_existing_price = last_price_row is not None
            previous_price = float(last_price_row[0]) if last_price_row is not None else None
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

            # Trace de vérification persistée même pour un prix inchangé.
            if verification_service.record_observation(
                db=db,
                product_id=product.id,
                seller_id=seller.id,
                source=source,
                checked_at=item.collected_at,
                observed_at=entry.collected_at,
                price=item.price,
                previous_price=previous_price,
                currency=item.currency,
                availability=item.availability,
                verification_status=item.verification_status,
                source_url=item.source_url,
                source_status=result.status,
                job_id=job.id,
            ) is not None:
                verification_writes += 1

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

        finished_at = utc_now()
        duration_sec = round(time.monotonic() - started_mono, 2)
        raw_status = (result.status or "completed").strip().lower()
        notes = list(result.errors)
        if not verification_ready:
            notes.append(
                "Vérifications non persistées en Neon : migration additive en attente d'approbation."
            )
        if raw_status == "completed" and not result.errors and verification_ready:
            final_status = "completed"
        elif raw_status in ("completed", "partial_success"):
            final_status = "partial_success"
        else:
            final_status = raw_status
        job.status = final_status
        job.products_collected = persisted_count
        job.errors = "\n".join(notes) if notes else None
        job.finished_at = finished_at
        db.commit()
        db.refresh(job)
        job_runtime.update_job_columns(
            db,
            job.id,
            {
                "status": final_status,
                "finished_at": finished_at,
                "heartbeat_at": finished_at,
                "products_examined": max(result.examined_count, persisted_count + result.rejected_count),
                "prices_detected": prices_detected,
                "price_changes": price_changes,
                "prices_unchanged": prices_unchanged,
                "rejected_count": result.rejected_count,
                "verification_writes": verification_writes,
                "last_checked_at": finished_at,
                "pages_visited": result.pages_visited,
            },
        )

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
                "verification_writes": verification_writes,
                "pages_visited": result.pages_visited,
                "start_page": resolved_start_page,
                "verification_persisted": verification_ready,
                "last_checked_at": finished_at.isoformat(),
                "last_changed_at": (
                    latest_change_at.isoformat()
                    if latest_change_at is not None
                    else prev_source_meta.get("last_changed_at")
                ),
            },
        )
        return job

    except CancelledByWatchdog as exc:
        db.rollback()
        finished_at = utc_now()
        failed_job = db.get(ScrapingJob, job.id) or job
        failed_job.status = "interrupted"
        failed_job.errors = str(exc)
        failed_job.finished_at = finished_at
        db.commit()
        db.refresh(failed_job)
        job_runtime.update_job_columns(
            db,
            job.id,
            {"status": "interrupted", "finished_at": finished_at, "heartbeat_at": finished_at},
        )
        record_source_and_job_metrics(
            source=source,
            job_id=job.id,
            metrics={
                "monitor_status": "STALLED",
                "duration_seconds": round(time.monotonic() - started_mono, 2),
                "products_examined": 0,
                "prices_detected": 0,
                "price_changes": 0,
                "prices_unchanged": 0,
                "rejected_count": 0,
                "error_count": 1,
                "last_checked_at": finished_at.isoformat(),
                "verification_persisted": verification_ready if "verification_ready" in locals() else False,
            },
        )
        logger.warning("Job #%s interrompu proprement : %s", job.id, exc)
        return failed_job
    except Exception as exc:
        logger.exception("Erreur lors du job de collecte '%s'", source)
        db.rollback()
        finished_at = utc_now()
        failed_job = db.get(ScrapingJob, job.id) or job
        failed_job.status = "failed"
        failed_job.errors = f"{type(exc).__name__}: échec de l'exécution du job de collecte."
        failed_job.finished_at = finished_at
        db.add(failed_job)
        db.commit()
        db.refresh(failed_job)
        job_runtime.update_job_columns(
            db,
            job.id,
            {"status": "failed", "finished_at": finished_at, "heartbeat_at": finished_at},
        )

        prev_source_meta = get_source_metrics(source)
        record_source_and_job_metrics(
            source=source,
            job_id=failed_job.id,
            metrics={
                "monitor_status": "ERROR",
                "duration_seconds": round(time.monotonic() - started_mono, 2),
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
        # Le verrou n'est relâché que par le thread qui l'a acquis et qui a
        # terminé ses écritures. Aucun watchdog ne le libère à sa place.
        job_runtime.unregister_job(job.id)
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
            "scraper_mode": "AuthorizedSourceScraper (Requests + BeautifulSoup4)",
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

        runtime = job_runtime.source_runtime_state(src_id)
        runtime_state = (runtime or {}).get("state")
        is_running_now = runtime_state == "RUNNING"
        if runtime_state == "STALLED":
            conn_status = "stalled"
        elif runtime_state == "ORPHANED":
            conn_status = "orphaned"
        elif is_running_now:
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
        # Priorité à la trace persistée dans Neon ; le cache mémoire n'est qu'un
        # secours transitoire et ne doit jamais inventer une vérification réussie.
        verified_check = verification_service.latest_checked_at(db, src_id)
        last_checked_raw = src_metrics.get("last_checked_at")
        last_checked_dt = verified_check or _to_utc(
            datetime.fromisoformat(last_checked_raw)
            if last_checked_raw
            else (last_job.finished_at if last_job and last_job.finished_at else None)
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
            runtime_state=runtime,
        )
        scraper_mode = meta["scraper_mode"]
        if src_id == "authorized_catalog" and getattr(cfg, "scraper_use_playwright", False):
            scraper_mode = "AuthorizedSourceScraper (Playwright activé + BeautifulSoup4)"

        # Dernier succès réel : le job doit être terminé ET ne pas être une erreur.
        last_success_row = db.execute(
            select(func.max(ScrapingJob.finished_at)).where(
                ScrapingJob.source == src_id,
                ScrapingJob.status == "completed",
            )
        ).scalar_one_or_none()

        output.append(
            DataSourceStatusOut(
                id=src_id,
                name=meta["name"],
                platform=meta["platform"],
                base_url=meta["base_url"],
                automation_policy=meta["automation_policy"],
                scraper_mode=scraper_mode,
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
                last_started_at=_to_utc(last_job.started_at) if last_job else None,
                last_finished_at=_to_utc(last_job.finished_at) if last_job else None,
                last_success_at=_to_utc(last_success_row),
                active_job_id=(runtime or {}).get("job_id"),
                heartbeat_at=(runtime or {}).get("heartbeat_at"),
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
    unavailable_sources = sum(1 for s in sources if s.monitor_status in ("ERROR", "RATE_LIMITED", "STALLED", "ORPHANED"))
    blocked_sources = sum(1 for s in sources if s.monitor_status == "BLOCKED")
    disabled_sources = sum(1 for s in sources if s.monitor_status == "DISABLED")

    # Toutes les dates de cycle viennent de Neon — jamais du fichier temporaire.
    finished_dates = [_to_utc(s.last_finished_at) for s in sources if s.last_finished_at is not None]
    last_collection_at = max(finished_dates) if finished_dates else None
    success_dates = [_to_utc(s.last_success_at) for s in sources if s.last_success_at is not None]
    last_success_at = max(success_dates) if success_dates else None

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

    # Statistiques cumulatives : issues des colonnes de jobs en base lorsqu'elles
    # existent (après migration), sinon explicitement à zéro plutôt que de
    # présenter le compteur du dernier cycle comme un total.
    from app.core.schema_extra import table_columns

    job_columns = table_columns(db, "scraping_jobs")
    verification_ready = verification_service.is_enabled(db)
    if "price_changes" in job_columns:
        totals = db.execute(
            text(
                "SELECT COALESCE(SUM(price_changes),0), COALESCE(SUM(prices_unchanged),0) "
                "FROM scraping_jobs"
            )
        ).one()
        prices_changed, prices_unchanged = int(totals[0] or 0), int(totals[1] or 0)
    elif verification_ready:
        from app.core.schema_extra import verification_observations as vo

        rows = db.execute(
            select(vo.c.comparison_result, func.count()).group_by(vo.c.comparison_result)
        ).all()
        counts = {str(r[0]): int(r[1] or 0) for r in rows}
        prices_changed, prices_unchanged = counts.get("changed", 0), counts.get("unchanged", 0)
    else:
        prices_changed, prices_unchanged = 0, 0
    collection_errors = sum(int(s.error_count) for s in sources)
    rejected_records = sum(int(s.rejected_count) for s in sources)

    threshold = utc_now() - timedelta(hours=max(1, int(cfg.stale_observation_hours)))
    stale_obs = int(
        db.execute(
            select(func.count(PriceHistory.id)).where(
                PriceHistory.verification_status == "verified",
                PriceHistory.collected_at < threshold,
            )
        ).scalar_one()
        or 0
    )
    latest_rows = db.execute(
        select(PriceHistory.product_id, func.max(PriceHistory.collected_at))
        .where(PriceHistory.verification_status == "verified")
        .group_by(PriceHistory.product_id)
    ).all()
    stale_products = sum(1 for _pid, ts in latest_rows if _to_utc(ts) and _to_utc(ts) < threshold)

    return DashboardRefreshStatusOut(
        server_time=utc_now(),
        scheduler_running=scheduler_running,
        scrape_interval_seconds=max(60, int(cfg.scrape_interval_seconds)),
        recommended_poll_seconds=15,
        last_collection_at=last_collection_at,
        last_successful_collection_at=last_success_at,
        last_job_finished_at=last_collection_at,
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
        stale_products_count=stale_products,
        stale_threshold_hours=cfg.stale_observation_hours,
        verification_persistence_enabled=verification_ready,
        watchdog_running=job_runtime.watchdog_is_running(),
        sources=sources,
    )
