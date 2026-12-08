from __future__ import annotations

from typing import Any, Dict, List
from app.ml.evaluation.metrics import compute_classification_metrics


def evaluate_sentiment_predictions(
    y_true: List[str],
    y_pred: List[str],
    classes: List[str],
) -> Dict[str, Any]:
    return compute_classification_metrics(y_true=y_true, y_pred=y_pred, labels=classes)
