from __future__ import annotations

import os
from typing import Any, Dict, Optional
import joblib
import numpy as np

from app.ml.preprocessing.text_preprocessing import clean_text, detect_language_simple

ARTIFACTS_DIR = os.path.abspath(
    os.getenv("ML_ARTIFACTS_DIR")
    or os.path.join(os.path.dirname(__file__), "../artifacts")
)
MODEL_PATH = os.path.join(ARTIFACTS_DIR, "sentiment_model.joblib")
VECTORIZER_PATH = os.path.join(ARTIFACTS_DIR, "tfidf_vectorizer.joblib")


def artifacts_exist(
    model_path: Optional[str] = None,
    vectorizer_path: Optional[str] = None,
) -> bool:
    m_path = model_path or MODEL_PATH
    v_path = vectorizer_path or VECTORIZER_PATH
    return os.path.exists(m_path) and os.path.exists(v_path)


def predict_sentiment(
    text: str,
    model_path: Optional[str] = None,
    vectorizer_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Inférence purement basée sur les artefacts entraînés (TF-IDF + Logistic Regression).
    - Aucun mot-clé codé en dur ne court-circuite le modèle.
    - Si le modèle n'est pas encore entraîné, retourne honnêtement `model_not_trained`.
    """
    m_path = model_path or MODEL_PATH
    v_path = vectorizer_path or VECTORIZER_PATH
    cleaned = clean_text(text)
    if not cleaned:
        return {
            "status": "invalid_input",
            "sentiment": None,
            "confidence": None,
            "language": "unknown",
            "message": "Texte vide après nettoyage.",
        }

    lang = detect_language_simple(cleaned)

    if not artifacts_exist(model_path=m_path, vectorizer_path=v_path):
        return {
            "status": "model_not_trained",
            "sentiment": None,
            "confidence": None,
            "language": lang,
            "detected_language": lang,
            "message": "Le modèle NLP n'est pas encore entraîné sur des avis réels.",
        }

    if lang in ("darija", "ar"):
        return {
            "status": "unsupported_language",
            "sentiment": None,
            "confidence": None,
            "probabilities": {},
            "language": lang,
            "detected_language": lang,
            "cleaned_text": cleaned,
            "model_source": os.path.basename(m_path),
            "warning": (
                "Langue détectée (arabe/Darija) non couverte sémantiquement par le modèle TF-IDF FR/EN : "
                "prédiction volontairement abstenue."
            ),
            "message": (
                "Analyse impossible avec fiabilité : le texte est en arabe ou Darija et aucun corpus "
                "d'entraînement validé dans cette langue n'est disponible."
            ),
        }

    clf = joblib.load(m_path)
    vectorizer = joblib.load(v_path)

    vec = vectorizer.transform([cleaned])
    pred = str(clf.predict(vec)[0])
    probs = clf.predict_proba(vec)[0]
    confidence = round(float(np.max(probs)), 4)

    class_probs = {
        str(cls): round(float(prob), 4)
        for cls, prob in zip(clf.classes_, probs)
    }

    return {
        "status": "success",
        "sentiment": pred,
        "confidence": confidence,
        "probabilities": class_probs,
        "language": lang,
        "detected_language": lang,
        "cleaned_text": cleaned,
        "model_source": os.path.basename(m_path),
        "warning": None,
    }
