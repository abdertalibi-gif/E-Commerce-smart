from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas import MarketTrendsOut, OverviewStatisticsOut
from app.services import comparison_service

router = APIRouter(prefix="/statistics", tags=["Statistics"])


@router.get("/overview", response_model=OverviewStatisticsOut)
def get_overview_stats(db: Session = Depends(get_db)):
    return comparison_service.get_overview_statistics(db)


@router.get("/market-trends", response_model=MarketTrendsOut)
def get_market_trends(db: Session = Depends(get_db)):
    return comparison_service.get_market_trends(db)
