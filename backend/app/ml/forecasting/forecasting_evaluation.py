from __future__ import annotations

from typing import Any, Dict
import numpy as np
from app.ml.evaluation.metrics import compute_regression_metrics


def evaluate_temporal_forecast(
    y_train: np.ndarray,
    y_test: np.ndarray,
    y_pred_model: np.ndarray,
) -> Dict[str, Any]:
    """
    Évalue le modèle de prévision face à une baseline naïve (persistance = dernière valeur connue du train)
    sur une séparation strictement chronologique.
    """
    model_metrics = compute_regression_metrics(y_test, y_pred_model)
    naive_pred = np.full_like(y_test, fill_value=float(y_train[-1]), dtype=float)
    baseline_metrics = compute_regression_metrics(y_test, naive_pred)

    return {
        "model": model_metrics,
        "baseline_naive": baseline_metrics,
        "beats_baseline_mae": model_metrics["mae"] <= baseline_metrics["mae"],
        "beats_baseline_rmse": model_metrics["rmse"] <= baseline_metrics["rmse"],
    }
