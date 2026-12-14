# Référence des Variables d’Environnement — Smart E-Commerce Intelligence

Ce document répertorie toutes les variables d’environnement supportées par le backend FastAPI et le frontend Vite.

## 1. Variables Backend (FastAPI / SQLAlchemy / Scrapers)

| Variable | Défaut | Description |
| :--- | :--- | :--- |
| `APP_ENV` | `development` | Environnement d’exécution (`development`, `staging`, `production`). En production, interdit le CORS wildcard (`*`). |
| `APP_NAME` | `Smart E-Commerce Intelligence API` | Nom affiché dans la documentation OpenAPI. |
| `API_V1_PREFIX` | `/api/v1` | Préfixe racine des routes API REST. |
| `DATABASE_URL` | *(obligatoire, aucun défaut)* | URI SQLAlchemy Neon PostgreSQL (SSL/pooling). SQLite est interdit au runtime. |
| `ALLOWED_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Origines CORS autorisées (séparées par des virgules). |
| `CORS_ORIGINS` | `""` | Alias étendu pour les origines CORS. |
| `SCRAPER_API_KEY` | `""` | Clé d’administration obligatoire pour protéger les routes de scraping, d’entraînement ML et de mutation produits. |
| `MAX_REQUEST_BODY_BYTES` | `2097152` | Limite de taille des requêtes HTTP (2 Mo par défaut, protection contre les payloads excessifs). |
| `SCHEDULER_ENABLED` | `true` | Active ou désactive APScheduler pour les collectes périodiques en arrière-plan. |
| `SCRAPE_INTERVAL_HOURS` | `12` | Fréquence par défaut des tâches de scraping programmées. |
| `SCRAPER_REQUEST_TIMEOUT_SEC` | `12` | Timeout HTTP pour les requêtes de scraping. |
| `SCRAPER_MIN_DELAY_SEC` | `2.5` | Délai minimal de politesse (rate limiting) entre deux requêtes vers un même domaine. |
| `RATE_LIMIT_ENABLED` | `true` | Active la limitation des POST coûteux (désactivée en mode test). |
| `RATE_LIMIT_WINDOW_SEC` | `60` | Fenêtre de limitation en secondes. |
| `RATE_LIMIT_MAX_REQUESTS` | `30` | Nombre maximal de requêtes par fenêtre et par IP/route. |
| `ML_ARTIFACTS_DIR` | `app/ml/artifacts` | Répertoire de stockage des modèles sérialisés (`.joblib`). |
| `UVICORN_WORKERS` | `1` | Nombre de processus ouvriers Uvicorn. |

## 2. Variables Frontend (Vite)

| Variable | Défaut | Description |
| :--- | :--- | :--- |
| `VITE_API_BASE_URL` | `/api/v1` | URL de base des appels API du client frontend. |
| `VITE_API_URL` | `/api/v1` | Alias secondaire pour l’URL de base de l’API. |
| `VITE_API_PROXY_TARGET` | `http://127.0.0.1:8000` | Cible du proxy Vite en développement / E2E. |
