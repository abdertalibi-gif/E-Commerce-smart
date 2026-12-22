# Rapport de tests et de vérification

**Date :** 13 décembre 2026
**Environnement :** Windows 10/11, PowerShell, Python 3.13.14, Node.js 22.23.1
**Base runtime :** Neon PostgreSQL (`neondb`, PostgreSQL 18.7)

## 1. Résultats réels

| Vérification | Commande | Résultat |
| :--- | :--- | :--- |
| Tests backend | `.venv\Scripts\python.exe -m pytest -v` (depuis `backend`) | **56 passed** (`56 passed, 87 warnings in 17.46s`) |
| TypeScript / lint | `npx tsc --noEmit` | **exit 0** |
| Build production | `npm run build` | **succès** (`built in 2.60s`) |
| Dashboard navigateur | `http://127.0.0.1:3000` | libellé **« FastAPI · Neon PostgreSQL »** affiché, 0 erreur console |
| Page Comparaison | navigation SPA | état vide honnête, aucune ligne multi-vendeurs fictive |
| Page Qualité | navigation SPA | chargée, 0 erreur console |
| Santé API | `GET /api/v1/health` | `status=ok` |
| Dialecte | health payload | `postgresql` |
| Fournisseur | health payload | `neon` |
| Base | health payload | `neondb` |
| TLS client | `driver_connection.info.ssl_in_use` | `True` |
| Révision Alembic | `SELECT version_num` | `b2c3d4e5f6a1` |

Avertissements non bloquants :

- Chunk JS > 500 kB après minification (Vite recommande du code-splitting).
- `tzlocal` : décalage de fuseau système sous Windows (aucun impact sur les
  données UTC).
- `alembic check` : dérive de nommage de contraintes **préexistante**,
  documentée dans `DATABASE.md`.

## 2. Isolation des tests

`backend/conftest.py` force avant tout import applicatif :

```text
APP_ENV=test
DATABASE_URL=sqlite://
SCHEDULER_ENABLED=false
```

- Les tests ne lisent ni n'écrivent dans Neon.
- La vérification PostgreSQL du `lifespan` est ignorée en mode test.
- Aucun test de scraping réel n'est lancé.

## 3. Vérifications runtime effectuées

- Démarrage réel du backend `uvicorn` avec le `.env` local.
- `GET /api/v1/health` → `ok`, base Neon, provider `neon`.
- `GET /api/v1/scraping/sources` → 4 sources (Jumia, UltraPC,
  Books to Scrape, Amazon `blocked_policy`).
- `GET /api/v1/statistics/overview` → 192 produits, 5 avis, 3 vendeurs,
  devise principale `MAD`.
- `GET /api/v1/products/24` → ancienne URL de connexion Jumia bien masquée
  (`source_url` vide).
- `GET /api/v1/comparison` → `0` comparaison : aucune offre multi-vendeurs
  réelle, le backend n'expose plus les produits à offre unique comme des
  « comparaisons ».
- `GET /api/v1/ml/data-quality` → score **98.4**, 192 produits,
  195 relevés, `missing_product_urls = 9`, `missing_price_urls = 9`,
  `duplicate_product_names = 4`, `invalid_prices = 0`,
  `unverified_prices = 0`.

## 4. Corrections apportées pendant la mission

| Problème | Correction |
| :--- | :--- |
| Tests dépendants de Neon / `DATABASE_URL` vide | `backend/conftest.py` isole la suite en SQLite mémoire |
| Test CORS production sans `SCRAPER_API_KEY` | Clé de test fournie explicitement |
| Prix `null` affiché comme `0` | Type `number \| null`, affichage « Données indisponibles » |
| `spreadPct.toFixed()` sur `null` (crash de la page comparaison) | Gardes `null` sur l'écart, le prix min/max et la date |
| Offres à vendeur unique présentées comme comparaisons | `/comparison` ne retourne que les comparaisons multi-offres réelles |
| Catégories `Electronics` / `Électronique` dupliquées | Normalisation canonique à la lecture et à l'ingestion |
| 9 produits + 9 relevés Jumia avec URL de page de connexion | Masqués par l'API et par `safeExternalUrl`, sans supprimer les lignes |
| Date de collecte inventée (`new Date()`) quand absente | `lastCollectedAt = null` |
| Vendeur remplacé par la plateforme quand absent | « Vendeur non renseigné » |
| Spécifications remplies avec la catégorie | Liste vide si aucune description réelle |
| Statut base codé en dur dans le PDF frontend | Utilise le libellé réel du health check |

## 5. Sécurité

- Scan des fichiers suivis : aucun secret réel restant.
- Scan de l'historique : ancienne URL Neon exposée dans `.env.example`
  (commits `a61396b`, `9ab66ce`, `eee0604`, `e8b65ae`, `cca8721`,
  `f9f8e31`). Mot de passe révoqué/roté.
- `backend/.env` ignoré par Git.
- Détails et actions restantes : `SECURITY.md`.

## 6. Ce qui n'a pas été exécuté

| Élément | Raison |
| :--- | :--- |
| Nouveaux jobs de scraping | Interdits tant que la vérification n'est pas terminée |
| Amazon | `blocked_policy` : pas de PA-API officielle |
| Migrations Alembic | Aucune migration nouvelle ; pas de modification destructive sans accord |
| Fusion des 4 groupes de doublons | Opération destructive : validation explicite requise |
| Réécriture de l'historique Git | Opération destructrice : validation explicite requise |

## 7. Conclusion

Le backend, le frontend et la base Neon sont cohérents et fonctionnels. Les
tests, le typage et le build passent. Les données affichées proviennent de
Neon et les cas sans données sont explicitement signalés. Les seuls points
ouverts sont documentés (doublons historiques, dérive de nommage Alembic,
secret présent dans l'historique mais révoqué).
