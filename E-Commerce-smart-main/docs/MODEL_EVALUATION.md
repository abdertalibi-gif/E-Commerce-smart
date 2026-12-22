# Model Evaluation
Chaque exécution d'entraînement ou d'analyse est journalisée dans `ml_training_runs` avec son statut (`success`, `insufficient_data`, `failed`), son horodatage et ses métriques JSON réelles.

## Protocoles d'Évaluation Implémentés (`backend/app/ml/evaluation/metrics.py`)
- **Sentiment NLP** : Split Train/Test stratifié (`stratify=y` lorsque possible, `test_size` adapté pour éviter la fuite de données) ; calcul d'`Accuracy`, `Precision/Recall/F1` (macro et weighted) et `Confusion Matrix`.
- **Clustering K-Means** : Recherche de `K` ∈ [2..5] selon le `Silhouette Score` maximal et calcul de l'indice `Calinski-Harabasz` et de l'inertie.
- **Anomalies Prix** : Taux de détection au sein des groupes comparables (Isolation Forest + confirmation IQR).
- **Prévision Temporelle** : Split strictement chronologique 80% Train / 20% Test ; comparaison `MAE`, `RMSE` et `MAPE` du modèle `Ridge` contre une baseline naïve (dernière valeur observée du Train).

## Reproductibilité & État Sans Données
- Lorsque la base de données est vide ou sous les seuils requis, aucune métrique n'est fabriquée et les endpoints retournent `not_trained` ou `insufficient_data`.
- Les tests automatisés (`pytest`) isolent les artefacts dans un répertoire temporaire (`tmp_path`) afin de ne jamais polluer `backend/app/ml/artifacts/`.
