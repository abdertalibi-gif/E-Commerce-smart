# Architecture Technique — Smart E-Commerce Intelligence

**Master SDIA — Faculté des Sciences de Meknès, Université Moulay Ismaïl (2026–2027)**

## 1. Vue d'ensemble

```text
Navigateur (http://localhost:3000)
   │
   ▼
React 19 + TypeScript + Tailwind CSS + Recharts (src/)
   │  (Requêtes REST /api/v1/* + polling /api/v1/live/version)
   ▼
Serveur Node/Express + Vite (server.ts, port 3000)
   │  Proxy HTTP /api/* -> http://127.0.0.1:8001
   ▼
Backend FastAPI + Uvicorn (backend/app/main.py, port 8001)
   ├── Core        : config.py (Pydantic Settings), database.py (SQLAlchemy 2 + Pool SSL), security.py
   ├── Routes      : /api/v1/{health,products,prices,comparison,competitors,reviews,scraping,statistics,ml,reports,live}
   ├── Services    : product_service, price_service, comparison_service, review_service, scraping_service, report_*
   ├── Scrapers    : BaseScraper, JumiaScraper, UltraPCScraper, AuthorizedSourceScraper, AmazonScraper (bloqué sans PA-API)
   ├── Scheduler   : APScheduler (collecte périodique configurée, verrou par source)
   └── ML & NLP    : preprocessing, EDA, data_quality, sentiment (TF-IDF + LogReg), clustering (K-Means),
                     anomaly (IsolationForest + IQR), forecasting (Ridge sur jours écoulés), recommendations
   │
   ▼
Base de données unique : Neon PostgreSQL (SSL/TLS obligatoire)
```

## 2. Séparation stricte des responsabilités

- **Isolation des tests** : `app.main:lifespan` et le middleware `limit_request_body_size` résolvent dynamiquement `get_settings` et `get_db` via `app.dependency_overrides` afin que la suite `pytest` utilise une base SQLite en mémoire sans jamais toucher Neon.
- **Endpoints `GET` en lecture seule** : tous les endpoints de consultation (y compris `/api/v1/ml/forecast/{product_id}`) n'altèrent pas l'état de la base ; la persistance ML est réservée aux endpoints `POST` authentifiés (`/api/v1/ml/train`, `/api/v1/ml/forecast/{product_id}`).
- **Multi-devises strict** : aucune agrégation, tri ou comparaison ne mélange `MAD`, `GBP` ou `EUR` sans taux de change horodaté et sourcé.
- **Zéro fallback synthétique** : toute insuffisance d'historique ou d'avis renvoie explicitement `insufficient_data` / `Non disponible`.
