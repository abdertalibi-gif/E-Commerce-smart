# Smart E-Commerce Intelligence (Parties 1 & 2)

Plateforme SaaS d'analyse des prix et de la concurrence dans le commerce électronique (**Amazon / Jumia / Sources autorisées**) à l'aide du Web Scraping et de la Data Science.

Projet réalisé dans le cadre du **Master SDIA** — Faculté des Sciences de Meknès, Université Moulay Ismaïl.

---

## Architecture Globale

```text
├── src/                          # Frontend React 19 + TypeScript + Tailwind CSS (Partie 1 + Connexion LIVE)
│   ├── components/               # Graphiques Recharts, layout, KPIs, modales, états Empty/Loading/Error
│   ├── data/demoData.ts          # Jeu de données DEMO explicitement isolé
│   ├── pages/                    # 12 pages navigables avec sélecteur DEMO | LIVE
│   └── services/                 # apiClient.ts + intelligenceService.ts (/api/v1 via proxy Vite)
└── backend/                      # Backend Python FastAPI + SQLAlchemy + Alembic + Scrapers (Partie 2)
    ├── app/
    │   ├── main.py               # Point d'entrée FastAPI + CORS + lifespan APScheduler
    │   ├── core/                 # config.py, database.py (PostgreSQL/SQLite), security.py (SCRAPER_API_KEY)
    │   ├── models/               # Category, Product, Seller, PriceHistory, Review, ScrapingJob
    │   ├── schemas/              # Contrats Pydantic v2
    │   ├── api/routes/           # /api/v1/{health,products,prices,comparison,competitors,reviews,statistics,scraping}
    │   ├── services/             # Logique métier + calculs Pandas/NumPy + verrous par source
    │   ├── scrapers/             # BaseScraper, AmazonScraper, JumiaScraper, AuthorizedSourceScraper
    │   ├── scheduler/            # APScheduler (collecte périodique configurée)
    │   └── tests/                # Suite Pytest + HTTPX (14 tests)
    ├── alembic/                  # Migrations SQLAlchemy (0001_initial_schema)
    ├── requirements.txt
    └── README.md
```

## Démarrage Rapide

### 1. Frontend (Port 3000)

```bash
npm install
npm run lint
npm run dev
```

Le sélecteur **`DEMO | LIVE`** dans l'en-tête permet de basculer à tout moment entre :
- **DEMO** : jeu de démonstration statique (Partie 1).
- **LIVE** : requêtes réelles vers `/api/v1/*` (proxy Vite vers `http://127.0.0.1:8000`).

### 2. Backend Python FastAPI (Port 8000)

```bash
# Créer / activer l'environnement Python
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Appliquer les migrations Alembic
alembic -c alembic.ini upgrade head

# Lancer l'API (documentation OpenAPI disponible sur /docs)
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 3. Tests Automatisés

```bash
# Tests Backend (Pytest + HTTPX)
backend/.venv/bin/python -m pytest -v

# Vérification TypeScript & Build Production Frontend
npm run lint && npm run build
```

## Périmètre des Phases

- **Partie 1 (Validée)** : Interface SaaS 12 pages, Dark/Light mode, FR/EN, MAD/EUR/USD, graphiques Recharts, exports CSV/JSON.
- **Partie 2 (Terminée)** : Backend FastAPI, schéma relationnel SQLAlchemy + Alembic (PostgreSQL / SQLite local), scrapers modulaires respectant `robots.txt` et les conditions d'utilisation (aucun contournement CAPTCHA/anti-bot), APScheduler, API sécurisée par clé pour les jobs de collecte, suite Pytest et intégration Frontend `DEMO | LIVE`.
- **Partie 3 (À venir)** : Modèles Machine Learning & NLP (détection d'anomalies de prix, clustering produits, analyse des sentiments).
