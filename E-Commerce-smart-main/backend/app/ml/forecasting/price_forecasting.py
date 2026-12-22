from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any, Dict, List, Optional
import numpy as np
from sklearn.linear_model import Ridge
from sqlalchemy.orm import Session

from app.models.ml_models import ModelTrainingRun, PriceForecastRecord
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.ml.forecasting.forecasting_evaluation import evaluate_temporal_forecast

MIN_FORECAST_POINTS = 6


def _to_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def forecast_product_price(
    db: Session,
    product_id: int,
    seller_id: Optional[int] = None,
    persist: bool = False,
) -> Dict[str, Any]:
    """
    Prévision temporelle des prix par régression Ridge sur temps réel écoulé :
    - Sépare strictement par (product_id, seller_id, currency) pour ne jamais mélanger plusieurs vendeurs.
    - Utilise les dates réelles (jours écoulés depuis t0) plutôt qu'un index entier artificiel.
    - Exige >= 6 relevés distincts chronologiques pour la séparation Train/Test temporelle (sans fuite).
    - N'écrit en base que si `persist=True` (endpoints GET strictement en lecture seule).
    """
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        return {"status": "not_found", "message": "Product not found."}

    raw_history = (
        db.query(PriceHistory)
        .filter(
            PriceHistory.product_id == product_id,
            PriceHistory.verification_status == "verified",
        )
        .order_by(PriceHistory.collected_at.asc(), PriceHistory.id.asc())
        .all()
    )

    if not raw_history:
        return {
            "status": "insufficient_data",
            "product_id": product_id,
            "observations": 0,
            "min_required": MIN_FORECAST_POINTS,
            "message": "Aucun historique de prix disponible pour ce produit.",
        }

    # Grouper strictement par (seller_id, currency) pour éviter de mélanger deux vendeurs
    pair_buckets: Dict[tuple[int, str], List[PriceHistory]] = {}
    for ph in raw_history:
        curr = (ph.currency or "").upper().strip()
        if not curr or ph.price is None or float(ph.price) <= 0:
            continue
        if seller_id is not None and ph.seller_id != seller_id:
            continue
        pair_buckets.setdefault((ph.seller_id, curr), []).append(ph)

    if not pair_buckets:
        return {
            "status": "insufficient_data",
            "product_id": product_id,
            "observations": 0,
            "min_required": MIN_FORECAST_POINTS,
            "message": "Aucun historique valide avec devise explicite pour ce produit/vendeur.",
        }

    best_key = max(pair_buckets, key=lambda k: len(pair_buckets[k]))
    chosen_seller_id, target_currency = best_key
    history = pair_buckets[best_key]

    distinct_timestamps = {_to_utc(ph.collected_at) for ph in history}
    if len(history) < MIN_FORECAST_POINTS or len(distinct_timestamps) < MIN_FORECAST_POINTS:
        return {
            "status": "insufficient_data",
            "product_id": product_id,
            "seller_id": chosen_seller_id,
            "currency": target_currency,
            "observations": len(history),
            "min_required": MIN_FORECAST_POINTS,
            "message": (
                f"Historique insuffisant ({len(history)}/{MIN_FORECAST_POINTS} relevés chronologiques "
                f"pour le vendeur #{chosen_seller_id} en {target_currency}) pour une prévision fiable."
            ),
        }

    dates = [_to_utc(ph.collected_at) for ph in history]
    t0 = dates[0]
    span_days = (dates[-1] - t0).total_seconds() / 86400.0
    if span_days <= 0:
        return {
            "status": "insufficient_data",
            "product_id": product_id,
            "seller_id": chosen_seller_id,
            "currency": target_currency,
            "observations": len(history),
            "min_required": MIN_FORECAST_POINTS,
            "message": "Dates de collecte identiques : étendue temporelle nulle pour modéliser une évolution.",
        }

    prices = np.array([float(ph.price) for ph in history], dtype=float)
    elapsed_days = np.array([(d - t0).total_seconds() / 86400.0 for d in dates], dtype=float).reshape(-1, 1)

    # Séparation STRICTEMENT chronologique : 80% Train (min 4), 20% Test (min 2)
    test_len = max(2, int(round(len(prices) * 0.2)))
    split_idx = len(prices) - test_len
    y_train, y_test = prices[:split_idx], prices[split_idx:]
    X_train, X_test = elapsed_days[:split_idx], elapsed_days[split_idx:]

    eval_model = Ridge(alpha=1.0)
    eval_model.fit(X_train, y_train)
    y_pred_test = eval_model.predict(X_test)

    eval_res = evaluate_temporal_forecast(y_train=y_train, y_test=y_test, y_pred_model=y_pred_test)
    mae = eval_res["model"]["mae"]
    rmse = eval_res["model"]["rmse"]
    beats_baseline = bool(eval_res["beats_baseline_mae"])
    validation_status = "validated" if beats_baseline else "failed_baseline"

    # Ré-entraînement sur la série validée pour projeter les 3 prochains pas temporels
    final_model = Ridge(alpha=1.0)
    final_model.fit(elapsed_days, prices)

    forecasts: List[Dict[str, Any]] = []
    last_date = dates[-1]
    last_elapsed = float(elapsed_days[-1][0])
    avg_step_days = max(1, int(round(span_days / max(1, len(dates) - 1))))

    if persist:
        db.query(PriceForecastRecord).filter(PriceForecastRecord.product_id == product_id).delete()

    for step in range(1, 4):
        future_date = last_date + timedelta(days=avg_step_days * step)
        future_x = np.array([[last_elapsed + avg_step_days * step]], dtype=float)
        predicted = max(1.0, float(final_model.predict(future_x)[0]))
        base_err = rmse if rmse > 0 else max(0.5, float(np.std(prices)) * 0.1)
        band = float(base_err * (1.2 + 0.15 * (step - 1)))
        lower = max(1.0, predicted - band)
        upper = predicted + band

        if persist:
            db.add(
                PriceForecastRecord(
                    product_id=product_id,
                    forecast_date=future_date.strftime("%Y-%m-%d"),
                    predicted_price=round(predicted, 2),
                    lower_bound=round(lower, 2),
                    upper_bound=round(upper, 2),
                    mae=mae,
                    rmse=rmse,
                )
            )
        forecasts.append(
            {
                "date": future_date.strftime("%Y-%m-%d"),
                "predicted_price": round(predicted, 2),
                "lower_bound": round(lower, 2),
                "upper_bound": round(upper, 2),
            }
        )

    if persist:
        db.add(
            ModelTrainingRun(
                model_type="forecasting",
                status="success",
                metrics_json=json.dumps({
                    "model_name": "Ridge Regression (Elapsed Days)",
                    "model_version": "1.1.0",
                    "product_id": product_id,
                    "seller_id": chosen_seller_id,
                    "currency": target_currency,
                    "n_observations": len(history),
                    "features": ["elapsed_days"],
                    "mae": mae,
                    "rmse": rmse,
                    "beats_baseline_mae": beats_baseline,
                    "validation_status": validation_status,
                }),
            )
        )
        db.commit()

    return {
        "status": "success",
        "model_name": "Ridge Regression (Elapsed Days)",
        "model_version": "1.1.0",
        "validation_status": validation_status,
        "product_id": product_id,
        "seller_id": chosen_seller_id,
        "product_name": product.name,
        "currency": target_currency,
        "observations": len(history),
        "period_start": dates[0].isoformat(),
        "period_end": dates[-1].isoformat(),
        "train_size": len(y_train),
        "test_size": len(y_test),
        "metrics": {
            "mae": mae,
            "rmse": rmse,
            "mape_pct": eval_res["model"]["mape_pct"],
            "baseline_naive_mae": eval_res["baseline_naive"]["mae"],
            "baseline_naive_rmse": eval_res["baseline_naive"]["rmse"],
            "beats_baseline_mae": beats_baseline,
        },
        "forecasts": forecasts,
        "limitation_note": (
            None
            if beats_baseline
            else "Attention : ce modèle Ridge ne bat pas la baseline naïve (persistance) sur le jeu de test."
        ),
    }
