from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.clock import as_utc, clock_drift_seconds, utc_now
from app.core.database import get_db
from app.scheduler.jobs import scheduler_manager
from app.schemas import DashboardRefreshStatusOut
from app.services import scraping_service

router = APIRouter(prefix="/dashboard", tags=["Dashboard Refresh"])


@router.get("/clock")
def get_clock(db: Session = Depends(get_db)):
    """Diagnostic lecture seule du décalage d'horloge (aucune correction appliquée)."""

    app_now = utc_now()
    raw = db.execute(text("SELECT CURRENT_TIMESTAMP")).scalar_one()
    if isinstance(raw, datetime):
        db_now = as_utc(raw)
    else:
        db_now = as_utc(datetime.fromisoformat(str(raw).replace("Z", "+00:00")))
    return {
        "app_utc_now": app_now,
        "database_utc_now": db_now,
        "drift_seconds": clock_drift_seconds(app_now, db_now),
        "note": "Aucune compensation manuelle : synchroniser l'horloge hôte via NTP.",
    }


@router.get("/refresh-status", response_model=DashboardRefreshStatusOut)
def get_refresh_status(db: Session = Depends(get_db)):
    return scraping_service.get_dashboard_refresh_status(
        db=db,
        next_runs_map=scheduler_manager.get_next_runs_map(),
        scheduler_running=scheduler_manager.is_running,
    )
