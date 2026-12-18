# Guide de Lancement Local sur Windows 10/11 (Sans Docker)

Ce guide décrit les commandes PowerShell exactes adaptées à la structure réelle du dépôt **Smart E-Commerce Intelligence** :
- Frontend React 19 + Vite + Express proxy : racine du dépôt (`server.ts`, port `3000`)
- Backend FastAPI + SQLAlchemy + Alembic : dossier `backend/` (venv dans `backend/.venv/`, port `8001` ou `8000`)
- Base de données : **Neon PostgreSQL exclusivement** (aucun repli SQLite hors `APP_ENV=test`)

---

## 1. Installation initiale (à faire une seule fois)

Ouvrir PowerShell à la **racine du projet** (`...\E-Commerce-smart`) :

```powershell
# 1. Dépendances Frontend (Node.js / npm)
npm install

# 2. Environnement virtuel Python dans backend/.venv
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Vérifier l'interpréteur Python actif (doit pointer vers backend\.venv\Scripts\python.exe)
Get-Command python | Select-Object Source

# 3. Dépendances Backend
pip install -r requirements.txt
cd ..
```

### Configuration des secrets (`backend/.env`)

Ne jamais écrire de mot de passe dans `.env.example` (fichier suivi par Git).  
Configurer `backend/.env` (ignoré par `.gitignore`) :

```ini
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require
APP_ENV=development
SCRAPER_API_KEY=votre_cle_secrete_locale
```

---

## 2. Vérifier la connexion Neon PostgreSQL (sans afficher les secrets)

```powershell
cd backend
.\.venv\Scripts\python.exe -c "from sqlalchemy import text; from app.core.database import engine; c=engine.connect(); print('DB:', c.execute(text('SELECT current_database()')).scalar_one(), '|', c.execute(text('SELECT version()')).scalar_one().split(',')[0]); c.close()"
.\.venv\Scripts\python.exe -m alembic -c alembic.ini current
cd ..
```

---

## 3. Lancement quotidien (deux terminaux PowerShell)

### Terminal 1 — Backend FastAPI + Scheduler 5 min (`http://127.0.0.1:8001`)

Deux options équivalentes. `backend/.env` est localisé automatiquement via un
chemin absolu, quel que soit le dossier courant.

Depuis le dossier `backend\` :

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

Depuis la **racine du projet** (sans `cd`) :

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8001 --reload
```

Un verrou OS (`smart_ecommerce_scheduler.lock` dans `%TEMP%`) empêche automatiquement le démarrage de deux schedulers concurrents même avec `--reload`.

#### Option avancée : isoler le scheduler dans un processus dédié (recommandé en production multi-workers)

Terminal 1A — API uniquement :
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
$env:SCHEDULER_ENABLED="false"
$env:SCRAPE_ENABLED="false"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

Terminal 1B — Worker Scheduler 5 min (`300s`) dédié :
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
$env:SCRAPE_ENABLED="true"
$env:SCRAPE_INTERVAL_SECONDS="300"
python -m app.scheduler.jobs
```

Vérifier le health check et le statut du scheduler dans un autre terminal :

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8001/api/v1/health" | ConvertTo-Json -Depth 4
Invoke-RestMethod -Uri "http://127.0.0.1:8001/api/v1/scraping/status" | ConvertTo-Json -Depth 4
Invoke-RestMethod -Uri "http://127.0.0.1:8001/api/v1/scraping/next-runs" | ConvertTo-Json -Depth 4
```

### Terminal 2 — Frontend + Proxy Express (`http://localhost:3000`)

À la **racine du projet** :

```powershell
npm run dev
```

*(Note : `server.ts` réutilise un backend déjà actif sur `8001` ; s'il n'en
trouve pas, il tente d'en démarrer un avec le Python disponible. Pour garantir
l'usage de `backend/.venv` et lire les logs FastAPI, démarrez toujours le
backend dans son propre terminal **avant** `npm run dev`.)*

Ouvrir dans le navigateur : **http://localhost:3000**

---

## 4. Tests, lint et build

### Tests backend (SQLite en mémoire, jamais Neon)

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
Push-Location backend
.\.venv\Scripts\python.exe -m pytest -q
Pop-Location
```

Attendu : `70 passed`.

`backend/conftest.py` force `APP_ENV=test`, `DATABASE_URL=sqlite://` et
`SCHEDULER_ENABLED=false` **avant** tout import applicatif : la suite ne lit
ni n'écrit dans Neon.

### Vérifications frontend

```powershell
npm run lint     # alias de tsc --noEmit
npm run build    # build production dans dist/
```

Le build peut afficher un avertissement non bloquant de chunk > 500 kB.

### Vérifications runtime (API)

```powershell
$base = "http://127.0.0.1:8001/api/v1"
Invoke-RestMethod "$base/health" | ConvertTo-Json -Depth 6
Invoke-RestMethod "$base/statistics/overview" | ConvertTo-Json -Depth 4
Invoke-RestMethod "$base/scraping/sources" | ConvertTo-Json -Depth 4
Invoke-RestMethod "$base/scraping/status" | ConvertTo-Json -Depth 4
Invoke-RestMethod "$base/scraping/next-runs" | ConvertTo-Json -Depth 4
Invoke-RestMethod "$base/dashboard/refresh-status" | ConvertTo-Json -Depth 4
```

Attendu : `status=ok`, `dialect=postgresql`, `provider=neon`,
`database=neondb`.

---

## 5. Arrêt propre

- **Backend** : `Ctrl + C` dans le Terminal 1.
- **Frontend** : `Ctrl + C` dans le Terminal 2.

Si un processus reste bloqué sur un port (`3000` ou `8001`) :

```powershell
Get-NetTCPConnection -LocalPort 3000,8001 -State Listen -ErrorAction SilentlyContinue | Select-Object LocalPort, OwningProcess
# Stop-Process -Id <PID>
```

---

## 6. Résolution des erreurs courantes

| Erreur rencontrée | Cause réelle | Solution |
|---|---|---|
| `ModuleNotFoundError: No module named 'app'` | `uvicorn app.main:app` lancé depuis la racine sans indiquer le dossier `backend` | Utiliser `--app-dir backend` depuis la racine, ou exécuter `cd backend` avant `python -m uvicorn app.main:app ...` |
| `DATABASE_URL is required` | `backend/.env` vide ou absent | Renseigner `DATABASE_URL` Neon dans `backend\.env` |
| `password authentication failed` | Mot de passe Neon expiré/rotaté | Mettre à jour `DATABASE_URL` dans `backend\.env` depuis la console Neon |
| `SQLite is not supported at runtime` | `DATABASE_URL=sqlite://...` hors mode `test` | Utiliser une URL `postgresql://...` Neon ; réserver `APP_ENV=test` à Pytest |
| `ExecutionPolicy` bloque `Activate.ps1` | Politique PowerShell stricte | Utiliser directement `.\.venv\Scripts\python.exe` sans activer le script |
| `EADDRINUSE` port `3000`, `8001` ou `24678` | Un ancien processus du projet tourne encore | `Get-NetTCPConnection -State Listen -LocalPort 3000,8001,24678` puis `Stop-Process -Id <PID> -Force`, puis relancer |
| `[Errno 10048]` au démarrage Uvicorn | Le port `8001` est déjà occupé | Arrêter l'ancien backend ; ne pas lancer deux instances |
| Health OK mais libellé base différent | Backend obsolète ou proxy vers un autre port | Vérifier `dialect=postgresql` et `provider=neon` dans `/api/v1/health` |
