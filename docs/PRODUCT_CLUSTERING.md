# Product Clustering Documentation
- **Variables** : Prix moyen (`avg_price`), écart de prix (`price_spread`), note moyenne (`avg_rating`) et nombre d'avis (`review_count`), construits sans imputation de prix fictifs (`feature_engineering.py`).
- **Isolation de devise** : Le clustering s'exécute uniquement sur les produits disposant de relevés de prix valides dans la devise cible/dominante.
- **Algorithme** : `StandardScaler` + `KMeans`, sélection automatique de `K` ∈ [2..5] maximisant le `Silhouette Score`, avec calcul du score de Calinski-Harabasz.
- **Seuils** : Minimum **4 produits** valides et **≥ 3 profils numériques distincts** (`insufficient_data` sinon).
- **Interprétation** : Attribution dynamique des étiquettes (`Budget`, `Milieu de gamme`, `Premium`) selon l'ordre croissant des centroïdes de prix.
