from __future__ import annotations

import logging
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.schemas import ScrapingNextRunOut
from app.services import job_runtime
from app.services.scraping_service import (
    get_data_sources_status,
    recover_stale_running_jobs,
    run_scraping_job,
)

logger = logging.getLogger("smart_ecommerce.scheduler")

_MANAGED_SOURCES = ("jumia", "ultrapc", "authorized_catalog", "amazon")
_LOCK_FILE_PATH = Path(tempfile.gettempdir()) / "smart_ecommerce_scheduler.lock"


class ScrapingSchedulerManager:
    """
    Gestionnaire APScheduler pour la collecte incrémentale automatisée sans chevauchement.

    - Planifie chaque source autorisée selon sa fréquence configurée (défaut 300s / 5 min
      pour Jumia & UltraPC lorsque permis, 900s pour Books to Scrape, bloqué pour Amazon).
    - Empêche les doublons inter-processus (`uvicorn --reload` / multi-workers) grâce à
      un verrou fichier OS non bloquant (`msvcrt.locking` sous Windows / `fcntl.flock` sous POSIX).
    """

    def __init__(self) -> None:
        self._scheduler: Optional[BackgroundScheduler] = None
        self._lock_fh: Optional[Any] = None
        self._lock_owner_pid: Optional[int] = None

    @property
    def is_running(self) -> bool:
        return bool(self._scheduler and self._scheduler.running)

    @property
    def lock_owner_pid(self) -> Optional[int]:
        return self._lock_owner_pid

    def _acquire_process_lock(self) -> bool:
        if self._lock_fh is not None:
            return True
        try:
            fh = open(_LOCK_FILE_PATH, "a+", encoding="utf-8")
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

            fh.seek(0)
            fh.truncate(0)
            fh.write(str(os.getpid()))
            fh.flush()
            self._lock_fh = fh
            self._lock_owner_pid = os.getpid()
            return True
        except OSError:
            try:
                if _LOCK_FILE_PATH.exists():
                    raw_pid = _LOCK_FILE_PATH.read_text(encoding="utf-8").strip()
                    if raw_pid.isdigit():
                        self._lock_owner_pid = int(raw_pid)
            except Exception:
                pass
            return False

    def _release_process_lock(self) -> None:
        if self._lock_fh is None:
            return
        fh = self._lock_fh
        self._lock_fh = None
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            try:
                fh.close()
            except Exception:
                pass
            self._lock_owner_pid = None

    def start(self, use_process_lock: bool = True, initial_delay_sec: Optional[int] = 15) -> bool:
        settings = get_settings()
        if not settings.effective_scrape_enabled:
            logger.info("Planificateur désactivé via SCRAPE_ENABLED/SCHEDULER_ENABLED=false.")
            return False
        if self.is_running:
            return True

        if use_process_lock and not self._acquire_process_lock():
            logger.warning(
                "Un autre processus (PID %s) détient déjà le verrou du scheduler ; démarrage du doublon ignoré.",
                self._lock_owner_pid,
            )
            return False

        # Nettoyage d'éventuels jobs bloqués à 'running' après un arrêt brutal
        db = SessionLocal()
        try:
            recovered = recover_stale_running_jobs(db)
            if recovered:
                logger.info("%s job(s) interrompu(s) nettoyé(s) au démarrage.", recovered)
        except Exception:
            logger.warning("Impossible de nettoyer les jobs interrompus au démarrage.")
        finally:
            db.close()

        tz_name = (settings.scrape_timezone or "UTC").strip() or "UTC"
        scheduler = BackgroundScheduler(timezone=tz_name)

        now_utc = datetime.now(timezone.utc)
        scheduled_summary: List[str] = []
        stagger_idx = 0

        for source in _MANAGED_SOURCES:
            enabled, interval_sec, max_pages = settings.get_source_schedule(source)
            if not enabled or interval_sec <= 0:
                continue

            next_run = (
                now_utc + timedelta(seconds=(initial_delay_sec or 0) + stagger_idx * 15)
                if initial_delay_sec is not None
                else None
            )
            stagger_idx += 1

            add_kwargs: Dict[str, Any] = {
                "func": self._scheduled_source_collection,
                "args": [source, max_pages],
                "trigger": IntervalTrigger(seconds=interval_sec, timezone=tz_name),
                "id": f"auto_scrape_{source}",
                "name": f"Collecte automatique ({source} / {interval_sec}s)",
                "replace_existing": True,
                "max_instances": 1,
                "coalesce": True,
                "misfire_grace_time": 60,
            }
            if next_run is not None:
                add_kwargs["next_run_time"] = next_run

            scheduler.add_job(**add_kwargs)
            scheduled_summary.append(f"{source}={interval_sec}s")

        scheduler.start()
        self._scheduler = scheduler
        job_runtime.start_watchdog(SessionLocal)
        logger.info(
            "APScheduler démarré (PID=%s, TZ=%s, sources=[%s]).",
            os.getpid(),
            tz_name,
            ", ".join(scheduled_summary) if scheduled_summary else "aucune source active",
        )
        return True

    def shutdown(self) -> None:
        if self._scheduler and self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            logger.info("APScheduler arrêté proprement.")
        self._scheduler = None
        job_runtime.stop_watchdog()
        self._release_process_lock()

    def get_next_runs_map(self) -> Dict[str, Optional[datetime]]:
        next_runs: Dict[str, Optional[datetime]] = {}
        if not self._scheduler or not self._scheduler.running:
            return next_runs
        for source in _MANAGED_SOURCES:
            job = self._scheduler.get_job(f"auto_scrape_{source}")
            if job and job.next_run_time:
                dt = job.next_run_time
                next_runs[source] = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
            else:
                next_runs[source] = None
        return next_runs

    def get_next_runs(self, db: Any) -> List[ScrapingNextRunOut]:
        settings = get_settings()
        next_map = self.get_next_runs_map()
        statuses = {s.id: s for s in get_data_sources_status(db, next_runs_map=next_map)}
        tz_name = (settings.scrape_timezone or "UTC").strip() or "UTC"
        out: List[ScrapingNextRunOut] = []

        for source in _MANAGED_SOURCES:
            enabled, interval_sec, _ = settings.get_source_schedule(source)
            src_status = statuses.get(source)
            reason: Optional[str] = None
            if source == "amazon":
                reason = "PA-API 5.0 officielle requise (aucun scraping HTML non autorisé)"
            elif not enabled:
                reason = "Source désactivée par configuration"
            elif not self.is_running:
                reason = "Scheduler inactif dans ce processus"
            elif (job_runtime.source_runtime_state(source) or {}).get("state") in (
                "STALLED",
                "ORPHANED",
            ):
                reason = "Job bloqué : redémarrage contrôlé nécessaire (aucune double collecte)"

            out.append(
                ScrapingNextRunOut(
                    source=source,
                    enabled=enabled,
                    monitor_status=src_status.monitor_status if src_status else ("BLOCKED" if source == "amazon" else "DISABLED"),
                    interval_seconds=interval_sec,
                    timezone=tz_name,
                    next_run_at=next_map.get(source),
                    last_run_at=src_status.last_checked_at if src_status else None,
                    reason=reason,
                )
            )
        return out

    @staticmethod
    def _scheduled_source_collection(source: str, max_pages: int = 1) -> None:
        settings = get_settings()
        enabled, _, cfg_pages = settings.get_source_schedule(source)
        if not enabled:
            logger.info("Collecte planifiée ignorée : source '%s' désactivée.", source)
            return

        db = SessionLocal()
        try:
            job = run_scraping_job(
                db=db,
                source=source,
                max_pages=max_pages or cfg_pages,
                incremental=True,
            )
            logger.info(
                "Collecte planifiée '%s' terminée : job=#%s status=%s produits=%s",
                source,
                job.id,
                job.status,
                job.products_collected,
            )
        except RuntimeError as exc:
            logger.warning("Collecte planifiée '%s' ignorée (verrou actif) : %s", source, exc)
        except Exception:
            logger.exception("Erreur lors de la collecte planifiée '%s'.", source)
        finally:
            db.close()


scheduler_manager = ScrapingSchedulerManager()


def main() -> None:
    """Point d'entrée autonome pour isoler le scheduler dans un processus dédié sous Windows."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    started = scheduler_manager.start(use_process_lock=True, initial_delay_sec=5)
    if not started:
        logger.error("Échec du démarrage du worker scheduler autonome.")
        sys.exit(1)
    logger.info("Worker scheduler autonome actif (Ctrl+C pour arrêter).")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Arrêt demandé par l'utilisateur...")
    finally:
        scheduler_manager.shutdown()


if __name__ == "__main__":
    main()
