from __future__ import annotations

import asyncio
import queue
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import require_scraper_auth
from app.models.scraping_job import ScrapingJob
from app.scheduler.jobs import scheduler_manager
from app.schemas import (
    DataSourceStatusOut,
    ScrapingJobCreate,
    ScrapingJobDetailOut,
    ScrapingJobOut,
    ScrapingNextRunOut,
    ScrapingSystemStatusOut,
)
from app.schemas.proxy import ProxyHealthCheckOut, ProxyStatusOut
from app.services import scraping_service
from app.services.proxy_manager import proxy_manager
from app.services.realtime_events import event_bus, format_sse_message

router = APIRouter(prefix="/scraping", tags=["Scraping & Data Sources"])


@router.get("/proxy/status", response_model=ProxyStatusOut)
def get_proxy_status():
    return proxy_manager.get_status()


@router.post("/proxy/health-check", response_model=ProxyHealthCheckOut)
def run_proxy_health_check():
    return proxy_manager.check_health()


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
            1
            for s in sources
            if s.monitor_status in ("ACTIVE", "SUCCESS", "RUNNING", "PARTIAL_SUCCESS")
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


@router.get("/jobs/active", response_model=List[ScrapingJobOut])
def get_active_jobs(db: Session = Depends(get_db)):
    return scraping_service.list_active_scraping_jobs(db)


@router.get("/jobs/{job_id}", response_model=ScrapingJobDetailOut)
def get_job_detail(
    job_id: int,
    after_seq: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    detail = scraping_service.get_scraping_job_detail(db, job_id=job_id, after_seq=after_seq)
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job de scraping #{job_id} introuvable.",
        )
    return detail


@router.get("/jobs/{job_id}/events")
async def stream_job_events(
    job_id: int,
    after_seq: int = Query(default=0, ge=0),
    last_event_id: Optional[str] = Header(default=None, alias="Last-Event-ID"),
    db: Session = Depends(get_db),
):
    job = db.get(ScrapingJob, int(job_id))
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job de scraping #{job_id} introuvable.",
        )

    cursor = int(after_seq)
    if last_event_id:
        try:
            cursor = max(cursor, int(last_event_id.strip()))
        except ValueError:
            pass

    replay, sub_queue, is_bus_terminal, unsubscribe = event_bus.subscribe(
        job_id=job.id,
        after_seq=cursor,
        db=db,
    )
    job_already_finished = job.status != "running"

    async def event_generator():
        try:
            sent_terminal = False
            for ev in replay:
                yield format_sse_message(ev)
                if ev.get("event") == "job_completed":
                    sent_terminal = True

            if sent_terminal or is_bus_terminal or job_already_finished:
                if not sent_terminal and job_already_finished:
                    # Fallback si le job vient d'une session antérieure sans trace SSE en mémoire
                    detail = scraping_service.get_scraping_job_detail(db, job.id, after_seq=cursor)
                    if detail is not None:
                        snapshot_ev = {
                            "seq": max(cursor + 1, detail.last_seq + 1),
                            "event": "job_completed",
                            "job_id": detail.id,
                            "source": detail.source,
                            "status": detail.status,
                            "monitor_status": detail.monitor_status or detail.status.upper(),
                            "timestamp": (detail.finished_at or detail.started_at).isoformat(),
                            "activity": detail.current_activity
                            or f"Collecte terminée ({detail.monitor_status or detail.status})",
                            "counters": {
                                "products_examined": detail.products_examined or 0,
                                "prices_detected": detail.prices_detected or 0,
                                "price_changes": detail.price_changes or 0,
                                "prices_unchanged": detail.prices_unchanged or 0,
                                "rejected_count": detail.rejected_count or 0,
                                "verification_writes": detail.verification_writes or 0,
                                "pages_visited": detail.pages_visited or 0,
                            },
                            "progress": (
                                detail.progress.model_dump()
                                if detail.progress
                                else {"current": 0, "total": None, "measurable": False, "pct": None}
                            ),
                            "data": {
                                "duration_seconds": detail.duration_seconds,
                                "products_collected": detail.products_collected,
                                "replayed_from_db": True,
                            },
                        }
                        yield format_sse_message(snapshot_ev)
                return

            loop = asyncio.get_running_loop()
            while True:
                try:
                    item = await loop.run_in_executor(
                        None, lambda: sub_queue.get(timeout=15.0)
                    )
                except queue.Empty:
                    yield ": keepalive\n\n"
                    continue
                if item is None:
                    break
                yield format_sse_message(item)
                if item.get("event") == "job_completed":
                    break
        finally:
            unsubscribe()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _session_factory_from_db(db: Session):
    bind = db.get_bind()
    return sessionmaker(autocommit=False, autoflush=False, bind=bind)


@router.post(
    "/jobs",
    response_model=ScrapingJobOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_scraper_auth)],
)
def trigger_scraping_job(
    payload: ScrapingJobCreate,
    response: Response,
    db: Session = Depends(get_db),
):
    try:
        if payload.async_mode:
            response.status_code = status.HTTP_202_ACCEPTED
            return scraping_service.start_scraping_job_async(
                db=db,
                session_factory=_session_factory_from_db(db),
                source=payload.source,
                target_url=payload.target_url,
                max_pages=payload.max_pages,
            )
        job = scraping_service.run_scraping_job(
            db=db,
            source=payload.source,
            target_url=payload.target_url,
            max_pages=payload.max_pages,
        )
        return scraping_service.enrich_scraping_job(db, job)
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


@router.post(
    "/jobs/start",
    response_model=ScrapingJobOut,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_scraper_auth)],
)
def start_scraping_job_background(
    payload: ScrapingJobCreate,
    db: Session = Depends(get_db),
):
    try:
        return scraping_service.start_scraping_job_async(
            db=db,
            session_factory=_session_factory_from_db(db),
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
