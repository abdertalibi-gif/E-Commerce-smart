from __future__ import annotations

from typing import Dict, List, Tuple
import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score


def select_optimal_k_by_silhouette(
    X_scaled: np.ndarray,
    k_min: int = 2,
    k_max: int = 5,
) -> Tuple[int, float, Dict[int, float], KMeans, np.ndarray]:
    """
    Teste K in [k_min, min(k_max, n_samples - 1)] et sélectionne K maximisant le Silhouette Score.
    """
    n_samples = len(X_scaled)
    max_allowed_k = min(k_max, n_samples - 1)
    if max_allowed_k < 2:
        raise ValueError("Au moins 3 échantillons distincts sont nécessaires pour sélectionner K >= 2.")

    best_k = k_min
    best_score = -1.0
    best_model: KMeans | None = None
    best_labels: np.ndarray | None = None
    k_scores: Dict[int, float] = {}

    for k in range(k_min, max_allowed_k + 1):
        model = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = model.fit_predict(X_scaled)
        if len(set(labels)) < 2 or len(set(labels)) >= n_samples:
            score = 0.0
        else:
            score = float(silhouette_score(X_scaled, labels))
        k_scores[k] = round(score, 4)
        if score > best_score:
            best_score = score
            best_k = k
            best_model = model
            best_labels = labels

    assert best_model is not None and best_labels is not None
    return best_k, round(best_score, 4), k_scores, best_model, best_labels
