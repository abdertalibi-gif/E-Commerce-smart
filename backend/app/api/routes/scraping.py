from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import require_scraper_auth
from app.scheduler.jobs import scheduler_manager
from app.schemas import (
    DataSourceStatusOut,
    ScrapingJobCreate,
    ScrapingJobOut,
    ScrapingNextRunOut,
    ScrapingSystemStatusOut,
)
from app.services import scraping_service

router = APIRouter(prefix="/scraping", tags=["Scraping & Data Sources"])


@router.get("/sources", response_model=List[DataSourceStatusOut])
def get_sources(db: Session = Depends(get_db)):
    return scraping_service.get_data_sources_status(
        db, next_runs_map=scheduler_manager.get_next_runs_map()
    )


@router.get("/status", response_model=ScrapingSystemStatusOut)
def get_scraping_status(db: Session = Depends(get_db)):
    cfg = get_settings()
    next_map = scheduler_manager.get_next_runs_map()
    sources = scraping_service.get_data_sources_status(db, next_runs_map=next_map)
    last_dates = [s.last_checked_at for s in sources if s.last_checked_at is not None]
    next_dates = [s.next_run_at for s in sources if s.next_run_at is not None]

    return ScrapingSystemStatusOut(
        scheduler_running=scheduler_manager.is_running,
        scrape_enabled=cfg.effective_scrape_enabled,
        scrape_interval_seconds=max(60, int(cfg.scrape_interval_seconds)),
        timezone=(cfg.scrape_timezone or "UTC").strip() or "UTC",
        lock_owner_pid=scheduler_manager.lock_owner_pid,
        active_sources=sum(
            1 for s in sources if s.monitor_status in ("ACTIVE", "SUCCESS", "RUNNING", "PARTIAL_SUCCESS")
        ),
        running_sources=sum(1 for s in sources if s.monitor_status == "RUNNING"),
        unavailable_sources=sum(
            1
            for s in sources
            if s.monitor_status in ("ERROR", "RATE_LIMITED", "STALLED", "ORPHANED")
        ),
        blocked_sources=sum(1 for s in sources if s.monitor_status == "BLOCKED"),
        disabled_sources=sum(1 for s in sources if s.monitor_status == "DISABLED"),
        last_cycle_at=max(last_dates) if last_dates else None,
        next_scheduled_run_at=min(next_dates) if next_dates else None,
        sources=sources,
    )


@router.get("/next-runs", response_model=List[ScrapingNextRunOut])
def get_scraping_next_runs(db: Session = Depends(get_db)):
    return scheduler_manager.get_next_runs(db)


@router.get("/jobs", response_model=List[ScrapingJobOut])
def get_jobs(
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return scraping_service.list_scraping_jobs_enriched(db, limit=limit)


@router.post(
    "/jobs",
    response_model=ScrapingJobOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_scraper_auth)],
)
def trigger_scraping_job(payload: ScrapingJobCreate, db: Session = Depends(get_db)):
    try:
        return scraping_service.run_scraping_job(
            db=db,
            source=payload.source,
            target_url=payload.target_url,
            max_pages=payload.max_pages,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
