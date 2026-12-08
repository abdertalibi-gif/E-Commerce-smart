# Price Forecasting Documentation
- **Modèle** : Régression `Ridge(alpha=1.0)` sur index chronologique par produit et dans sa devise majoritaire.
- **Séparation Train/Test** : Split strictement chronologique 80% Train / 20% Test (minimum 2 points en Test, zéro data leakage).
- **Seuil minimal** : **6 relevés chronologiques** valides en base pour le produit. En dessous, l'API retourne `status: "insufficient_data"` sans aucune prévision ni métrique fabriquée.
- **Évaluation & Baseline** : Comparaison systématique des métriques `MAE`, `RMSE` et `MAPE` face à une baseline naïve (dernière valeur observée du Train) avec indicateur `beats_baseline_mae`.
