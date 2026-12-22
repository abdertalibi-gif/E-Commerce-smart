# Smart E-Commerce Intelligence — Veille Prix & Concurrence

Plateforme d'analyse des prix, des vendeurs et des avis clients à partir de
**données réelles et traçables**, stockées dans **Neon PostgreSQL**.

Projet réalisé dans le cadre du **Master SDIA** — Faculté des Sciences de
Meknès, Université Moulay Ismaïl.

---

## Principes

- **Une seule base au runtime : Neon PostgreSQL.** SQLite est interdit au
  runtime et réservé aux tests isolés.
- **Aucune donnée inventée** : prix, avis, vendeurs, statistiques et résultats
  ML proviennent de relevés réels. Les champs absents sont affichés comme
  « Données indisponibles » / « Échantillon insuffisant ».
- **Aucun contournement** de CAPTCHA, d'authentification ou de protection
  anti-bot. Amazon reste bloqué sans PA-API officielle.
- La collecte respecte `robots.txt`, les conditions d'utilisation et les délais
  de politesse.

## Architecture

```text
├── src/                          # Frontend React 19 + TypeScript + Tailwind + Recharts
│   ├── components/               # Layout, KPI, graphiques, états Loading/Empty/Error
│   ├── pages/                    # 13 pages (dont Qualité & Provenance des Données)
│   ├── services/                 # apiClient.ts + intelligenceService.ts (/api/v1)
│   └── lib/                      # i18n, formatage, exports, PDF
├── backend/                      # FastAPI + SQLAlchemy 2 + Alembic + APScheduler
│   ├── app/
│   │   ├── main.py               # API, CORS, limites, rate limit, lifespan
│   │   ├── core/                 # config, database (Neon), sécurité, URLs, catégories
│   │   ├── models/               # Category, Product, Seller, PriceHistory, Review…
│   │   ├── ml/                   # Sentiment, clustering, anomalies, prévisions, reco.
│   │   ├── api/routes/           # /api/v1/* (health, products, prices, comparison…)
│   │   ├── scrapers/             # Jumia, UltraPC, Books to Scrape, Amazon (PA-API)
│   │   └── tests/                # 47 tests Pytest (SQLite mémoire isolé)
│   ├── alembic/                  # Migrations (révision b2c3d4e5f6a1)
│   └── requirements.txt
└── docs/                         # Documentation technique et rapports
```

## Démarrage rapide (Windows)

Guide détaillé : **[`RUN_WINDOWS.md`](RUN_WINDOWS.md)**.

```powershell
npm install
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# Créer backend\.env à partir de backend\.env.example et y placer
# vous-même DATABASE_URL (Neon). Ne jamais commiter ce fichier.

npm run dev        # frontend http://127.0.0.1:3000 + backend FastAPI :8001
```

Vérification :

```powershell
Invoke-RestMethod http://127.0.0.1:8001/api/v1/health | ConvertTo-Json -Depth 6
```

Attendu : `dialect = postgresql`, `provider = neon`, `connected = true`.

## Tests et build

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
Push-Location backend
.\.venv\Scripts\python.exe -m pytest -q     # 47 passed
Pop-Location

npm run lint                               # tsc --noEmit
npm run build                              # build production
```

Les tests utilisent `backend/conftest.py` (`APP_ENV=test`,
`DATABASE_URL=sqlite://`, `SCHEDULER_ENABLED=false`) et ne touchent jamais
Neon.

## Documentation

| Document | Contenu |
| :--- | :--- |
| [`RUN_WINDOWS.md`](RUN_WINDOWS.md) | Lancement exact sous Windows/PowerShell |
| [`DATABASE.md`](DATABASE.md) | Neon, schéma, migrations, qualité des données |
| [`SECURITY.md`](SECURITY.md) | Secrets, historique Git, endpoints sensibles |
| [`TEST_REPORT.md`](TEST_REPORT.md) | Résultats réels des tests et vérifications |
| [`docs/ENVIRONMENT_VARIABLES.md`](docs/ENVIRONMENT_VARIABLES.md) | Variables d'environnement |
| [`docs/API_ML_DOCUMENTATION.md`](docs/API_ML_DOCUMENTATION.md) | API et modules ML |

## Périmètre fonctionnel

- Tableau de bord temps réel (produits, prix, avis, vendeurs, variations).
- Catalogue produits, suivi des prix, comparaison multi-vendeurs (uniquement
  lorsque des offres comparables existent réellement).
- Analyse concurrentielle par devise, sans conversion fictive.
- Avis clients, sentiment, clustering, anomalies, prévisions et recommandations
  avec garde-fous « échantillon insuffisant ».
- Sources de données, qualité/provenance, rapports PDF/Excel/CSV.
- Backend sécurisé : clé d'administration, CORS, limite de payload, rate
  limiting, erreurs génériques en production.
