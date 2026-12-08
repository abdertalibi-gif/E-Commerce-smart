from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_scraper_auth
from app.schemas import DataSourceStatusOut, ScrapingJobCreate, ScrapingJobOut
from app.services import scraping_service

router = APIRouter(prefix="/scraping", tags=["Scraping & Data Sources"])


@router.get("/sources", response_model=List[DataSourceStatusOut])
def get_sources(db: Session = Depends(get_db)):
    return scraping_service.get_data_sources_status(db)


@router.get("/jobs", response_model=List[ScrapingJobOut])
def get_jobs(
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return scraping_service.list_scraping_jobs(db, limit=limit)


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
