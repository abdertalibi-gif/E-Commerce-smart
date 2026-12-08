# Partie 3 — Machine Learning & NLP
**Smart E-Commerce Intelligence** — Master SDIA, Faculté des Sciences de Meknès, Université Moulay Ismaïl.

Ce document décrit l'architecture scientifique et logicielle des modules de Data Science, Machine Learning et NLP implémentés dans la Partie 3.

## Architecture Modulaire (`backend/app/ml/`)
1. **Prétraitement & Feature Engineering** (`backend/app/ml/preprocessing/`) :
   - `data_cleaning.py` : déduplication des `model_ref`, filtrage des prix invalides/négatifs, suppression des avis vides ou dupliqués.
   - `feature_engineering.py` : construction des features produits isolées dans une seule devise (aucune valeur par défaut inventée pour des produits sans prix).
   - `text_preprocessing.py` : normalisation Unicode, nettoyage HTML/URL et détection heuristique de langue (`fr`, `en`, `ar`, `darija`, `unknown`).
2. **EDA & Qualité des Données** (`backend/app/ml/analysis/`) :
   - `data_quality.py` : contrôle réel des effectifs, valeurs manquantes, doublons, fragmentation des devises, langues et seuils d'éligibilité.
   - `eda.py` : statistiques strictement isolées par devise (`price_by_currency`), plateforme et catégorie, avec génération optionnelle de graphiques Matplotlib/Seaborn.
3. **Sentiment Analysis NLP** (`backend/app/ml/sentiment/`) :
   - TF-IDF (n-grams 1-2, `sublinear_tf=True`) + `LogisticRegression(class_weight="balanced")` avec split Train/Test stratifié.
   - Supervision faible assumée à partir des notes étoilées (`>=4` positif, `3` neutre, `<=2` négatif). Seuil minimal : 12 avis réels et ≥2 classes.
   - Aucune règle statique ni corpus synthétique injecté : retourne `insufficient_data` ou `model_not_trained` si les prérequis ne sont pas remplis.
4. **Product Clustering** (`backend/app/ml/clustering/`) :
   - `KMeans` + `StandardScaler` sur une seule devise dominante, recherche automatique de `K` optimal ∈ [2..5] maximisant le `silhouette_score`.
   - Seuil minimal : 4 produits valides et ≥ 3 profils distincts.
5. **Price Anomaly Detection** (`backend/app/ml/anomaly/`) :
   - Comparaison stricte par groupes comparables : séries `(product_id, currency)` (≥5 points) ou pairs `(category, currency)` (≥5 points).
   - Double confirmation par `IsolationForest` + bornes IQR (ou IQR + écart ≥ 25% à la médiane du groupe).
6. **Price Forecasting** (`backend/app/ml/forecasting/`) :
   - Régression temporelle `Ridge(alpha=1.0)` avec séparation strictement chronologique 80% Train / 20% Test et comparaison systématique à une baseline naïve.
   - Seuil minimal : 6 relevés chronologiques dans la devise dominante (`insufficient_data` sinon).
7. **Intelligent Price Recommendations** (`backend/app/ml/recommendations/`) :
   - Comparaison stricte sur pairs comparables `(model_ref, currency)` ou `(category, currency)` (≥2 observations), avec score de confiance statistique basé sur la taille d'échantillon et le coefficient de variation.
