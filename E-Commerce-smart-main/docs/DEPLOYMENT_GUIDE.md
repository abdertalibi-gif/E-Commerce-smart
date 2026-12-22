# Guide de Déploiement en Production — Smart E-Commerce Intelligence

Ce guide détaille la mise en production de la plateforme Smart E-Commerce Intelligence (Master SDIA).

## 1. Prérequis de Production

- Un serveur Linux (Ubuntu 22.04 LTS / Debian 12) avec Docker et Docker Compose.
- Un nom de domaine configuré avec certificat SSL/TLS (Let's Encrypt / Cloudflare).
- Un reverse proxy / load balancer (Nginx, Caddy ou Traefik) si non hébergé via Docker Compose direct.

---

## 2. Configuration des Variables d’Environnement (`.env`)

En production, assurez-vous de définir :
```env
APP_ENV=production
POSTGRES_DB=smart_ecommerce
POSTGRES_USER=postgres
POSTGRES_PASSWORD=VOTRE_MOT_DE_PASSE_SECURISE_ICI
DATABASE_URL=postgresql+psycopg2://postgres:VOTRE_MOT_DE_PASSE_SECURISE_ICI@db:5432/smart_ecommerce
SCRAPER_API_KEY=VOTRE_CLE_SECRETE_ADMIN_SUPER_SECURISEE
ALLOWED_ORIGINS=https://votre-domaine.com
MAX_REQUEST_BODY_BYTES=2097152
UVICORN_WORKERS=2
```

---

## 3. Stratégie de Migration & Sauvegarde Base de Données

### Migrations Alembic
Les migrations de schéma relationnel sont exécutées automatiquement au démarrage du conteneur backend via `alembic upgrade head` (défini dans `entrypoint.sh`).

### Sauvegarde (Backup) PostgreSQL
Pour effectuer un dump chiffré de la base de production :
```bash
docker exec -t smart_ecommerce_db pg_dump -U postgres smart_ecommerce | gzip > backup_smart_ecommerce_$(date +%Y%m%d_%H%M%S).sql.gz
```

### Restauration (Restore)
```bash
gunzip < backup_smart_ecommerce_YYYYMMDD_HHMMSS.sql.gz | docker exec -i smart_ecommerce_db psql -U postgres -d smart_ecommerce
```

---

## 4. Sécurité & Bonnes Pratiques

- **HTTPS Obligatoire** : Terminez le TLS sur Nginx ou le load balancer amont.
- **Isolation Réseau** : Les conteneurs communiquent sur un bridge interne (`smart_ecommerce_net`). Seuls les ports 80/443 (frontend) et 8000 (backend optionnel) sont exposés si nécessaire.
- **Protection des mutations** : Les endpoints de mutation (`POST /api/v1/products`, `/api/v1/ml/train`, `/api/v1/scraping/*`) exigent le header `Authorization: Bearer <SCRAPER_API_KEY>`.
