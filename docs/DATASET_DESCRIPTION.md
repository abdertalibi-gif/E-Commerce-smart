# Dataset Description
Smart E-Commerce Intelligence utilise exclusivement les données stockées dans la base SQL (`smart_ecommerce.db` en local SQLite / PostgreSQL en production) collectées via les connecteurs autorisés ou ingérées via l'API.

## État Initial & Règle d'Intégrité
- Au démarrage initial (avant exécution d'une collecte autorisée), les tables métier contiennent **0 ligne** (0 produit, 0 historique de prix, 0 avis client).
- Aucune donnée synthétique ou statique DEMO n'est insérée dans la base de données SQL pour entraîner ou évaluer les modèles ML/NLP.
- Le mode `DEMO` du frontend reste strictement séparé du mode `LIVE` connecté à l'API `/api/v1`.

## Tables Principales
- **products**, **categories**, **sellers**, **price_history**, **reviews**, **scraping_jobs** (Partie 2).
- **ml_sentiment_results**, **ml_product_clusters**, **ml_price_anomalies**, **ml_price_forecasts**, **ml_price_recommendations**, **ml_training_runs** (Partie 3, migration Alembic `f6fe4b42c6ac`).
