from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.scheduler.jobs import scheduler_manager
from app.schemas import DashboardRefreshStatusOut
from app.services import scraping_service

router = APIRouter(prefix="/dashboard", tags=["Dashboard Refresh"])


@router.get("/refresh-status", response_model=DashboardRefreshStatusOut)
def get_refresh_status(db: Session = Depends(get_db)):
    return scraping_service.get_dashboard_refresh_status(
        db=db,
        next_runs_map=scheduler_manager.get_next_runs_map(),
        scheduler_running=scheduler_manager.is_running,
    )
