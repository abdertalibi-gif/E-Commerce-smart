# Sentiment Analysis Documentation
- **Approche** : Nettoyage textuel (`text_preprocessing.py`) + `TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)` + `LogisticRegression(class_weight="balanced")`.
- **Classes** : `positive`, `neutral`, `negative`.
- **Seuils** : Minimum **12 avis** réels en base et au moins **2 classes** représentées (≥ 2 exemples par classe pour le split stratifié).
- **Évaluation** : Accuracy, Precision (macro & weighted), Recall (macro & weighted), F1-score et matrice de confusion sur le Test Set.

## Limites Scientifiques Connues
1. **Supervision faible (Weak Supervision)** : Les étiquettes d'entraînement sont dérivées des notes étoilées (`rating >= 4 -> positive`, `3 -> neutral`, `<= 2 -> negative`), ce qui peut introduire du bruit sémantique (ex. avis positif textuellement avec note 3).
2. **Couverture Darija & multilingue** : La vectorisation TF-IDF fonctionne sur les lexiques français, anglais et arabes présents dans le corpus d'entraînement ; sans corpus annoté spécifiquement en Darija marocain (graphie latine ou arabe), la généralisation sur la Darija reste limitée.
3. **Absence de règle de secours statique** : Si `sentiment_model.joblib` et `tfidf_vectorizer.joblib` n'existent pas, `POST /ml/sentiment/predict` retourne `model_not_trained` sans simuler de polarité.
