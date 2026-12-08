# CheckList de Mise en Production — Smart E-Commerce Intelligence

Cette liste de contrôle garantit la conformité technique et de sécurité avant la mise en service de la plateforme.

## 1. Sécurité & Authentification
- [x] Clé d’administration (`SCRAPER_API_KEY`) modifiée et forte (aucune valeur par défaut ou dev en production).
- [x] Désactivation stricte du CORS wildcard (`*`) en production (validation Pydantic activée).
- [x] Limitation de la taille des requêtes HTTP (`MAX_REQUEST_BODY_BYTES` configuré à 2 Mo).
- [x] Protection anti-SSRF sur les scrapers validant les adresses IP et résolutions DNS cibles.

## 2. Base de Données & Migrations
- [x] PostgreSQL 16 configuré avec un mot de passe sécurisé et un volume persistant.
- [x] Migrations Alembic (`upgrade head`) validées et exécutées sans erreur.

## 3. Machine Learning & NLP
- [x] Artefacts `.joblib` générés et chargés correctement depuis le répertoire sécurisé (`ML_ARTIFACTS_DIR`).
- [x] Garde-fous de données insuffisantes (`insufficient_data`) actifs pour éviter toute hallucination de modèle.

## 4. Frontend & Qualité
- [x] Isolation stricte entre les modes **DEMO** (partie 1) et **LIVE** (données réelles FastAPI).
- [x] 12 pages validées sans erreur TypeScript (`tsc --noEmit`) ni alerte de compilation.
- [x] Suite de tests E2E Playwright et Pytest validées à 100%.
