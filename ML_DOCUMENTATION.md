# Documentation Machine Learning & NLP (`backend/app/ml/`)

## 1. Principes Scientifiques Appliqués

- **Aucune donnée synthétique** : chaque pipeline lit exclusivement les enregistrements `verification_status = 'verified'` de Neon PostgreSQL.
- **Séparation stricte par devise** : aucun modèle n'agrège ni ne compare des montants `MAD`, `GBP` et `EUR`.
- **Traçabilité** : chaque exécution enregistre `model_name`, `model_version`, `dataset_source`, `n_observations`, `features`, `validation_status`, métriques et limites (et un fichier `.meta.json` pour les artefacts `.joblib`).
- **Nettoyage des états obsolètes** : si un ré-entraînement détecte `insufficient_data`, les anciennes prédictions de la table correspondante sont purgées.

## 2. Pipelines Implémentés

### A. Qualité des Données (`ml/analysis/data_quality.py`)
- Calcule un score explicable `0–100` : complétude URL (`25%`), validité/vérification des prix (`30%`), fraîcheur par source (`25%`, seuils `7j` Jumia/UltraPC/Amazon, `14j` BooksToScrape), unicité des noms normalisés (`20%`).
- Classe les observations en `VERIFIED`, `STALE`, `UNVERIFIED`, `REJECTED`.

### B. Sentiment Analysis (`ml/sentiment/`)
- **Algorithme** : `TfidfVectorizer(max_features=2500, ngram_range=(1, 2))` + `LogisticRegression(class_weight="balanced")`.
- **Prévention des fuites** : déduplication globale sur texte normalisé avant `train_test_split` stratifié.
- **Validation** : statut `validated` uniquement si `n >= 30` et `accuracy > majority_baseline_accuracy`, sinon `pilot_unvalidated` ou `insufficient_data`.
- **Limites explicites** : supervision faible via notes étoilées (`>=4` positif, `3` neutre, `<=2` négatif) ; **abstention explicite (`unsupported_language`)** sur l'arabe et la Darija faute de corpus annoté.

### C. Clustering Produits (`ml/clustering/`)
- **Algorithme** : `StandardScaler` + `KMeans`, sélection de `K` par score Silhouette (`best_score > 0` exigé).
- **Variables** : `avg_price`, `price_spread`, `review_count`, `availability_ratio` (et `avg_rating_imputed` uniquement si des avis réels existent).

### D. Détection d'Anomalies (`ml/anomaly/`)
- **Algorithme** : `IsolationForest(contamination=0.1)` + règle `1.5 * IQR` au sein de groupes homogènes `(product_id, currency)` puis `(category, currency)` (>= 5 observations).

### E. Prévision des Prix (`ml/forecasting/`)
- **Algorithme** : `Ridge(alpha=1.0)` sur **temps réel écoulé (jours)**, séparé strictement par **`(product_id, seller_id, currency)`**.
- **Validation temporelle** : séparation chronologique `80/20` (min 6 points distincts avec étendue > 0 jours), comparaison systématique avec la baseline naïve (`last train value`). Si battue par la baseline, `validation_status = "failed_baseline"` et avertissement explicite.
- `GET /api/v1/ml/forecast/{product_id}` est strictement en lecture seule (`persist=False`).

### F. Recommandations (`ml/recommendations/`)
- Compare le prix actuel aux offres d'autres vendeurs sur le même SKU ou aux **pairs externes** de même `(category, currency)` en excluant explicitement le produit cible (zéro auto-contamination).
