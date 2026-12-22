from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Dict, List
import numpy as np
from sklearn.ensemble import IsolationForest
from sqlalchemy.orm import Session

from app.models.ml_models import ModelTrainingRun, PriceAnomalyRecord
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.ml.anomaly.anomaly_evaluation import summarize_anomalies


MIN_SERIES_POINTS = 5
MIN_CATEGORY_PEER_POINTS = 5


def _detect_outliers_in_group(
    group_rows: List[Dict[str, Any]],
    scope_label: str,
    contamination: float = 0.1,
) -> List[Dict[str, Any]]:
    """
    Détecte les anomalies au sein d'un groupe homogène (même produit ou même catégorie + même devise).
    Combine IQR (1.5 * IQR) et IsolationForest pour éviter d'étiqueter un produit légitimement moins cher comme anomalie.
    """
    arr = np.array([r["price"] for r in group_rows], dtype=float).reshape(-1, 1)
    median_ref = float(np.median(arr))
    q1 = float(np.percentile(arr, 25))
    q3 = float(np.percentile(arr, 75))
    iqr = q3 - q1

    if iqr == 0.0 and float(np.std(arr)) == 0.0:
        return []

    lower_iqr = q1 - 1.5 * iqr
    upper_iqr = q3 + 1.5 * iqr

    iso = IsolationForest(contamination=contamination, random_state=42)
    iso_preds = iso.fit_predict(arr)
    iso_scores = iso.score_samples(arr)

    detected: List[Dict[str, Any]] = []
    for idx, row in enumerate(group_rows):
        obs = float(row["price"])
        is_iqr_outlier = iqr > 0 and (obs < lower_iqr or obs > upper_iqr)
        is_iso_outlier = iso_preds[idx] == -1

        # Si IQR > 0, exiger soit les deux signaux soit un écart >= 25% par rapport à la médiane du groupe comparable
        pct_gap = ((obs - median_ref) / median_ref) * 100.0 if median_ref > 0 else 0.0
        if (is_iqr_outlier and is_iso_outlier) or (is_iqr_outlier and abs(pct_gap) >= 25.0):
            detected.append(
                {
                    "product_id": row["product_id"],
                    "observed_price": round(obs, 2),
                    "reference_price": round(median_ref, 2),
                    "absolute_gap": round(obs - median_ref, 2),
                    "pct_gap": round(pct_gap, 2),
                    "anomaly_score": round(float(abs(iso_scores[idx])), 4),
                    "method": f"IsolationForest + IQR ({scope_label})",
                    "anomaly_date": row["collected_at"],
                }
            )
    return detected


def detect_price_anomalies(db: Session, contamination: float = 0.1) -> Dict[str, Any]:
    """
    Détection d'anomalies strictement entre observations comparables :
    1) Série temporelle d'un même (product_id, currency) si >= 5 points.
    2) Pair-à-pair dans un même (category, currency) si >= 5 points et que le produit n'a pas déjà 5 points propres.
    Ne mélange jamais des catégories hétérogènes ni des devises différentes.
    """
    products = {p.id: p for p in db.query(Product).all()}
    prices = (
        db.query(PriceHistory)
        .filter(PriceHistory.verification_status == "verified")
        .order_by(PriceHistory.collected_at.asc())
        .all()
    )

    if not prices or not products:
        msg = "Aucun historique de prix disponible pour la détection d'anomalies."
        db.query(PriceAnomalyRecord).delete()
        db.add(ModelTrainingRun(model_type="anomaly", status="insufficient_data", error_message=msg))
        db.commit()
        return {"status": "insufficient_data", "message": msg}

    # Grouper par (product_id, currency) sans jamais inventer 'MAD'
    by_product: Dict[tuple[int, str], List[Dict[str, Any]]] = {}
    by_category: Dict[tuple[str, str], List[Dict[str, Any]]] = {}

    for ph in prices:
        p = products.get(ph.product_id)
        if not p or ph.price is None or float(ph.price) <= 0:
            continue
        curr = (ph.currency or "").upper().strip()
        if not curr:
            continue
        row = {
            "price_id": ph.id,
            "product_id": ph.product_id,
            "category": p.category,
            "currency": curr,
            "price": float(ph.price),
            "collected_at": ph.collected_at,
        }
        by_product.setdefault((ph.product_id, curr), []).append(row)
        by_category.setdefault((p.category, curr), []).append(row)

    all_detected: List[Dict[str, Any]] = []
    analyzed_price_ids: set[int] = set()
    products_covered_by_series: set[tuple[int, str]] = set()

    # 1. Analyse intra-produit (série historique propre)
    for key, group_rows in by_product.items():
        if len(group_rows) >= MIN_SERIES_POINTS:
            products_covered_by_series.add(key)
            for r in group_rows:
                analyzed_price_ids.add(r["price_id"])
            all_detected.extend(
                _detect_outliers_in_group(group_rows, scope_label="Série Produit", contamination=contamination)
            )

    # 2. Analyse intra-catégorie (produits comparables de même catégorie & devise)
    for (cat, curr), group_rows in by_category.items():
        remaining = [r for r in group_rows if (r["product_id"], curr) not in products_covered_by_series]
        if len(remaining) >= MIN_CATEGORY_PEER_POINTS:
            for r in remaining:
                analyzed_price_ids.add(r["price_id"])
            all_detected.extend(
                _detect_outliers_in_group(
                    remaining,
                    scope_label=f"Catégorie {cat} ({curr})",
                    contamination=contamination,
                )
            )

    if len(analyzed_price_ids) == 0:
        msg = (
            "Données insuffisantes : aucun produit ni aucune catégorie homogène n'atteint "
            f"le seuil de {MIN_SERIES_POINTS} observations comparables dans une même devise."
        )
        db.query(PriceAnomalyRecord).delete()
        db.add(
            ModelTrainingRun(
                model_type="anomaly",
                status="insufficient_data",
                metrics_json=json.dumps({
                    "model_name": "IsolationForest + IQR",
                    "model_version": "1.1.0",
                    "n_observations": 0,
                    "validation_status": "insufficient_data",
                }),
                error_message=msg,
            )
        )
        db.commit()
        return {"status": "insufficient_data", "message": msg, "observations_analyzed": 0}

    db.query(PriceAnomalyRecord).delete()
    for item in all_detected:
        db.add(
            PriceAnomalyRecord(
                product_id=item["product_id"],
                observed_price=item["observed_price"],
                reference_price=item["reference_price"],
                absolute_gap=item["absolute_gap"],
                pct_gap=item["pct_gap"],
                anomaly_score=item["anomaly_score"],
                method=item["method"],
                anomaly_date=item["anomaly_date"],
            )
        )

    summary = summarize_anomalies(all_detected, total_checked=len(analyzed_price_ids))
    summary.update(
        {
            "model_name": "IsolationForest + IQR",
            "model_version": "1.1.0",
            "dataset_source": "prices (verification_status='verified', grouped by product/category + currency)",
            "n_observations": len(analyzed_price_ids),
            "features": ["price"],
            "validation_status": "validated" if len(analyzed_price_ids) >= 15 else "pilot_unvalidated",
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "parameters": {
                "contamination": contamination,
                "iqr_multiplier": 1.5,
                "min_group_observations": MIN_SERIES_POINTS,
            },
        }
    )

    db.add(
        ModelTrainingRun(
            model_type="anomaly",
            status="success",
            metrics_json=json.dumps(summary),
        )
    )
    db.commit()

    return {"status": "success", **summary}
