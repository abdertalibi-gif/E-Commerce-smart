from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas import ComparisonResponse, PriceHistoryResponse
from app.services import comparison_service, price_service

router = APIRouter(tags=["Prices & Comparison"])


@router.get("/prices/history/{product_id}", response_model=PriceHistoryResponse)
def get_price_history(
    product_id: int,
    seller_id: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
):
    res = price_service.get_price_history_for_product(db, product_id, seller_id=seller_id)
    if not res:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Historique introuvable pour le produit #{product_id}.",
        )
    return res


@router.get("/comparison", response_model=List[ComparisonResponse])
def list_comparisons(
    category: Optional[str] = Query(default=None, max_length=120),
    search: Optional[str] = Query(default=None, max_length=120),
    db: Session = Depends(get_db),
):
    return comparison_service.list_comparisons_bulk(db, category=category, search=search)


@router.get("/comparison/{model_ref:path}", response_model=ComparisonResponse)
def get_comparison(model_ref: str, db: Session = Depends(get_db)):
    res = comparison_service.get_comparison_by_model_ref(db, model_ref)
    if not res:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Référence '{model_ref}' introuvable pour la comparaison.",
        )
    return res
