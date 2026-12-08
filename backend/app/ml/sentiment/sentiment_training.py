from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional
import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sqlalchemy.orm import Session

from app.models.ml_models import ModelTrainingRun, SentimentAnalysisResult
from app.models.review import Review
from app.ml.preprocessing.data_cleaning import clean_reviews_dataframe
from app.ml.preprocessing.text_preprocessing import clean_text, summarize_languages
from app.ml.sentiment.sentiment_evaluation import evaluate_sentiment_predictions
from app.ml.sentiment.sentiment_model import MODEL_PATH, VECTORIZER_PATH

MIN_REVIEWS_FOR_TRAINING = 12
MIN_PER_CLASS = 2


def train_sentiment_model(
    db: Session,
    model_path: Optional[str] = None,
    vectorizer_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Entraîne le modèle TF-IDF + LogisticRegression EXCLUSIVEMENT sur les avis réels en base.
    - Aucun corpus synthétique/bootstrap n'est injecté.
    - Si les avis réels sont insuffisants ou monoclasses, retourne `insufficient_data` sans créer d'artefact fictif.
    """
    m_path = model_path or MODEL_PATH
    v_path = vectorizer_path or VECTORIZER_PATH
    os.makedirs(os.path.dirname(m_path), exist_ok=True)
    raw_reviews = db.query(Review).filter(Review.verification_status == "verified").all()

    df_raw = pd.DataFrame(
        [
            {
                "id": r.id,
                "product_id": r.product_id,
                "rating": r.rating,
                "review_text": r.review_text,
            }
            for r in raw_reviews
        ]
    )
    cleaned_df, clean_stats = clean_reviews_dataframe(df_raw)

    if len(cleaned_df) < MIN_REVIEWS_FOR_TRAINING:
        msg = (
            f"Données insuffisantes : {len(cleaned_df)} avis réels valides en base "
            f"(minimum requis : {MIN_REVIEWS_FOR_TRAINING}). Aucun corpus synthétique injecté."
        )
        run_record = ModelTrainingRun(
            model_type="sentiment",
            status="insufficient_data",
            metrics_json=json.dumps({"valid_reviews": len(cleaned_df), "cleaning": clean_stats}),
            error_message=msg,
        )
        db.add(run_record)
        db.commit()
        return {"status": "insufficient_data", "message": msg, "valid_reviews": len(cleaned_df)}

    texts: List[str] = [clean_text(t) for t in cleaned_df["review_text"].tolist()]
    # Supervision faible documentée via la note étoilée en l'absence de labels manuels explicites
    labels: List[str] = [
        "positive" if int(rt) >= 4 else ("negative" if int(rt) <= 2 else "neutral")
        for rt in cleaned_df["rating"].tolist()
    ]

    class_counts: Dict[str, int] = {}
    for lbl in labels:
        class_counts[lbl] = class_counts.get(lbl, 0) + 1

    valid_classes = [c for c, cnt in class_counts.items() if cnt >= MIN_PER_CLASS]
    if len(valid_classes) < 2:
        msg = (
            f"Déséquilibre ou classe unique ({class_counts}) : au moins 2 classes avec "
            f"{MIN_PER_CLASS}+ exemples chacune sont requises pour une évaluation Train/Test."
        )
        run_record = ModelTrainingRun(
            model_type="sentiment",
            status="insufficient_data",
            metrics_json=json.dumps({"class_counts": class_counts}),
            error_message=msg,
        )
        db.add(run_record)
        db.commit()
        return {"status": "insufficient_data", "message": msg, "class_counts": class_counts}

    # Filtrer les classes sous-représentées (< MIN_PER_CLASS) avant split stratifié
    filtered_pairs = [(t, l) for t, l in zip(texts, labels) if class_counts[l] >= MIN_PER_CLASS]
    f_texts = [p[0] for p in filtered_pairs]
    f_labels = [p[1] for p in filtered_pairs]

    # S'assurer que test_size >= nombre de classes pour stratify
    n_classes = len(set(f_labels))
    test_size = max(0.25, n_classes / len(f_texts))
    if test_size >= 0.5:
        test_size = 0.3

    X_train, X_test, y_train, y_test = train_test_split(
        f_texts,
        f_labels,
        test_size=test_size,
        random_state=42,
        stratify=f_labels,
    )

    vectorizer = TfidfVectorizer(max_features=2500, ngram_range=(1, 2), min_df=1)
    X_train_vec = vectorizer.fit_transform(X_train)
    X_test_vec = vectorizer.transform(X_test)

    clf = LogisticRegression(max_iter=500, C=1.0, class_weight="balanced", random_state=42)
    clf.fit(X_train_vec, y_train)

    y_pred = [str(p) for p in clf.predict(X_test_vec)]
    ordered_classes = sorted(list(set(f_labels)))
    eval_metrics = evaluate_sentiment_predictions(y_true=y_test, y_pred=y_pred, classes=ordered_classes)

    joblib.dump(clf, m_path)
    joblib.dump(vectorizer, v_path)

    lang_dist = summarize_languages(f_texts)

    # Persister les prédictions sur les avis de la base (sans fuite, inférence informative)
    db.query(SentimentAnalysisResult).delete()
    all_vecs = vectorizer.transform([clean_text(r.review_text) for r in raw_reviews if r.review_text])
    valid_reviews = [r for r in raw_reviews if r.review_text]
    if valid_reviews:
        all_preds = clf.predict(all_vecs)
        all_probs = clf.predict_proba(all_vecs)
        for rev_obj, pred_lbl, prob_row in zip(valid_reviews, all_preds, all_probs):
            db.add(
                SentimentAnalysisResult(
                    product_id=rev_obj.product_id,
                    review_id=rev_obj.id,
                    sentiment=str(pred_lbl),
                    confidence=round(float(max(prob_row)), 4),
                    model_name="TF-IDF + LogisticRegression",
                )
            )

    metrics = {
        **eval_metrics,
        "train_samples": len(X_train),
        "test_samples": len(X_test),
        "total_annotated_samples": len(f_texts),
        "class_distribution": class_counts,
        "language_distribution": lang_dist,
        "labeling_method": "weak_supervision_star_rating_proxy",
        "limitation_note": (
            "Labels dérivés des notes étoilées (>=4 positif, 3 neutre, <=2 négatif) en l'absence "
            "d'annotation manuelle dédiée ; la Darija n'est pas modélisée sémantiquement."
        ),
    }

    run_record = ModelTrainingRun(
        model_type="sentiment",
        status="success",
        metrics_json=json.dumps(metrics),
    )
    db.add(run_record)
    db.commit()

    return {"status": "success", "metrics": metrics}
