from __future__ import annotations

import logging
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.services.scraping_service import run_scraping_job

logger = logging.getLogger("smart_ecommerce.scheduler")


class ScrapingSchedulerManager:
    """Gestionnaire APScheduler pour la collecte planifiée sans chevauchement."""

    def __init__(self) -> None:
        self._scheduler: Optional[BackgroundScheduler] = None

    @property
    def is_running(self) -> bool:
        return bool(self._scheduler and self._scheduler.running)

    def start(self) -> None:
        settings = get_settings()
        if not settings.scheduler_enabled:
            logger.info("APScheduler désactivé via SCHEDULER_ENABLED=false.")
            return
        if self.is_running:
            return

        scheduler = BackgroundScheduler(timezone="UTC")
        scheduler.add_job(
            func=self._scheduled_authorized_collection,
            trigger=IntervalTrigger(hours=max(1, settings.scrape_interval_hours)),
            id="authorized_catalog_periodic_scrape",
            name="Collecte planifiée source autorisée",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        scheduler.start()
        self._scheduler = scheduler
        logger.info(
            "APScheduler démarré (fréquence: %sh).", settings.scrape_interval_hours
        )

    def shutdown(self) -> None:
        if self._scheduler and self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            logger.info("APScheduler arrêté proprement.")
        self._scheduler = None

    @staticmethod
    def _scheduled_authorized_collection() -> None:
        db = SessionLocal()
        try:
            run_scraping_job(db=db, source="authorized_catalog", max_pages=1)
        except RuntimeError as exc:
            logger.warning("Collecte planifiée ignorée (verrou actif): %s", exc)
        except Exception:
            logger.exception("Erreur lors de la collecte planifiée.")
        finally:
            db.close()


scheduler_manager = ScrapingSchedulerManager()
