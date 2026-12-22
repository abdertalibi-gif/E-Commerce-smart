# Guide Docker & Conteneurisation — Smart E-Commerce Intelligence

Ce guide décrit l’architecture conteneurisée de la plateforme Smart E-Commerce Intelligence (Master SDIA).

## 1. Architecture des Conteneurs

L’application est composée de trois services orchestrés via Docker Compose :
1. **`db`** (`postgres:16-alpine`) : Base de données relationnelle PostgreSQL persistée via un volume Docker (`postgres_data`).
2. **`backend`** (`backend/Dockerfile`) : API FastAPI en Python 3.11 sur Uvicorn, intégrant SQLAlchemy, Alembic, APScheduler, les scrapers (Requests, BeautifulSoup, Playwright) et les modèles de Machine Learning / NLP (`.joblib` persistés sur `ml_artifacts`).
3. **`frontend`** (`Dockerfile` multi-stage) : Application React 19 / TypeScript compilée via Vite et servie par Nginx 1.27 Alpine, avec proxy inverse (`/api/*` -> `backend:8000`).

---

## 2. Commandes de Démarrage Rapide

### Prérequis
- Docker Engine 24+ et Docker Compose 2.20+.
- Fichier `.env` configuré à la racine (voir `/.env.example`).

### Commandes (Linux / macOS / Windows)

```bash
# 1. Copier le modèle d'environnement
cp .env.example .env

# Éditer .env et renseigner POSTGRES_PASSWORD et SCRAPER_API_KEY
# ...

# 2. Construire et lancer tous les services en arrière-plan
docker compose up --build -d

# 3. Vérifier l'état des conteneurs
docker compose ps

# 4. Consulter les logs unifiés du backend et de la base
docker compose logs -f backend db

# 5. Arrêter les services sans perdre les volumes de données
docker compose stop

# 6. Arrêter et supprimer les conteneurs (en conservant PostgreSQL et les artefacts ML)
docker compose down

# 7. Nettoyage complet (ATTENTION : supprime la base PostgreSQL et les modèles ML)
docker compose down -v
```

---

## 3. Santé et Vérifications Automatiques

- **Base PostgreSQL** : Vérifiée via `pg_isready` avant le démarrage du backend.
- **Backend FastAPI** : Healthcheck sur `http://localhost:8000/api/v1/health` (vérifie la connectivité SQLAlchemy et le statut d’APScheduler).
- **Frontend Nginx** : Healthcheck sur `http://localhost:3000/` (vérifie la disponibilité du serveur HTTP).
