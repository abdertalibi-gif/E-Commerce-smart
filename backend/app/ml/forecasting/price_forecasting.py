from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List
import numpy as np
from sklearn.linear_model import Ridge
from sqlalchemy.orm import Session

from app.models.ml_models import PriceForecastRecord
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.ml.forecasting.forecasting_evaluation import evaluate_temporal_forecast

MIN_FORECAST_POINTS = 6


def forecast_product_price(db: Session, product_id: int) -> Dict[str, Any]:
    """
    Prévision temporelle des prix par régression Ridge sur index chronologique :
    - Filtre sur la devise principale du produit (ne mélange jamais plusieurs devises).
    - Exige au moins 6 relevés chronologiques pour garantir une séparation Train/Test temporelle valide (sans fuite).
    - Compare systématiquement avec une baseline naïve (dernière valeur observée du Train).
    - Ne génère jamais de prévision ni de métrique fictive si len < 6 : retourne `insufficient_data`.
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
        .order_by(PriceHistory.collected_at.asc())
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

    # Isoler la devise majoritaire de ce produit
    curr_counts: Dict[str, int] = {}
    for ph in raw_history:
        c = (ph.currency or "MAD").upper().strip()
        curr_counts[c] = curr_counts.get(c, 0) + 1
    target_currency = max(curr_counts, key=curr_counts.get)

    history = [
        ph
        for ph in raw_history
        if (ph.currency or "MAD").upper().strip() == target_currency and float(ph.price) > 0
    ]

    if len(history) < MIN_FORECAST_POINTS:
        return {
            "status": "insufficient_data",
            "product_id": product_id,
            "currency": target_currency,
            "observations": len(history),
            "min_required": MIN_FORECAST_POINTS,
            "message": (
                f"Historique insuffisant ({len(history)}/{MIN_FORECAST_POINTS} points en {target_currency}) "
                "pour une séparation Train/Test temporelle fiable."
            ),
        }

    prices = np.array([float(ph.price) for ph in history], dtype=float)
    dates = [ph.collected_at for ph in history]

    # Séparation STRICTEMENT chronologique : 80% Train (min 4), 20% Test (min 2)
    test_len = max(2, int(round(len(prices) * 0.2)))
    split_idx = len(prices) - test_len
    y_train, y_test = prices[:split_idx], prices[split_idx:]
    X_train = np.arange(len(y_train), dtype=float).reshape(-1, 1)
    X_test = np.arange(len(y_train), len(prices), dtype=float).reshape(-1, 1)

    eval_model = Ridge(alpha=1.0)
    eval_model.fit(X_train, y_train)
    y_pred_test = eval_model.predict(X_test)

    eval_res = evaluate_temporal_forecast(y_train=y_train, y_test=y_test, y_pred_model=y_pred_test)
    mae = eval_res["model"]["mae"]
    rmse = eval_res["model"]["rmse"]

    # Ré-entraînement final sur toute la série validée pour projeter les 3 prochains pas
    X_full = np.arange(len(prices), dtype=float).reshape(-1, 1)
    final_model = Ridge(alpha=1.0)
    final_model.fit(X_full, prices)

    db.query(PriceForecastRecord).filter(PriceForecastRecord.product_id == product_id).delete()
    forecasts: List[Dict[str, Any]] = []
    last_date = dates[-1]
    avg_step_days = max(
        1,
        int(round((dates[-1] - dates[0]).total_seconds() / 86400.0 / max(1, len(dates) - 1))),
    )

    for step in range(1, 4):
        future_date = last_date + timedelta(days=avg_step_days * step)
        future_x = np.array([[float(len(prices) + step - 1)]])
        predicted = max(1.0, float(final_model.predict(future_x)[0]))
        band = float(rmse * 1.2) if rmse > 0 else 0.0
        lower = max(1.0, predicted - band)
        upper = predicted + band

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

    db.commit()
    return {
        "status": "success",
        "product_id": product_id,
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
            "beats_baseline_mae": eval_res["beats_baseline_mae"],
        },
        "forecasts": forecasts,
    }
