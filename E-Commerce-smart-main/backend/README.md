# Smart E-Commerce Intelligence — Backend Python (Partie 2)

API REST FastAPI, pipeline de Web Scraping modulaire (Playwright + BeautifulSoup4 + Requests), persistance SQLAlchemy / Alembic (PostgreSQL / SQLite) et automatisation APScheduler.

## Structure

```text
backend/
├── alembic/                 # Migrations de schéma SQL (PostgreSQL / SQLite)
├── app/
│   ├── api/routes/          # Endpoints REST FastAPI (/api/v1/*)
│   ├── core/                # Configuration Pydantic, moteur DB, sécurité Bearer/API Key
│   ├── models/              # Modèles SQLAlchemy (products, sellers, prices, reviews, categories, scraping_jobs)
│   ├── scheduler/           # Tâches planifiées APScheduler avec verrous par source
│   ├── schemas/             # Schémas de validation Pydantic v2
│   ├── scrapers/            # BaseScraper, AmazonScraper, JumiaScraper, AuthorizedSourceScraper
│   ├── services/            # Logique métier + traitement Pandas/NumPy
│   └── tests/               # Suite Pytest complète
├── .env.example
└── requirements.txt
```

## Installation & Lancement

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Renseigner DATABASE_URL (PostgreSQL) et SCRAPER_API_KEY dans .env

# Appliquer les migrations Alembic
alembic upgrade head

# Lancer le serveur FastAPI sur le port 8000
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Documentation interactive OpenAPI :
- Swagger UI : `http://127.0.0.1:8000/docs`
- ReDoc : `http://127.0.0.1:8000/redoc`

## Tests Automatisés

```bash
cd backend
.venv/bin/pytest -v
```
