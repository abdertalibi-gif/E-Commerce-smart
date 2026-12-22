# Documentation API REST (`/api/v1`)

Base locale : `http://127.0.0.1:8001/api/v1` (proxifiée par `http://localhost:3000/api/v1`)

## Endpoints Principaux

| Méthode | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/health` | Non | Vérifie la connexion Neon (`SELECT 1`, `SELECT current_database()`, `SELECT version()`) et l'état d'APScheduler (`503` si DB indisponible). |
| `GET` | `/api/v1/statistics/overview?period=all` | Non | KPIs réels filtrables (`all`, `7d`, `30d`, `90d`, `12m`), devise dominante isolée et répartition par devise/plateforme. |
| `GET` | `/api/v1/statistics/market-trends?period=all` | Non | Séries temporelles journalières et variations intra-(produit, vendeur). |
| `GET` | `/api/v1/products` | Non | Catalogue paginé (`search`, `category`, `platform`, `brand`, `currency`, `sort_by`, `page`, `page_size`). |
| `GET` | `/api/v1/products/{product_id}` | Non | Fiche produit détaillée et offres par vendeur. |
| `POST` | `/api/v1/products` | `Bearer` / `X-API-Key` | Création produit (`409` si `model_ref` dupliqué, `422` si URL non HTTP). |
| `GET` | `/api/v1/prices/history/{product_id}` | Non | Historique chronologique des prix vérifiés. |
| `GET` | `/api/v1/comparison` & `/{model_ref}` | Non | Comparaison inter-vendeurs (uniquement `comparable=true` si >= 2 offres dans la même devise, sinon `spread=null`). |
| `GET` | `/api/v1/competitors` | Non | Profils vendeurs et indice marché sur panier apparié (`null` si aucun chevauchement). |
| `GET` | `/api/v1/reviews` | Non | Avis clients vérifiés paginés. |
| `GET` | `/api/v1/scraping/sources` & `/jobs` | Non | État des connecteurs et historique des collectes. |
| `POST` | `/api/v1/scraping/jobs` | `Bearer` / `X-API-Key` | Déclenche une collecte autorisée (`jumia`, `ultrapc`, `authorized_catalog`, `amazon`). |
| `GET` | `/api/v1/ml/status`, `/overview`, `/data-quality` | Non | État des modèles, EDA par devise et audit de qualité explicable (`quality_score`, `status_breakdown`, fraîcheur). |
| `GET` | `/api/v1/ml/sentiment/overview`, `/clustering`, `/anomalies`, `/recommendations` | Non | Résultats ML persistés en lecture seule. |
| `GET` | `/api/v1/ml/forecast/{product_id}` | Non | Prévision Ridge calculée en lecture seule (séparée par vendeur et devise, sans écriture en base). |
| `POST` | `/api/v1/ml/forecast/{product_id}` & `/ml/train` | `Bearer` / `X-API-Key` | Exécution et persistance des entraînements et prévisions ML. |
| `POST` | `/api/v1/ml/sentiment/predict` | Non (rate-limited) | Inférence NLP (abstention `unsupported_language` pour arabe/Darija). |
| `POST` | `/api/v1/reports/preview`, `/pdf`, `/excel` | Non (rate-limited sur PDF/Excel) | Prévisualisation et export PDF (ReportLab) / Excel (11 feuilles `openpyxl`). |
| `GET` | `/api/v1/live/version` | Non | Empreinte SHA-256 des tables pour synchronisation automatique du frontend. |
