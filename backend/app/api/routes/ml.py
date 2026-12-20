from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_scraper_auth
from app.models.ml_models import (
    ModelTrainingRun,
    PriceAnomalyRecord,
    PriceForecastRecord,
    PriceRecommendationRecord,
    ProductClusteringResult,
    SentimentAnalysisResult,
)
from app.models.product import Product
from app.models.review import Review
from app.models.seller import Seller
from app.ml.analysis.data_quality import assess_data_quality
from app.ml.analysis.eda import run_eda_analysis
from app.ml.anomaly.price_anomaly import detect_price_anomalies
from app.ml.clustering.product_clustering import (
    CLUSTERING_MODEL_PATH,
    SCALER_PATH,
    train_product_clustering,
)
from app.ml.forecasting.price_forecasting import forecast_product_price
from app.ml.preprocessing.text_preprocessing import summarize_languages
from app.ml.recommendations.price_recommendations import generate_price_recommendations
from app.ml.sentiment.sentiment_model import (
    MODEL_PATH as SENTIMENT_MODEL_PATH,
    VECTORIZER_PATH as SENTIMENT_VECTORIZER_PATH,
    artifacts_exist as sentiment_artifacts_exist,
    predict_sentiment,
)
from app.ml.sentiment.sentiment_training import train_sentiment_model

router = APIRouter(prefix="/ml", tags=["Machine Learning & NLP"])


class PredictSentimentRequest(BaseModel):
    text: str = Field(min_length=2, max_length=2000)


def _latest_run_by_type(db: Session, model_type: str) -> Optional[ModelTrainingRun]:
    return (
        db.query(ModelTrainingRun)
        .filter(ModelTrainingRun.model_type == model_type)
        .order_by(ModelTrainingRun.trained_at.desc(), ModelTrainingRun.id.desc())
        .first()
    )


def _parse_metrics(run: Optional[ModelTrainingRun]) -> Optional[Dict[str, Any]]:
    if not run or not run.metrics_json:
        return None
    try:
        return json.loads(run.metrics_json)
    except json.JSONDecodeError:
        return None


@router.get("/status")
def get_ml_status(db: Session = Depends(get_db)):
    runs = (
        db.query(ModelTrainingRun)
        .order_by(ModelTrainingRun.trained_at.desc(), ModelTrainingRun.id.desc())
        .limit(12)
        .all()
    )
    quality = assess_data_quality(db)

    model_states: Dict[str, Dict[str, Any]] = {}
    for m_type in ("sentiment", "clustering", "anomaly", "recommendations"):
        latest = _latest_run_by_type(db, m_type)
        has_artifact = True
        if m_type == "sentiment":
            has_artifact = sentiment_artifacts_exist()
        elif m_type == "clustering":
            has_artifact = os.path.exists(CLUSTERING_MODEL_PATH) and os.path.exists(SCALER_PATH)

        if not latest:
            state = "not_trained"
        elif latest.status == "insufficient_data":
            state = "insufficient_data"
        elif latest.status == "success" and has_artifact:
            state = "ready"
        elif latest.status == "success" and not has_artifact:
            state = "not_trained"
        else:
            state = latest.status

        model_states[m_type] = {
            "state": state,
            "artifact_ready": has_artifact if m_type in ("sentiment", "clustering") else None,
            "last_trained_at": latest.trained_at.isoformat() if latest else None,
            "metrics": _parse_metrics(latest),
            "message": latest.error_message if latest and latest.error_message else None,
        }

    # Prévision : vérifier le dernier run s'il existe, sinon readiness
    latest_fc = _latest_run_by_type(db, "forecasting")
    model_states["forecasting"] = {
        "state": "ready" if quality["readiness"]["forecasting"] else "insufficient_data",
        "eligible_series": quality["counts"]["forecast_eligible_series"],
        "last_trained_at": latest_fc.trained_at.isoformat() if latest_fc else None,
        "metrics": _parse_metrics(latest_fc),
    }

    last_updated = runs[0].trained_at.isoformat() if runs else None

    return {
        "status": "online",
        "last_updated_at": last_updated,
        "models": model_states,
        "data_readiness": quality["readiness"],
        "recent_training_runs": [
            {
                "id": r.id,
                "model_type": r.model_type,
                "status": r.status,
                "trained_at": r.trained_at.isoformat(),
                "error_message": r.error_message,
            }
            for r in runs
        ],
    }


@router.get("/overview")
def get_ml_overview(db: Session = Depends(get_db)):
    eda = run_eda_analysis(db)
    anomalies_count = db.query(PriceAnomalyRecord).count()
    clusters_count = db.query(ProductClusteringResult).count()
    recommendations_count = db.query(PriceRecommendationRecord).count()
    sentiment_count = db.query(SentimentAnalysisResult).count()
    latest_run = (
        db.query(ModelTrainingRun)
        .order_by(ModelTrainingRun.trained_at.desc(), ModelTrainingRun.id.desc())
        .first()
    )
    return {
        "eda_summary": eda,
        "anomalies_detected": anomalies_count,
        "products_clustered": clusters_count,
        "recommendations_available": recommendations_count,
        "sentiment_predictions_stored": sentiment_count,
        "last_updated_at": latest_run.trained_at.isoformat() if latest_run else None,
    }


@router.get("/data-quality")
def get_data_quality(db: Session = Depends(get_db)):
    return assess_data_quality(db)


@router.get("/sentiment/overview")
def get_sentiment_overview(db: Session = Depends(get_db)):
    reviews = db.query(Review).filter(Review.verification_status == "verified").all()
    sellers = {s.id: s for s in db.query(Seller).all()}
    sent_results = db.query(SentimentAnalysisResult).all()
    latest_run = _latest_run_by_type(db, "sentiment")
    metrics = _parse_metrics(latest_run)
    model_ready = bool(latest_run and latest_run.status == "success" and sentiment_artifacts_exist())

    langs = summarize_languages([r.review_text for r in reviews if r.review_text])

    if not reviews:
        return {
            "model_status": "insufficient_data",
            "total_reviews": 0,
            "total_analyzed": 0,
            "positive": 0,
            "neutral": 0,
            "negative": 0,
            "positive_pct": 0.0,
            "neutral_pct": 0.0,
            "negative_pct": 0.0,
            "language_distribution": langs,
            "by_platform": [],
            "evaluation_metrics": metrics,
            "last_trained_at": latest_run.trained_at.isoformat() if latest_run else None,
            "message": "Aucun avis client en base de données.",
        }

    if not model_ready or not sent_results:
        status_label = (
            "insufficient_data"
            if (latest_run and latest_run.status == "insufficient_data")
            else "not_trained"
        )
        return {
            "model_status": status_label,
            "total_reviews": len(reviews),
            "total_analyzed": 0,
            "positive": 0,
            "neutral": 0,
            "negative": 0,
            "positive_pct": 0.0,
            "neutral_pct": 0.0,
            "negative_pct": 0.0,
            "language_distribution": langs,
            "by_platform": [],
            "evaluation_metrics": metrics,
            "last_trained_at": latest_run.trained_at.isoformat() if latest_run else None,
            "message": (
                latest_run.error_message
                if latest_run and latest_run.error_message
                else "Modèle NLP non entraîné. Lancez l'entraînement pour classifier les avis."
            ),
        }

    rev_map = {r.id: r for r in reviews}
    positive = sum(1 for sr in sent_results if sr.sentiment == "positive")
    neutral = sum(1 for sr in sent_results if sr.sentiment == "neutral")
    negative = sum(1 for sr in sent_results if sr.sentiment == "negative")
    total = len(sent_results)

    by_plat: Dict[str, Dict[str, int]] = {}
    for sr in sent_results:
        rev = rev_map.get(sr.review_id) if sr.review_id else None
        plat = sellers[rev.seller_id].platform if (rev and rev.seller_id in sellers) else "Autre"
        bucket = by_plat.setdefault(plat, {"positive": 0, "neutral": 0, "negative": 0, "total": 0})
        if sr.sentiment in bucket:
            bucket[sr.sentiment] += 1
        bucket["total"] += 1

    return {
        "model_status": "ready",
        "total_reviews": len(reviews),
        "total_analyzed": total,
        "positive": positive,
        "neutral": neutral,
        "negative": negative,
        "positive_pct": round((positive / max(1, total)) * 100, 1),
        "neutral_pct": round((neutral / max(1, total)) * 100, 1),
        "negative_pct": round((negative / max(1, total)) * 100, 1),
        "language_distribution": langs,
        "by_platform": [{"platform": p, **vals} for p, vals in by_plat.items()],
        "evaluation_metrics": metrics,
        "last_trained_at": latest_run.trained_at.isoformat() if latest_run else None,
    }


@router.get("/sentiment/product/{product_id}")
def get_product_sentiment(product_id: int, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Produit introuvable.")

    latest_run = _latest_run_by_type(db, "sentiment")
    model_ready = bool(latest_run and latest_run.status == "success" and sentiment_artifacts_exist())

    sent_results = (
        db.query(SentimentAnalysisResult)
        .filter(SentimentAnalysisResult.product_id == product_id)
        .all()
        if model_ready
        else []
    )
    if not sent_results:
        reviews_count = (
            db.query(Review)
            .filter(
                Review.product_id == product_id,
                Review.verification_status == "verified",
            )
            .count()
        )
        return {
            "product_id": product_id,
            "model_status": (
                "insufficient_data"
                if (latest_run and latest_run.status == "insufficient_data") or reviews_count == 0
                else "not_trained"
            ),
            "total_reviews": reviews_count,
            "total_analyzed": 0,
            "positive": 0,
            "neutral": 0,
            "negative": 0,
            "dominant_sentiment": None,
        }

    pos = sum(1 for sr in sent_results if sr.sentiment == "positive")
    neg = sum(1 for sr in sent_results if sr.sentiment == "negative")
    neu = sum(1 for sr in sent_results if sr.sentiment == "neutral")
    dominant = (
        "positive"
        if pos >= neg and pos >= neu
        else ("negative" if neg > pos and neg >= neu else "neutral")
    )
    return {
        "product_id": product_id,
        "model_status": "ready",
        "total_analyzed": len(sent_results),
        "positive": pos,
        "neutral": neu,
        "negative": neg,
        "dominant_sentiment": dominant,
    }


@router.post("/sentiment/predict")
def post_predict_sentiment(payload: PredictSentimentRequest):
    return predict_sentiment(payload.text)


@router.get("/clustering")
def get_clustering_results(db: Session = Depends(get_db)):
    latest_run = _latest_run_by_type(db, "clustering")
    metrics = _parse_metrics(latest_run)
    results = db.query(ProductClusteringResult).all()

    if not latest_run:
        return {"model_status": "not_trained", "total_clustered": 0, "clusters": [], "metrics": None}
    if latest_run.status == "insufficient_data":
        return {
            "model_status": "insufficient_data",
            "total_clustered": 0,
            "clusters": [],
            "metrics": metrics,
            "message": latest_run.error_message,
        }

    products = {p.id: p for p in db.query(Product).all()}
    items = [
        {
            "product_id": r.product_id,
            "product_name": products[r.product_id].name if r.product_id in products else "Inconnu",
            "category": products[r.product_id].category if r.product_id in products else None,
            "cluster_id": r.cluster_id,
            "cluster_label": r.cluster_label,
            "distance_to_center": r.distance_to_center,
        }
        for r in results
    ]
    return {
        "model_status": "ready",
        "total_clustered": len(items),
        "clusters": items,
        "metrics": metrics,
        "last_trained_at": latest_run.trained_at.isoformat(),
    }


@router.get("/anomalies")
def get_price_anomalies(db: Session = Depends(get_db)):
    latest_run = _latest_run_by_type(db, "anomaly")
    metrics = _parse_metrics(latest_run)
    anomalies = db.query(PriceAnomalyRecord).order_by(PriceAnomalyRecord.anomaly_date.desc()).all()

    if not latest_run:
        return {"model_status": "not_trained", "total_anomalies": 0, "anomalies": [], "metrics": None}
    if latest_run.status == "insufficient_data":
        return {
            "model_status": "insufficient_data",
            "total_anomalies": 0,
            "anomalies": [],
            "metrics": metrics,
            "message": latest_run.error_message,
        }

    products = {p.id: p for p in db.query(Product).all()}
    items = [
        {
            "id": a.id,
            "product_id": a.product_id,
            "product_name": products[a.product_id].name if a.product_id in products else "Inconnu",
            "observed_price": a.observed_price,
            "reference_price": a.reference_price,
            "absolute_gap": a.absolute_gap,
            "pct_gap": a.pct_gap,
            "anomaly_score": a.anomaly_score,
            "method": a.method,
            "date": a.anomaly_date.isoformat(),
        }
        for a in anomalies
    ]
    return {
        "model_status": "ready",
        "total_anomalies": len(items),
        "anomalies": items,
        "metrics": metrics,
        "last_trained_at": latest_run.trained_at.isoformat(),
    }


@router.get("/forecast/{product_id}")
def get_price_forecast(product_id: int, db: Session = Depends(get_db)):
    res = forecast_product_price(db, product_id, persist=False)
    if res.get("status") == "not_found":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Produit introuvable.")
    return res


@router.post("/forecast/{product_id}", dependencies=[Depends(require_scraper_auth)])
def post_price_forecast(product_id: int, db: Session = Depends(get_db)):
    res = forecast_product_price(db, product_id, persist=True)
    if res.get("status") == "not_found":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Produit introuvable.")
    return res


@router.get("/recommendations")
def list_price_recommendations(db: Session = Depends(get_db)):
    latest_run = _latest_run_by_type(db, "recommendations")
    recs = db.query(PriceRecommendationRecord).all()
    products = {p.id: p for p in db.query(Product).all()}
    if not latest_run:
        return {"model_status": "not_trained", "total": 0, "recommendations": []}
    if latest_run.status != "success" or not recs:
        return {
            "model_status": "insufficient_data",
            "total": 0,
            "recommendations": [],
            "message": "Pairs comparables insuffisants pour recommander un prix.",
        }
    return {
        "model_status": "ready",
        "total": len(recs),
        "last_trained_at": latest_run.trained_at.isoformat(),
        "recommendations": [
            {
                "product_id": r.product_id,
                "product_name": products[r.product_id].name if r.product_id in products else "Inconnu",
                "current_price": r.current_price,
                "recommended_price": r.recommended_price,
                "positioning": r.positioning,
                "explanation": r.explanation,
                "confidence": r.confidence,
            }
            for r in recs
        ],
    }


@router.get("/recommendations/{product_id}")
def get_price_recommendation(product_id: int, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Produit introuvable.")

    rec = (
        db.query(PriceRecommendationRecord)
        .filter(PriceRecommendationRecord.product_id == product_id)
        .first()
    )
    if not rec:
        latest_run = _latest_run_by_type(db, "recommendations")
        if not latest_run:
            return {
                "status": "model_not_trained",
                "product_id": product_id,
                "message": "Le moteur de recommandation n'a pas encore été exécuté via /ml/train.",
            }
        return {
            "status": "insufficient_data",
            "product_id": product_id,
            "message": "Pairs comparables insuffisants dans la même catégorie/devise pour ce produit.",
        }

    return {
        "status": "ready",
        "product_id": rec.product_id,
        "product_name": product.name,
        "current_price": rec.current_price,
        "recommended_price": rec.recommended_price,
        "positioning": rec.positioning,
        "explanation": rec.explanation,
        "confidence": rec.confidence,
    }


@router.post("/train", dependencies=[Depends(require_scraper_auth)])
def post_train_models(db: Session = Depends(get_db)):
    sent_res = train_sentiment_model(db)
    clust_res = train_product_clustering(db)
    anomaly_res = detect_price_anomalies(db)
    rec_res = generate_price_recommendations(db)

    statuses = [
        sent_res.get("status"),
        clust_res.get("status"),
        anomaly_res.get("status"),
        rec_res.get("status"),
    ]
    overall = (
        "success"
        if all(s == "success" for s in statuses)
        else ("partial" if any(s == "success" for s in statuses) else "insufficient_data")
    )

    return {
        "status": overall,
        "details": {
            "sentiment": sent_res,
            "clustering": clust_res,
            "anomalies": anomaly_res,
            "recommendations": rec_res,
        },
    }
