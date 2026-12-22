from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple, Type

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import (
    Category,
    ModelTrainingRun,
    PriceAnomalyRecord,
    PriceForecastRecord,
    PriceHistory,
    PriceRecommendationRecord,
    Product,
    ProductClusteringResult,
    Review,
    ScrapingJob,
    Seller,
    SentimentAnalysisResult,
)

router = APIRouter(prefix="/live", tags=["Live Synchronization"])

# (clé API, modèle SQLAlchemy, colonne temporelle à surveiller ou None)
_TRACKED_TABLES: Tuple[Tuple[str, Type[Any], Optional[str]], ...] = (
    ("products", Product, "created_at"),
    ("sellers", Seller, None),
    ("categories", Category, None),
    ("prices", PriceHistory, "collected_at"),
    ("reviews", Review, "collected_at"),
    ("scraping_jobs", ScrapingJob, "started_at"),
    ("ml_training_runs", ModelTrainingRun, "trained_at"),
    ("ml_sentiment_results", SentimentAnalysisResult, "created_at"),
    ("ml_clustering_results", ProductClusteringResult, "created_at"),
    ("ml_price_anomalies", PriceAnomalyRecord, "created_at"),
    ("ml_price_forecasts", PriceForecastRecord, "created_at"),
    ("ml_price_recommendations", PriceRecommendationRecord, "created_at"),
)


def _table_signature(
    db: Session, model: Type[Any], timestamp_column: Optional[str]
) -> Dict[str, Any]:
    """Empreinte légère d'une table : lignes, dernier id et dernier horodatage."""
    columns = [func.count(model.id), func.max(model.id)]
    if timestamp_column:
        columns.append(func.max(getattr(model, timestamp_column)))

    row = db.execute(select(*columns)).one()
    signature: Dict[str, Any] = {
        "rows": int(row[0] or 0),
        "max_id": int(row[1] or 0),
    }
    if timestamp_column:
        value = row[2]
        if value is None:
            signature["max_ts"] = None
        elif isinstance(value, datetime):
            signature["max_ts"] = value.isoformat()
        else:
            signature["max_ts"] = str(value)
    return signature


def _job_lifecycle_signature(db: Session) -> Dict[str, Any]:
    """La fin d'un job et son statut doivent rafraîchir l'interface, pas seulement son début."""

    from sqlalchemy import func

    rows = db.execute(
        select(ScrapingJob.status, func.count(ScrapingJob.id)).group_by(ScrapingJob.status)
    ).all()
    finished = db.execute(select(func.max(ScrapingJob.finished_at))).scalar_one_or_none()
    return {
        "statuses": {str(status): int(count or 0) for status, count in rows},
        "max_finished_at": finished.isoformat() if finished is not None else None,
    }


@router.get("/version")
def get_live_version(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """
    Retourne une empreinte des données réellement stockées.

    Le frontend interroge cet endpoint à intervalle court. Tant que l'empreinte
    ne change pas, aucune requête de données n'est relancée. Dès qu'une ligne est
    ajoutée, supprimée ou qu'un horodatage change (collecte, entraînement ML,
    job de scraping), l'empreinte change et l'interface se met à jour.
    """
    signature = {
        key: _table_signature(db, model, timestamp_column)
        for key, model, timestamp_column in _TRACKED_TABLES
    }
    signature["job_lifecycle"] = _job_lifecycle_signature(db)
    serialized = json.dumps(signature, sort_keys=True, separators=(",", ":"), default=str)
    fingerprint = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]

    bind = db.get_bind()
    dialect = bind.dialect.name if bind is not None else "unknown"

    return {
        "fingerprint": fingerprint,
        "database": dialect,
        "server_time": datetime.now(timezone.utc).isoformat(),
        "changes": signature,
    }
