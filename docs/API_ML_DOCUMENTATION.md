# API ML Documentation
Endpoints exposés sous `/api/v1/ml/*` :
- `GET /api/v1/ml/status` : état réel de chaque modèle (`not_trained`, `ready`, `insufficient_data`), présence des artefacts `.joblib`, éligibilité des données et derniers runs.
- `GET /api/v1/ml/overview` : synthèse EDA isolée par devise et compteurs persistés.
- `GET /api/v1/ml/data-quality` : audit temps réel de la base (effectifs, valeurs manquantes, doublons, devises, langues, seuils).
- `GET /api/v1/ml/sentiment/overview` : statut NLP, distribution des polarités, langues détectées, ventilation par plateforme et métriques Test Set (`accuracy`, `precision`, `recall`, `f1`, `confusion_matrix`).
- `GET /api/v1/ml/sentiment/product/{product_id}` : synthèse de sentiment pour un produit.
- `POST /api/v1/ml/sentiment/predict` : prédiction temps réel via `sentiment_model.joblib` (retourne `model_not_trained` si non entraîné).
- `GET /api/v1/ml/clustering` : statut, métriques (`optimal_k`, `silhouette_score`, `calinski_harabasz_score`) et clusters produits.
- `GET /api/v1/ml/anomalies` : statut et anomalies tarifaires détectées dans les groupes comparables.
- `GET /api/v1/ml/forecast/{product_id}` : prévision temporelle à 3 pas avec split chronologique 80/20 et baseline naïve (ou `insufficient_data` si < 6 points).
- `GET /api/v1/ml/recommendations` : liste des recommandations tarifaires enregistrées.
- `GET /api/v1/ml/recommendations/{product_id}` : recommandation pour un produit spécifique (`model_not_trained` ou `insufficient_data` sans entraînement automatique sur `GET`).
- `POST /api/v1/ml/train` : déclenchement complet du pipeline d'entraînement (protégé par `Bearer SCRAPER_API_KEY`).
