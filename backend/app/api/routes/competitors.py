from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas import CompetitorOut
from app.services import comparison_service

router = APIRouter(prefix="/competitors", tags=["Competitors"])


@router.get("", response_model=List[CompetitorOut])
def get_competitors(
    platform: Optional[str] = Query(default=None, max_length=64),
    db: Session = Depends(get_db),
):
    competitors = comparison_service.list_competitors(db)
    if platform:
        competitors = [c for c in competitors if c.platform.lower() == platform.lower()]
    return competitors
