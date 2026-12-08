# EDA Report (Exploratory Data Analysis)
Calculé dynamiquement sur les tables SQL réelles via `backend/app/ml/analysis/eda.py` et `backend/app/ml/analysis/data_quality.py` :
- **Isolation stricte par devise** : toutes les statistiques (`mean`, `median`, `min`, `max`, `std`) sont calculées par devise (`price_by_currency`), sans jamais agréger MAD et EUR ensemble.
- **Ventilation** : prix par plateforme/devise (`price_by_platform`), par catégorie/devise (`price_by_category`), distribution de disponibilité et variations temporelles par `(product_id, currency)`.
- **Qualité des données** : décompte des valeurs manquantes, doublons (`model_ref`, avis), fragmentation des devises, langues détectées et séries éligibles à la prévision (≥ 6 points).
- **Visualisation** : génération optionnelle d'histogrammes réels (`price_distribution.png`) via Matplotlib/Seaborn lorsque `generate_charts=True` et que des prix existent en base.
