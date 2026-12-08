from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas import PaginatedResponse, ReviewOut
from app.services import review_service

router = APIRouter(prefix="/reviews", tags=["Reviews"])


@router.get("", response_model=PaginatedResponse[ReviewOut])
def get_reviews(
    search: Optional[str] = Query(default=None, max_length=120),
    rating: Optional[int] = Query(default=None, ge=1, le=5),
    product_id: Optional[int] = Query(default=None, ge=1),
    platform: Optional[str] = Query(default=None, max_length=64),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return review_service.list_reviews(
        db=db,
        search=search,
        rating=rating,
        product_id=product_id,
        platform=platform,
        page=page,
        page_size=page_size,
    )
