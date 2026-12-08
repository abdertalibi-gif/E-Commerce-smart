# Guide des Tests End-to-End & Unitaires — Smart E-Commerce Intelligence

Ce guide présente la suite de tests automatisés couvrant le backend FastAPI, la sécurité, les modèles ML et l’interface React (E2E).

## 1. Tests Backend & Sécurité (Pytest)

La suite Pytest vérifie :
- La connectivité base de données et la compatibilité PostgreSQL / SQLite.
- Les migrations Alembic (`alembic upgrade head`).
- Les endpoints REST (`/api/v1/*`) et la pagination.
- La protection par clé API (`SCRAPER_API_KEY`) sur les mutations (`POST /api/v1/products`, `/api/v1/ml/train`).
- Le filtrage SSRF (blocage des résolutions DNS vers les IP privées / loopback / link-local).
- La robustesse et la sérialisation des artefacts ML (`.joblib`).

### Exécution (Linux / macOS / Windows)

```bash
cd backend
source .venv/bin/activate  # Sur Windows CMD/PowerShell : .venv\Scripts\activate
python -m pytest -v
```

---

## 2. Tests End-to-End (Playwright)

Le test E2E (`e2e/test_e2e_playwright.py`) instancie un serveur FastAPI éphémère (avec SQLite en mémoire/fichier temporaire) et un serveur de développement Vite, puis pilote un navigateur Chromium en mode headless pour valider 12 parcours utilisateurs clés :
1. Ouverture de l’application (mode DEMO).
2. Navigation fluide à travers les 12 pages de la suite.
3. Vérification du statut de connexion au backend et test `/health`.
4. Changement de thème (Clair / Sombre) et de langue (Français / English).
5. Téléchargement réel des exports CSV et JSON.
6. Bascule du mode **DEMO** au mode **LIVE**.
7. Chargement des produits, comparaisons de prix, avis clients et analyses de sentiment réels.
8. Entraînement et consultation des modèles ML et prévisions.
9. Simulation de coupure du backend et affichage des états d’erreur de manière propre (zéro crash front).

### Exécution E2E

```bash
python -m pytest e2e/test_e2e_playwright.py -v -s
```

---

## 3. Vérification Statique & Build Frontend

```bash
# Vérification TypeScript
npx tsc --noEmit

# Linter
npm run lint

# Build de production Vite
npm run build
```
