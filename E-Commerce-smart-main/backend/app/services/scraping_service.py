from __future__ import annotations

import inspect as pyinspect
import json
import logging
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.categories import normalize_category
from app.core.clock import as_utc, utc_now
from app.core.config import get_settings
from app.core.schema_extra import table_columns
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.scraping_job import ScrapingJob
from app.schemas import (
    DashboardRefreshStatusOut,
    DataSourceStatusOut,
    ScrapingJobDetailOut,
    ScrapingJobEventOut,
    ScrapingJobOut,
    ScrapingJobProgressOut,
)
from app.scrapers import (
    AmazonScraper,
    CancelledByWatchdog,
    JumiaScraper,
    ScrapeResult,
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
from app.services.realtime_events import event_bus
from app.services.review_service import add_review_if_new

logger = logging.getLogger("smart_ecommerce.scraping_service")

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SCRAPED_DATA_DIR = _PROJECT_ROOT / "data" / "scraped"


def format_job_token(job_id: Any) -> str:
    raw = str(job_id).strip()
    if raw.isdigit():
        return f"job{raw}"
    return raw


def serialize_scraped_product_for_json(item: Any) -> Dict[str, Any]:
    if isinstance(item, dict):
        name = str(item.get("name") or "").strip()
        price = item.get("price")
        currency = str(item.get("currency") or "MAD").strip()
        url = str(item.get("url") or item.get("source_url") or item.get("website_url") or "").strip()
        image = item.get("image") or item.get("image_url")
        availability = str(item.get("availability") or "unverified").strip()
        extracted_at = item.get("extracted_at") or item.get("collected_at")
    else:
        name = str(getattr(item, "name", "") or "").strip()
        price = getattr(item, "price", None)
        currency = str(getattr(item, "currency", "MAD") or "MAD").strip()
        url = str(
            getattr(item, "source_url", None)
            or getattr(item, "website_url", None)
            or getattr(item, "url", "")
            or ""
        ).strip()
        image = getattr(item, "image_url", None) or getattr(item, "image", None)
        availability = str(getattr(item, "availability", "unverified") or "unverified").strip()
        extracted_at = getattr(item, "collected_at", None) or getattr(item, "extracted_at", None)

    try:
        price_val: Optional[float] = float(price) if price is not None else None
    except (ValueError, TypeError):
        price_val = None

    if isinstance(extracted_at, (datetime, date)):
        extracted_str = extracted_at.isoformat()
    elif extracted_at:
        extracted_str = str(extracted_at)
    else:
        extracted_str = utc_now().isoformat()

    return {
        "name": name,
        "price": price_val,
        "currency": currency,
        "url": url,
        "image": str(image) if image else None,
        "availability": availability,
        "extracted_at": extracted_str,
    }


def export_scraped_results_to_json(
    job_id: Any,
    source: str,
    status: str,
    products: List[Any],
    errors: Optional[List[str]] = None,
    scraped_at: Optional[datetime] = None,
    output_dir: Optional[Union[str, Path]] = None,
) -> Path:
    """Sauvegarde automatiquement les résultats d'un job de scraping en fichier JSON.

    Emplacement : data/scraped/{site}_{date}_{job_id}.json
    Garantit l'encodage UTF-8, indentation à 2 espaces, pas d'écrasement des anciens
    fichiers, et aucune fuite de variables d'environnement ou secrets.
    """
    out_dir = Path(output_dir) if output_dir is not None else DEFAULT_SCRAPED_DATA_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    dt = scraped_at or utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    date_str = dt.strftime("%Y-%m-%d")
    scraped_at_iso = dt.isoformat()

    site_str = str(source).strip().lower().replace(" ", "_")
    job_token = format_job_token(job_id)
    base_filename = f"{site_str}_{date_str}_{job_token}.json"

    target_path = out_dir / base_filename
    if target_path.exists():
        counter = 1
        stem = f"{site_str}_{date_str}_{job_token}"
        while target_path.exists():
            target_path = out_dir / f"{stem}_{counter}.json"
            counter += 1

    serialized_products = [serialize_scraped_product_for_json(p) for p in (products or [])]
    clean_errors = [str(err) for err in (errors or [])]

    payload: Dict[str, Any] = {
        "site": site_str,
        "source": site_str,
        "scraped_at": scraped_at_iso,
        "date": date_str,
        "status": str(status),
        "products_count": len(serialized_products),
        "products": serialized_products,
        "errors": clean_errors,
    }

    with open(target_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    logger.info("Données scrapées exportées avec succès en JSON : %s", target_path)
    return target_path


# Verrou par source pour empêcher l'exécution simultanée sur une même plateforme
_SOURCE_LOCKS: Dict[str, threading.Lock] = {
    "amazon": threading.Lock(),
    "jumia": threading.Lock(),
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


def _build_counters_snapshot(
    *,
    products_examined: int = 0,
    prices_detected: int = 0,
    price_changes: int = 0,
    prices_unchanged: int = 0,
    rejected_count: int = 0,
    verification_writes: int = 0,
    pages_visited: int = 0,
) -> Dict[str, int]:
    return {
        "products_examined": int(products_examined),
        "prices_detected": int(prices_detected),
        "price_changes": int(price_changes),
        "prices_unchanged": int(prices_unchanged),
        "rejected_count": int(rejected_count),
        "verification_writes": int(verification_writes),
        "pages_visited": int(pages_visited),
    }


def _progress_dict(current: int, total: Optional[int], measurable: bool) -> Dict[str, Any]:
    if not measurable or not total or total <= 0:
        return {"current": int(current), "total": None, "measurable": False, "pct": None}
    bounded = min(int(current), int(total))
    pct = round((bounded * 100.0) / float(total), 1)
    return {"current": bounded, "total": int(total), "measurable": True, "pct": pct}


def _acquire_source_lock_and_guard(db: Session, source: str) -> threading.Lock:
    if source not in ("amazon", "jumia"):
        raise ValueError(f"Source inconnue: {source}")

    lock = get_source_lock(source)
    acquired = lock.acquire(blocking=False)
    if not acquired:
        runtime = job_runtime.source_runtime_state(source)
        active_id = (runtime or {}).get("job_id")
        suffix = f" (job #{active_id})" if active_id else ""
        raise RuntimeError(
            f"Une collecte est déjà en cours pour la source '{source}'{suffix}. Exécution simultanée refusée."
        )

    try:
        # Vérifier aussi les jobs marqués 'running' en base (ex. autre worker ou redémarrage récent).
        running_rows = db.execute(
            select(ScrapingJob)
            .where(ScrapingJob.source == source, ScrapingJob.status == "running")
            .order_by(ScrapingJob.started_at.desc(), ScrapingJob.id.desc())
        ).scalars().all()
        if running_rows:
            recover_stale_running_jobs(db, max_age_minutes=15)
            still_running = db.execute(
                select(ScrapingJob)
                .where(ScrapingJob.source == source, ScrapingJob.status == "running")
                .order_by(ScrapingJob.started_at.desc(), ScrapingJob.id.desc())
                .limit(1)
            ).scalar_one_or_none()
            if still_running is not None:
                raise RuntimeError(
                    f"Une collecte est déjà active en base pour '{source}' (job #{still_running.id})."
                )
        return lock
    except Exception:
        lock.release()
        raise


def _create_running_job_row(
    db: Session,
    source: str,
    started_at: datetime,
    deadline_at: datetime,
) -> ScrapingJob:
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
            "prices_detected": 0,
            "price_changes": 0,
            "prices_unchanged": 0,
            "rejected_count": 0,
            "verification_writes": 0,
            "pages_visited": 0,
        },
    )
    counters = _build_counters_snapshot()
    event_bus.publish(
        job_id=job.id,
        event_type="job_created",
        source=source,
        status="running",
        monitor_status="RUNNING",
        activity=f"Job #{job.id} créé pour la source {source}",
        counters=counters,
        progress=_progress_dict(0, None, False),
        data={"started_at": started_at.isoformat()},
        timestamp=started_at,
        db=db,
    )
    db.commit()
    return job


def _execute_job_body(
    *,
    db: Session,
    job: ScrapingJob,
    source: str,
    lock: threading.Lock,
    started_at: datetime,
    started_mono: float,
    target_url: Optional[str] = None,
    max_pages: int = 1,
    incremental: bool = False,
    cancel_event: Optional[threading.Event] = None,
    start_page: Optional[int] = None,
) -> ScrapingJob:
    cfg = get_settings()
    cancel_event = cancel_event or threading.Event()
    verification_ready = False
    counters = _build_counters_snapshot()
    current_activity = f"Démarrage de la collecte {source}"

    def _sync_runtime_progress(
        phase: str,
        *,
        activity: Optional[str] = None,
        progress_dict: Optional[Dict[str, Any]] = None,
        persist_db: bool = True,
    ) -> None:
        now_ts = utc_now()
        job_runtime.heartbeat(job.id, phase)
        if persist_db:
            job_runtime.update_job_columns(
                db,
                job.id,
                {
                    "heartbeat_at": now_ts,
                    "last_checked_at": now_ts,
                    "products_examined": counters["products_examined"],
                    "prices_detected": counters["prices_detected"],
                    "price_changes": counters["price_changes"],
                    "prices_unchanged": counters["prices_unchanged"],
                    "rejected_count": counters["rejected_count"],
                    "verification_writes": counters["verification_writes"],
                    "pages_visited": counters["pages_visited"],
                },
            )
        record_source_and_job_metrics(
            source=source,
            job_id=job.id,
            metrics={
                "monitor_status": "RUNNING",
                "duration_seconds": round(time.monotonic() - started_mono, 2),
                "current_activity": activity or current_activity,
                "progress": progress_dict or _progress_dict(0, None, False),
                "last_checked_at": now_ts.isoformat(),
                **counters,
            },
        )

    try:
        # Réattacher l'instance du thread principal si exécuté dans un worker thread.
        job = db.get(ScrapingJob, job.id) or job
        job_runtime.heartbeat(job.id, "init")
        event_bus.publish(
            job_id=job.id,
            event_type="job_started",
            source=source,
            status="running",
            monitor_status="RUNNING",
            activity=f"Initialisation du collecteur {source}",
            counters=counters,
            progress=_progress_dict(0, None, False),
            data={"max_pages": max_pages},
            db=db,
        )
        db.commit()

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
        else:
            raise ValueError(f"Source inconnue: {source}")

        resolved_start_page = start_page or 1
        if start_page is None and getattr(cfg, "scraper_page_rotation_enabled", False):
            previous_runs = db.execute(
                select(func.count(ScrapingJob.id)).where(ScrapingJob.source == source)
            ).scalar_one()
            resolved_start_page = (int(previous_runs) % max(1, int(max_pages))) + 1

        def _on_scraper_event(ev: Dict[str, Any]) -> None:
            nonlocal current_activity
            ev_type = ev.get("type")
            if ev_type == "page_visited":
                counters["pages_visited"] = int(ev.get("pages_visited", counters["pages_visited"] + 1))
                url_visited = str(ev.get("url") or "")
                items_found = int(ev.get("items_found", 0))
                current_activity = (
                    f"Page {counters['pages_visited']} visitée ({items_found} fiche(s) détectée(s))"
                )
                _sync_runtime_progress(
                    f"fetch:page_{counters['pages_visited']}",
                    activity=current_activity,
                    progress_dict=_progress_dict(0, None, False),
                    persist_db=True,
                )
                event_bus.publish(
                    job_id=job.id,
                    event_type="page_visited",
                    source=source,
                    status="running",
                    monitor_status="RUNNING",
                    activity=current_activity,
                    counters=counters,
                    progress=_progress_dict(0, None, False),
                    data={
                        "url": url_visited,
                        "page_number": counters["pages_visited"],
                        "items_found": items_found,
                        "http_status": ev.get("http_status"),
                    },
                    db=db,
                )
                db.commit()
            elif ev_type == "warning":
                msg = str(ev.get("message") or "Avertissement durant la collecte.")
                current_activity = msg
                event_bus.publish(
                    job_id=job.id,
                    event_type="warning",
                    source=source,
                    status="running",
                    monitor_status="RUNNING",
                    activity=msg,
                    counters=counters,
                    progress=_progress_dict(0, None, False),
                    data={"url": ev.get("url"), "http_status": ev.get("http_status")},
                    db=db,
                )
                db.commit()
            elif ev_type == "error":
                msg = str(ev.get("message") or "Erreur réseau ou source.")
                current_activity = msg
                event_bus.publish(
                    job_id=job.id,
                    event_type="error",
                    source=source,
                    status="running",
                    monitor_status="RUNNING",
                    activity=msg,
                    counters=counters,
                    progress=_progress_dict(0, None, False),
                    data={"url": ev.get("url"), "http_status": ev.get("http_status")},
                    db=db,
                )
                db.commit()

        current_activity = f"Collecte HTTP en cours sur {source}"
        _sync_runtime_progress("fetch", activity=current_activity, persist_db=True)

        scrape_kwargs: Dict[str, Any] = {
            "target_url": target_url,
            "max_pages": max_pages,
            "start_page": resolved_start_page,
            "progress_callback": _on_scraper_event,
        }
        if source == "jumia":
            scrape_kwargs["fetch_reviews"] = not incremental

        accepted = pyinspect.signature(scraper.scrape).parameters
        result: ScrapeResult = scraper.scrape(
            **{k: v for k, v in scrape_kwargs.items() if k in accepted}
        )

        # Certains scrapers de test ou Amazon ne passent pas par _on_scraper_event
        if result.pages_visited > counters["pages_visited"]:
            counters["pages_visited"] = int(result.pages_visited)
        counters["rejected_count"] = int(result.rejected_count)

        if source == "amazon" or result.status == "blocked_policy":
            for err_txt in result.errors:
                event_bus.publish(
                    job_id=job.id,
                    event_type="warning",
                    source=source,
                    status="running",
                    monitor_status="BLOCKED",
                    activity=err_txt,
                    counters=counters,
                    progress=_progress_dict(0, None, False),
                    data={"policy": "PA-API_REQUIRED"},
                    db=db,
                )
        elif result.errors and not result.products:
            # S'assurer qu'au moins un événement error est tracé pour les scrapers sans callback
            has_error_ev = any(
                ev.get("event") == "error" for ev in event_bus.get_events(job.id, db=db)
            )
            if not has_error_ev:
                for err_txt in result.errors:
                    event_bus.publish(
                        job_id=job.id,
                        event_type="error",
                        source=source,
                        status="running",
                        monitor_status="ERROR",
                        activity=err_txt,
                        counters=counters,
                        progress=_progress_dict(0, None, False),
                        data={"http_status": result.http_status},
                        db=db,
                    )

        job_runtime.heartbeat(job.id, "validate")
        persisted_count = 0
        verification_ready = verification_service.is_enabled(db)
        if not verification_ready:
            warn_verif = (
                "Table verification_observations absente : les vérifications ne sont pas "
                "persistées en Neon. Appliquer la migration additive approuvée."
            )
            logger.warning(warn_verif)
            event_bus.publish(
                job_id=job.id,
                event_type="warning",
                source=source,
                status="running",
                monitor_status="RUNNING",
                activity=warn_verif,
                counters=counters,
                progress=_progress_dict(0, len(result.products) or None, bool(result.products)),
                db=db,
            )

        if counters["rejected_count"] > 0:
            event_bus.publish(
                job_id=job.id,
                event_type="warning",
                source=source,
                status="running",
                monitor_status="RUNNING",
                activity=f"{counters['rejected_count']} fiche(s) rejetée(s) lors de la validation.",
                counters=counters,
                progress=_progress_dict(0, len(result.products) or None, bool(result.products)),
                data={"reasons": result.rejection_reasons[:5]},
                db=db,
            )

        total_items = len(result.products)
        latest_change_at: Optional[datetime] = None
        flush_step = 1 if total_items <= 25 else 5
        # A failure to persist a verification observation must not discard the
        # products/prices that were already written for this item. The job is
        # degraded to ``partial_success`` instead of failing outright.
        verification_write_errors = 0

        for index, item in enumerate(result.products, start=1):
            if cancel_event.is_set():
                raise CancelledByWatchdog(
                    "Annulation coopérative pendant la validation des produits."
                )

            counters["products_examined"] += 1
            item_progress = _progress_dict(index, total_items, total_items > 0)
            current_activity = f"Analyse de {item.name[:80]} ({index}/{total_items})"

            event_bus.publish(
                job_id=job.id,
                event_type="product_examined",
                source=source,
                status="running",
                monitor_status="RUNNING",
                activity=current_activity,
                counters=counters,
                progress=item_progress,
                data={
                    "name": item.name,
                    "model_ref": item.model_ref,
                    "source_url": item.source_url,
                },
                db=db,
            )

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

            counters["prices_detected"] += 1
            event_bus.publish(
                job_id=job.id,
                event_type="price_detected",
                source=source,
                status="running",
                monitor_status="RUNNING",
                activity=f"Prix détecté pour {item.name[:60]} : {item.price:.2f} {item.currency}",
                counters=counters,
                progress=item_progress,
                data={
                    "product_id": product.id,
                    "model_ref": item.model_ref,
                    "price": float(item.price),
                    "currency": item.currency,
                    "availability": item.availability,
                },
                db=db,
            )

            if created:
                if had_existing_price:
                    counters["price_changes"] += 1
                    event_bus.publish(
                        job_id=job.id,
                        event_type="price_changed",
                        source=source,
                        status="running",
                        monitor_status="RUNNING",
                        activity=(
                            f"Variation de prix pour {item.name[:55]} : "
                            f"{previous_price:.2f} → {item.price:.2f} {item.currency}"
                        ),
                        counters=counters,
                        progress=item_progress,
                        data={
                            "product_id": product.id,
                            "model_ref": item.model_ref,
                            "previous_price": previous_price,
                            "new_price": float(item.price),
                            "currency": item.currency,
                        },
                        db=db,
                    )
                if latest_change_at is None or entry.collected_at > latest_change_at:
                    latest_change_at = entry.collected_at
            else:
                counters["prices_unchanged"] += 1

            try:
                comparison_res = verification_service.record_observation(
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
                )
            except Exception as exc:  # noqa: BLE001 - degrade to partial_success
                verification_write_errors += 1
                logger.warning(
                    "Vérification non persistée pour %s (job #%s) : %s",
                    item.model_ref,
                    job.id,
                    type(exc).__name__,
                )
                comparison_res = None
            if comparison_res is not None:
                counters["verification_writes"] += 1
                event_bus.publish(
                    job_id=job.id,
                    event_type="observation_persisted",
                    source=source,
                    status="running",
                    monitor_status="RUNNING",
                    activity=(
                        f"Observation enregistrée pour {item.model_ref} ({comparison_res})"
                    ),
                    counters=counters,
                    progress=item_progress,
                    data={
                        "product_id": product.id,
                        "model_ref": item.model_ref,
                        "comparison_result": comparison_res,
                        "verification_writes": counters["verification_writes"],
                    },
                    db=db,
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

            if index % flush_step == 0 or index == total_items:
                job.products_collected = persisted_count
                db.commit()
                _sync_runtime_progress(
                    f"persist:{index}",
                    activity=current_activity,
                    progress_dict=item_progress,
                    persist_db=True,
                )

        if counters["products_examined"] < max(result.examined_count, persisted_count + counters["rejected_count"]):
            counters["products_examined"] = max(
                result.examined_count, persisted_count + counters["rejected_count"]
            )

        finished_at = utc_now()
        duration_sec = round(time.monotonic() - started_mono, 2)
        raw_status = (result.status or "completed").strip().lower()
        notes = list(result.errors)
        if verification_write_errors > 0:
            notes.append(
                f"{verification_write_errors} observation(s) de vérification non persistée(s)."
            )
        if not verification_ready:
            notes.append(
                "Vérifications non persistées en Neon : migration additive en attente d'approbation."
            )

        db_writes_confirmed = (
            (counters["verification_writes"] >= persisted_count) if verification_ready else False
        )
        if raw_status == "completed" and not result.errors and verification_ready and db_writes_confirmed:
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

        # Export automatique des données après chaque scraping réussi ou partiellement réussi
        if final_status in ("completed", "partial_success"):
            try:
                export_scraped_results_to_json(
                    job_id=job.id,
                    source=source,
                    status=final_status,
                    products=result.products,
                    errors=notes,
                    scraped_at=finished_at,
                )
                if cfg.app_env.strip().lower() != "test":
                    from app.cleaning.clean_data import clean_scraped_products
                    from app.storage.csv_storage import save_processed_csv
                    from app.storage.json_storage import save_processed_json, save_raw_json
                    from app.tracking.price_tracker import PriceTracker

                    raw_dicts = [p.to_export_dict() for p in result.products]
                    save_raw_json(
                        source,
                        raw_dicts,
                        status=final_status,
                        errors=notes,
                        scraped_at=finished_at,
                    )
                    cleaned_out = clean_scraped_products(result.products)
                    cleaned_items = cleaned_out["cleaned_products"]
                    save_processed_json(
                        source,
                        cleaned_items,
                        quality_summary=cleaned_out["quality_summary"],
                        scraped_at=finished_at,
                    )
                    save_processed_csv(source, cleaned_items, scraped_at=finished_at)
                    PriceTracker().track_and_update(
                        cleaned_items,
                        source_succeeded=True,
                        persist_files=True,
                    )
            except Exception as export_exc:
                logger.warning(
                    "Échec de l'export JSON/CSV/Tracking pour le job #%s (%s) : %s",
                    job.id,
                    source,
                    export_exc,
                )

        # Confirmation effective des écritures avant de publier SUCCESS.
        cols_updated = job_runtime.update_job_columns(
            db,
            job.id,
            {
                "status": final_status,
                "finished_at": finished_at,
                "heartbeat_at": finished_at,
                "products_examined": counters["products_examined"],
                "prices_detected": counters["prices_detected"],
                "price_changes": counters["price_changes"],
                "prices_unchanged": counters["prices_unchanged"],
                "rejected_count": counters["rejected_count"],
                "verification_writes": counters["verification_writes"],
                "last_checked_at": finished_at,
                "pages_visited": counters["pages_visited"],
            },
        )
        if final_status == "completed" and not cols_updated and table_columns(db, "scraping_jobs"):
            # Colonne optionnelle absente sur schéma minimal : ok si commit ORM a réussi.
            pass

        enabled, _, _ = cfg.get_source_schedule(source)
        monitor_status = _map_monitor_status(
            job.status,
            enabled=enabled,
            is_executable=(source != "amazon"),
            is_running_now=False,
        )
        final_progress = (
            _progress_dict(total_items, total_items, True)
            if total_items > 0
            else _progress_dict(counters["pages_visited"], None, False)
        )
        prev_source_meta = get_source_metrics(source)
        completion_activity = (
            f"Collecte terminée ({monitor_status}) · {counters['products_examined']} examinés, "
            f"{counters['verification_writes']} vérifications persistées"
        )
        record_source_and_job_metrics(
            source=source,
            job_id=job.id,
            metrics={
                "monitor_status": monitor_status,
                "duration_seconds": duration_sec,
                "products_examined": counters["products_examined"],
                "prices_detected": counters["prices_detected"],
                "price_changes": counters["price_changes"],
                "prices_unchanged": counters["prices_unchanged"],
                "rejected_count": counters["rejected_count"],
                "error_count": len(result.errors),
                "http_status": result.http_status,
                "verification_writes": counters["verification_writes"],
                "pages_visited": counters["pages_visited"],
                "start_page": resolved_start_page,
                "verification_persisted": verification_ready,
                "current_activity": completion_activity,
                "progress": final_progress,
                "last_checked_at": finished_at.isoformat(),
                "last_changed_at": (
                    latest_change_at.isoformat()
                    if latest_change_at is not None
                    else prev_source_meta.get("last_changed_at")
                ),
            },
        )
        event_bus.publish(
            job_id=job.id,
            event_type="job_completed",
            source=source,
            status=final_status,
            monitor_status=monitor_status,
            activity=completion_activity,
            counters=counters,
            progress=final_progress,
            data={
                "duration_seconds": duration_sec,
                "products_collected": persisted_count,
                "verification_persisted": verification_ready,
                "errors": notes,
            },
            timestamp=finished_at,
            db=db,
        )
        db.commit()
        return job

    except CancelledByWatchdog as exc:
        db.rollback()
        finished_at = utc_now()
        duration_sec = round(time.monotonic() - started_mono, 2)
        failed_job = db.get(ScrapingJob, job.id) or job
        failed_job.status = "interrupted"
        failed_job.errors = str(exc)
        failed_job.finished_at = finished_at
        db.commit()
        db.refresh(failed_job)
        job_runtime.update_job_columns(
            db,
            job.id,
            {
                "status": "interrupted",
                "finished_at": finished_at,
                "heartbeat_at": finished_at,
                "products_examined": counters["products_examined"],
                "prices_detected": counters["prices_detected"],
                "price_changes": counters["price_changes"],
                "prices_unchanged": counters["prices_unchanged"],
                "rejected_count": counters["rejected_count"],
                "verification_writes": counters["verification_writes"],
                "pages_visited": counters["pages_visited"],
            },
        )
        record_source_and_job_metrics(
            source=source,
            job_id=job.id,
            metrics={
                "monitor_status": "STALLED",
                "duration_seconds": duration_sec,
                "error_count": 1,
                "current_activity": str(exc),
                "last_checked_at": finished_at.isoformat(),
                "verification_persisted": verification_ready,
                **counters,
            },
        )
        event_bus.publish(
            job_id=job.id,
            event_type="error",
            source=source,
            status="interrupted",
            monitor_status="STALLED",
            activity=str(exc),
            counters=counters,
            progress=_progress_dict(0, None, False),
            timestamp=finished_at,
            db=db,
        )
        event_bus.publish(
            job_id=job.id,
            event_type="job_completed",
            source=source,
            status="interrupted",
            monitor_status="STALLED",
            activity=f"Collecte interrompue : {exc}",
            counters=counters,
            progress=_progress_dict(0, None, False),
            data={"duration_seconds": duration_sec, "errors": [str(exc)]},
            timestamp=finished_at,
            db=db,
        )
        db.commit()
        logger.warning("Job #%s interrompu proprement : %s", job.id, exc)
        return failed_job
    except Exception as exc:
        logger.exception("Erreur lors du job de collecte '%s'", source)
        db.rollback()
        finished_at = utc_now()
        duration_sec = round(time.monotonic() - started_mono, 2)
        err_detail = f"{type(exc).__name__}: échec de l'exécution du job de collecte."
        failed_job = db.get(ScrapingJob, job.id) or job
        failed_job.status = "failed"
        failed_job.errors = err_detail
        failed_job.finished_at = finished_at
        db.add(failed_job)
        db.commit()
        db.refresh(failed_job)
        job_runtime.update_job_columns(
            db,
            job.id,
            {
                "status": "failed",
                "finished_at": finished_at,
                "heartbeat_at": finished_at,
                "products_examined": counters["products_examined"],
                "prices_detected": counters["prices_detected"],
                "price_changes": counters["price_changes"],
                "prices_unchanged": counters["prices_unchanged"],
                "rejected_count": counters["rejected_count"],
                "verification_writes": counters["verification_writes"],
                "pages_visited": counters["pages_visited"],
            },
        )

        prev_source_meta = get_source_metrics(source)
        record_source_and_job_metrics(
            source=source,
            job_id=failed_job.id,
            metrics={
                "monitor_status": "ERROR",
                "duration_seconds": duration_sec,
                "error_count": 1,
                "current_activity": err_detail,
                "last_checked_at": finished_at.isoformat(),
                "last_changed_at": prev_source_meta.get("last_changed_at"),
                **counters,
            },
        )
        event_bus.publish(
            job_id=failed_job.id,
            event_type="error",
            source=source,
            status="failed",
            monitor_status="ERROR",
            activity=err_detail,
            counters=counters,
            progress=_progress_dict(0, None, False),
            data={"exception": type(exc).__name__},
            timestamp=finished_at,
            db=db,
        )
        event_bus.publish(
            job_id=failed_job.id,
            event_type="job_completed",
            source=source,
            status="failed",
            monitor_status="ERROR",
            activity=err_detail,
            counters=counters,
            progress=_progress_dict(0, None, False),
            data={"duration_seconds": duration_sec, "errors": [err_detail]},
            timestamp=finished_at,
            db=db,
        )
        db.commit()
        return failed_job
    finally:
        job_runtime.unregister_job(job.id)
        lock.release()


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
    """Exécute une collecte synchrone avec timeout global et annulation coopérative."""

    lock = _acquire_source_lock_and_guard(db, source)
    cfg = get_settings()
    timeout_sec = max(
        1.0,
        float(deadline_sec if deadline_sec is not None else getattr(cfg, "scraper_job_timeout_sec", 600.0)),
    )
    deadline_at = utc_now() + timedelta(seconds=timeout_sec)
    started_at = utc_now()
    started_mono = time.monotonic()

    try:
        job = _create_running_job_row(db, source, started_at, deadline_at)
    except Exception:
        lock.release()
        raise

    return _execute_job_body(
        db=db,
        job=job,
        source=source,
        lock=lock,
        started_at=started_at,
        started_mono=started_mono,
        target_url=target_url,
        max_pages=max_pages,
        incremental=incremental,
        cancel_event=cancel_event,
        start_page=start_page,
    )


def start_scraping_job_async(
    db: Session,
    session_factory: Callable[[], Session],
    source: str,
    target_url: Optional[str] = None,
    max_pages: int = 1,
    incremental: bool = False,
    deadline_sec: Optional[float] = None,
    start_page: Optional[int] = None,
) -> ScrapingJobOut:
    """Crée le job en base, émet `job_created`, puis exécute la collecte en arrière-plan."""

    lock = _acquire_source_lock_and_guard(db, source)
    cfg = get_settings()
    timeout_sec = max(
        1.0,
        float(deadline_sec if deadline_sec is not None else getattr(cfg, "scraper_job_timeout_sec", 600.0)),
    )
    deadline_at = utc_now() + timedelta(seconds=timeout_sec)
    started_at = utc_now()
    started_mono = time.monotonic()

    try:
        job = _create_running_job_row(db, source, started_at, deadline_at)
    except Exception:
        lock.release()
        raise

    job_id = int(job.id)
    job_snapshot = enrich_scraping_job(db, job)

    def _worker() -> None:
        worker_db = session_factory()
        try:
            _execute_job_body(
                db=worker_db,
                job=job,
                source=source,
                lock=lock,
                started_at=started_at,
                started_mono=started_mono,
                target_url=target_url,
                max_pages=max_pages,
                incremental=incremental,
                start_page=start_page,
            )
        finally:
            worker_db.close()

    thread = threading.Thread(
        target=_worker,
        name=f"scrape-{source}-{job_id}",
        daemon=True,
    )
    thread.start()
    return job_snapshot


def _read_job_extra_columns(db: Session, job_ids: List[int]) -> Dict[int, Dict[str, Any]]:
    if not job_ids:
        return {}
    cols = table_columns(db, "scraping_jobs")
    wanted = [
        c
        for c in (
            "heartbeat_at",
            "last_checked_at",
            "products_examined",
            "prices_detected",
            "price_changes",
            "prices_unchanged",
            "rejected_count",
            "verification_writes",
            "pages_visited",
        )
        if c in cols
    ]
    if not wanted:
        return {}
    col_sql = ", ".join(wanted)
    placeholders = ", ".join(f":id_{idx}" for idx in range(len(job_ids)))
    params = {f"id_{idx}": int(jid) for idx, jid in enumerate(job_ids)}
    rows = db.execute(
        text(f"SELECT id, {col_sql} FROM scraping_jobs WHERE id IN ({placeholders})"),
        params,
    ).mappings().all()
    return {int(r["id"]): dict(r) for r in rows}


def _parse_dt_or_none(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return _to_utc(value)
    try:
        return _to_utc(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except ValueError:
        return None


def enrich_scraping_job(
    db: Session,
    job: ScrapingJob,
    extra_cols: Optional[Dict[str, Any]] = None,
) -> ScrapingJobOut:
    meta = get_job_metrics(job.id)
    live_state = event_bus.get_latest_state(job.id)
    runtime = job_runtime.get_job_runtime(job.id)
    db_extra = (
        extra_cols
        if extra_cols is not None
        else _read_job_extra_columns(db, [job.id]).get(job.id, {})
    )

    s_dt = _to_utc(job.started_at) or utc_now()
    f_dt = _to_utc(job.finished_at)
    duration = meta.get("duration_seconds")
    if duration is None and f_dt is not None:
        duration = round(max(0.0, (f_dt - s_dt).total_seconds()), 2)
    elapsed_end = f_dt if f_dt is not None else utc_now()
    elapsed_sec = round(max(0.0, (elapsed_end - s_dt).total_seconds()), 1)

    is_running_now = job.status == "running" and (
        job_runtime.job_is_live_here(job.id)
        or (runtime is not None and job_runtime.is_pid_alive(runtime.get("owner_pid")))
    )
    monitor_status = (
        (live_state or {}).get("monitor_status")
        or meta.get("monitor_status")
        or _map_monitor_status(
            job.status,
            enabled=True,
            is_executable=(job.source != "amazon"),
            is_running_now=is_running_now,
            runtime_state=job_runtime.source_runtime_state(job.source)
            if job.status == "running"
            else None,
        )
    )
    if job.status != "running":
        monitor_status = _map_monitor_status(
            job.status,
            enabled=True,
            is_executable=(job.source != "amazon"),
            is_running_now=False,
        )

    live_counters = (live_state or {}).get("counters") or {}
    hb_dt = (
        _parse_dt_or_none((live_state or {}).get("heartbeat_at"))
        or _parse_dt_or_none((runtime or {}).get("heartbeat_at"))
        or _parse_dt_or_none(db_extra.get("heartbeat_at"))
    )
    last_checked = _parse_dt_or_none(db_extra.get("last_checked_at")) or f_dt

    raw_prog = (live_state or {}).get("progress") or meta.get("progress")
    progress_out = (
        ScrapingJobProgressOut(
            current=int(raw_prog.get("current", 0)),
            total=raw_prog.get("total"),
            measurable=bool(raw_prog.get("measurable", False)),
            pct=raw_prog.get("pct"),
        )
        if isinstance(raw_prog, dict)
        else ScrapingJobProgressOut(current=0, total=None, measurable=False, pct=None)
    )

    def _pick_counter(name: str, fallback: Optional[int] = None) -> Optional[int]:
        if name in live_counters and live_counters[name] is not None:
            return int(live_counters[name])
        if db_extra.get(name) is not None:
            return int(db_extra[name])
        if meta.get(name) is not None:
            return int(meta[name])
        return fallback

    return ScrapingJobOut(
        id=job.id,
        source=job.source,
        status=job.status,
        monitor_status=monitor_status,
        started_at=job.started_at,
        finished_at=job.finished_at,
        duration_seconds=duration,
        elapsed_seconds=elapsed_sec,
        heartbeat_at=hb_dt,
        last_checked_at=last_checked,
        products_collected=job.products_collected,
        products_examined=_pick_counter("products_examined", job.products_collected),
        prices_detected=_pick_counter("prices_detected"),
        price_changes=_pick_counter("price_changes"),
        prices_unchanged=_pick_counter("prices_unchanged"),
        rejected_count=_pick_counter("rejected_count"),
        verification_writes=_pick_counter("verification_writes"),
        pages_visited=_pick_counter("pages_visited"),
        error_count=meta.get("error_count", 1 if job.errors else 0),
        errors=job.errors,
        current_activity=(live_state or {}).get("activity") or meta.get("current_activity"),
        progress=progress_out,
    )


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
    extra_map = _read_job_extra_columns(db, [j.id for j in jobs])
    return [enrich_scraping_job(db, j, extra_cols=extra_map.get(j.id, {})) for j in jobs]


def list_active_scraping_jobs(db: Session) -> List[ScrapingJobOut]:
    jobs = (
        db.execute(
            select(ScrapingJob)
            .where(ScrapingJob.status == "running")
            .order_by(ScrapingJob.started_at.desc(), ScrapingJob.id.desc())
        )
        .scalars()
        .all()
    )
    extra_map = _read_job_extra_columns(db, [j.id for j in jobs])
    return [enrich_scraping_job(db, j, extra_cols=extra_map.get(j.id, {})) for j in jobs]


def get_scraping_job_detail(
    db: Session,
    job_id: int,
    after_seq: int = 0,
) -> Optional[ScrapingJobDetailOut]:
    job = db.get(ScrapingJob, int(job_id))
    if job is None:
        return None
    base = enrich_scraping_job(db, job)
    events_raw = event_bus.get_events(job.id, after_seq=after_seq, db=db)
    all_events = event_bus.get_events(job.id, after_seq=0, db=db)
    last_seq = max((int(ev.get("seq", 0)) for ev in all_events), default=0)
    events_out = [
        ScrapingJobEventOut(
            seq=int(ev["seq"]),
            event=str(ev["event"]),
            job_id=int(ev["job_id"]),
            source=str(ev["source"]),
            status=str(ev.get("status") or job.status),
            monitor_status=str(ev.get("monitor_status") or base.monitor_status or "RUNNING"),
            timestamp=_parse_dt_or_none(ev.get("timestamp")) or utc_now(),
            activity=str(ev.get("activity") or ""),
            counters=dict(ev.get("counters") or {}),
            progress=dict(ev.get("progress") or {}),
            data=dict(ev.get("data") or {}),
        )
        for ev in events_raw
    ]
    return ScrapingJobDetailOut(
        **base.model_dump(),
        last_seq=last_seq,
        events=events_out,
    )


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

        # Dernier succès réel : le job doit être terminé ET ne pas être une erreur.
        last_success_row = db.execute(
            select(func.max(ScrapingJob.finished_at)).where(
                ScrapingJob.source == src_id,
                ScrapingJob.status == "completed",
            )
        ).scalar_one_or_none()

        try:
            from app.scheduler.jobs import scheduler_manager
            sched_running = scheduler_manager.is_running
        except Exception:
            sched_running = False
        scheduler_status_str = "RUNNING" if sched_running else "STOPPED"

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
                last_attempt_at=_to_utc(last_job.started_at) if last_job else None,
                last_attempt_status=last_job.status if last_job else None,
                last_error_code=last_job.status if (last_job and last_job.errors) else None,
                last_error_message=last_job.errors if last_job else None,
                scheduler_status=scheduler_status_str,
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
