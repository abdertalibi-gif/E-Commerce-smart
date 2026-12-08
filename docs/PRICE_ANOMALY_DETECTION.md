# Price Anomaly Detection Documentation
- **Groupes comparables stricts** : Aucune comparaison entre produits de catégories ou devises différentes. L'algorithme évalue séparément :
  1. Les séries historiques intra-produit par `(product_id, currency)` (≥ 5 observations),
  2. Les pairs intra-catégorie par `(category, currency)` (≥ 5 observations).
- **Méthodes** : Double validation par `IsolationForest(contamination=0.1)` et bornes IQR (`[Q1 - 1.5*IQR, Q3 + 1.5*IQR]`), ou écart IQR confirmé avec variation ≥ 25% par rapport à la médiane du groupe.
- **Attributs persistés** : Prix observé, médiane de référence du groupe, écart absolu et relatif (%), score d'anomalie et méthode utilisée.
