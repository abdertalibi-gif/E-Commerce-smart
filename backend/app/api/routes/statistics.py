from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas import MarketTrendsOut, OverviewStatisticsOut
from app.services import comparison_service

router = APIRouter(prefix="/statistics", tags=["Statistics"])


@router.get("/overview", response_model=OverviewStatisticsOut)
def get_overview_stats(
    period: Optional[str] = Query(default="all", pattern="^(all|7d|30d|90d|12m)$"),
    db: Session = Depends(get_db),
):
    return comparison_service.get_overview_statistics(db, period=period)


@router.get("/market-trends", response_model=MarketTrendsOut)
def get_market_trends(
    period: Optional[str] = Query(default="all", pattern="^(all|7d|30d|90d|12m)$"),
    db: Session = Depends(get_db),
):
    return comparison_service.get_market_trends(db, period=period)
