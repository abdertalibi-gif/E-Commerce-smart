from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_scraper_auth
from app.schemas import PaginatedResponse, ProductCreate, ProductDetailOut, ProductOut
from app.services import product_service

router = APIRouter(prefix="/products", tags=["Products"])


@router.get("", response_model=PaginatedResponse[ProductOut])
def get_products(
    search: Optional[str] = Query(default=None, max_length=120),
    category: Optional[str] = Query(default=None, max_length=120),
    platform: Optional[str] = Query(default=None, max_length=64),
    brand: Optional[str] = Query(default=None, max_length=120),
    sort_by: str = Query(
        default="created_at_desc",
        pattern="^(created_at_desc|price_asc|price_desc|rating_desc)$",
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=12, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return product_service.list_products(
        db=db,
        search=search,
        category=category,
        platform=platform,
        brand=brand,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )


@router.get("/{product_id}", response_model=ProductDetailOut)
def get_product(product_id: int, db: Session = Depends(get_db)):
    detail = product_service.get_product_detail(db, product_id)
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Produit #{product_id} introuvable.",
        )
    return detail


@router.post(
    "",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_scraper_auth)],
)
def create_product(payload: ProductCreate, db: Session = Depends(get_db)):
    try:
        prod = product_service.create_product(db, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return ProductOut(
        id=prod.id,
        name=prod.name,
        brand=prod.brand,
        model_ref=prod.model_ref,
        category=prod.category,
        description=prod.description,
        image_url=prod.image_url,
        source=prod.source or "manual",
        source_url=prod.source_url,
        created_at=prod.created_at,
    )
