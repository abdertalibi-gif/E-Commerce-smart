from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from typing import Any, Dict, Optional
import joblib
import numpy as np
from sklearn.preprocessing import StandardScaler
from sqlalchemy.orm import Session

from app.models.ml_models import ModelTrainingRun, ProductClusteringResult
from app.ml.clustering.clustering_evaluation import select_optimal_k_by_silhouette
from app.ml.preprocessing.feature_engineering import build_product_feature_matrix

ARTIFACTS_DIR = os.path.abspath(
    os.getenv("ML_ARTIFACTS_DIR")
    or os.path.join(os.path.dirname(__file__), "../artifacts")
)
CLUSTERING_MODEL_PATH = os.path.join(ARTIFACTS_DIR, "kmeans_model.joblib")
SCALER_PATH = os.path.join(ARTIFACTS_DIR, "kmeans_scaler.joblib")

MIN_PRODUCTS_FOR_CLUSTERING = 4


def train_product_clustering(
    db: Session,
    n_clusters: Optional[int] = None,
    model_path: Optional[str] = None,
    scaler_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Segmentation K-Means sur variables normalisées (StandardScaler) :
    - Exclut les produits sans prix valide et isole une seule devise (pas de mélange MAD/EUR/USD).
    - N'invente pas de valeurs par défaut (100.0 / 4.0 / 5).
    - Sélectionne K via Silhouette Score si n_clusters n'est pas imposé.
    """
    m_path = model_path or CLUSTERING_MODEL_PATH
    s_path = scaler_path or SCALER_PATH
    os.makedirs(os.path.dirname(m_path), exist_ok=True)
    df, meta = build_product_feature_matrix(db)

    if df.empty or len(df) < MIN_PRODUCTS_FOR_CLUSTERING:
        msg = (
            f"Données insuffisantes pour le clustering K-Means : {len(df)} produits exploitables "
            f"(minimum requis : {MIN_PRODUCTS_FOR_CLUSTERING} dans une même devise)."
        )
        db.query(ProductClusteringResult).delete()
        db.add(
            ModelTrainingRun(
                model_type="clustering",
                status="insufficient_data",
                metrics_json=json.dumps({
                    "model_name": "KMeans + StandardScaler",
                    "model_version": "1.1.0",
                    "n_observations": len(df),
                    "validation_status": "insufficient_data",
                    "usable_products": len(df),
                    "metadata": meta,
                }),
                error_message=msg,
            )
        )
        db.commit()
        return {"status": "insufficient_data", "message": msg, "usable_products": len(df)}

    feature_cols = [
        "avg_price",
        "price_spread",
        "review_count",
        "availability_ratio",
    ]
    if meta.get("has_any_rating"):
        feature_cols.insert(2, "avg_rating_imputed")
    X = df[feature_cols].to_numpy(dtype=float)

    # Vérifier qu'il existe au moins 3 vecteurs distincts pour éviter un K-Means dégénéré
    distinct_rows = len(np.unique(X, axis=0))
    if distinct_rows < 3:
        msg = "Variance nulle ou profils identiques insuffisants pour une segmentation K-Means."
        db.query(ProductClusteringResult).delete()
        db.add(
            ModelTrainingRun(
                model_type="clustering",
                status="insufficient_data",
                metrics_json=json.dumps({
                    "model_name": "KMeans + StandardScaler",
                    "model_version": "1.1.0",
                    "n_observations": len(df),
                    "validation_status": "insufficient_data",
                    "distinct_profiles": distinct_rows,
                }),
                error_message=msg,
            )
        )
        db.commit()
        return {"status": "insufficient_data", "message": msg}

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    k_min = 2 if n_clusters is None else max(2, min(n_clusters, distinct_rows - 1))
    k_max = min(5, distinct_rows - 1) if n_clusters is None else k_min

    best_k, best_score, k_scores, kmeans, labels = select_optimal_k_by_silhouette(
        X_scaled, k_min=k_min, k_max=k_max
    )

    if best_score <= 0.0:
        msg = (
            f"Séparation des clusters non valide (silhouette_score={best_score:.4f} <= 0). "
            "Segmentation refusée."
        )
        db.query(ProductClusteringResult).delete()
        db.add(
            ModelTrainingRun(
                model_type="clustering",
                status="insufficient_data",
                metrics_json=json.dumps({
                    "model_name": "KMeans + StandardScaler",
                    "model_version": "1.1.0",
                    "n_observations": len(df),
                    "validation_status": "unvalidated",
                    "silhouette_score": best_score,
                }),
                error_message=msg,
            )
        )
        db.commit()
        return {"status": "insufficient_data", "message": msg, "silhouette_score": best_score}

    # Interprétation des clusters à partir des centroïdes réels (échelle d'origine)
    centers_orig = scaler.inverse_transform(kmeans.cluster_centers_)
    global_mean_price = float(df["avg_price"].mean())

    naming_map: Dict[int, str] = {}
    cluster_interpretations: Dict[str, Any] = {}
    price_order = np.argsort([c[0] for c in centers_orig])

    rating_col_idx = feature_cols.index("avg_rating_imputed") if "avg_rating_imputed" in feature_cols else None
    reviews_col_idx = feature_cols.index("review_count")

    for rank, cid in enumerate(price_order):
        c_price = float(centers_orig[cid][0])
        c_spread = float(centers_orig[cid][1])
        c_rating = float(centers_orig[cid][rating_col_idx]) if rating_col_idx is not None else None
        c_reviews = float(centers_orig[cid][reviews_col_idx])

        if best_k == 2:
            tier = "Gamme Économique / Standard" if rank == 0 else "Gamme Supérieure / Premium"
        elif best_k == 3:
            tier = (
                "Entrée de gamme / Budget"
                if rank == 0
                else ("Milieu de gamme / Compétitif" if rank == 1 else "Haut de gamme / Premium")
            )
        else:
            tier = f"Segment Prix #{rank + 1}"

        naming_map[int(cid)] = tier
        cluster_interpretations[tier] = {
            "cluster_id": int(cid),
            "mean_price": round(c_price, 2),
            "mean_spread": round(c_spread, 2),
            "mean_rating": round(c_rating, 2) if c_rating is not None else None,
            "mean_reviews": round(c_reviews, 1),
            "relative_to_market_pct": round(((c_price - global_mean_price) / max(1e-9, global_mean_price)) * 100.0, 1),
        }

    db.query(ProductClusteringResult).delete()
    results_summary: Dict[str, int] = {}
    prod_ids = df["product_id"].tolist()

    for idx, (pid, lbl_idx) in enumerate(zip(prod_ids, labels)):
        cid = int(lbl_idx)
        c_label = naming_map[cid]
        dist = float(np.linalg.norm(X_scaled[idx] - kmeans.cluster_centers_[cid]))
        db.add(
            ProductClusteringResult(
                product_id=int(pid),
                cluster_id=cid,
                cluster_label=c_label,
                distance_to_center=round(dist, 4),
            )
        )
        results_summary[c_label] = results_summary.get(c_label, 0) + 1

    joblib.dump(kmeans, m_path)
    joblib.dump(scaler, s_path)

    validation_status = "validated" if best_score >= 0.25 and len(df) >= 12 else "pilot_unvalidated"
    metrics = {
        "model_name": "KMeans + StandardScaler",
        "model_version": "1.1.0",
        "dataset_source": f"products + prices (currency={meta['currency']}, verification_status='verified')",
        "n_observations": len(df),
        "features": feature_cols,
        "features_used": feature_cols,
        "artifact_path": m_path,
        "validation_status": validation_status,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "currency": meta["currency"],
        "usable_products": len(df),
        "selection_method": "silhouette_score_search" if n_clusters is None else "fixed_k",
        "n_clusters": int(best_k),
        "silhouette_score": best_score,
        "k_candidates_scores": k_scores,
        "cluster_distribution": results_summary,
        "cluster_interpretations": cluster_interpretations,
        "data_metadata": meta,
    }

    with open(f"{m_path}.meta.json", "w", encoding="utf-8") as mf:
        json.dump(metrics, mf, ensure_ascii=False, indent=2)

    db.add(
        ModelTrainingRun(
            model_type="clustering",
            status="success",
            metrics_json=json.dumps(metrics),
        )
    )
    db.commit()

    return {"status": "success", "metrics": metrics}
