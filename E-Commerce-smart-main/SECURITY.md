# Sécurité — Smart E-Commerce Intelligence

Dernière vérification : **13 décembre 2026**.

## 1. Gestion des secrets

| Règle | État |
| :--- | :--- |
| `backend/.env` contient le secret réel | Oui, **ignoré par Git** |
| `.env.example` contient des placeholders uniquement (copie de travail) | Oui |
| Aucun secret réel dans les fichiers suivis de la copie de travail | Oui (scan du 13/12/2026) |
| Secrets jamais affichés dans les logs applicatifs | Oui |
| Rotation du mot de passe Neon compromis | **Effectuée** |

Vérifier l'ignorance du fichier local :

```powershell
git check-ignore -v backend\.env
# attendu : .gitignore:7:.env*    backend\.env
```

## 2. Incident : identifiants Neon exposés dans l'historique Git

Une URL PostgreSQL Neon réelle (avec mot de passe) a été commitée dans
`.env.example`. Elle apparaît dans les commits suivants :

| Commit | Sujet | Contenu exposé |
| :--- | :--- | :--- |
| `f134e3c` (**HEAD**, `origin/main`) | `security: remove exposed database credentials` | URL Neon réelle |
| `a61396b` | `feat: improve Neon integration and real data validation` | URL Neon réelle |
| `9ab66ce` | checkpoint de session | URL Neon réelle |
| `9ad2c0e` | checkpoint de session | URL Neon réelle |
| `eee0604` | checkpoint de session | URL Neon réelle |
| `e8b65ae`, `cca8721`, `f9f8e31` | checkpoints / configuration Docker | mot de passe Docker local `postgres` (pas un secret Neon) |

**Constat important :** le commit `f134e3c`, bien que nommé
« remove exposed database credentials », **n'a pas supprimé l'URL** (il n'a
retiré qu'une ligne vide). Le fichier `.env.example` de `HEAD` contient donc
toujours l'ancienne URL Neon, et ce commit est déjà présent sur
`origin/main`.

**Mesures prises**

1. Le mot de passe exposé a été **révoqué/roté** côté Neon.
2. L'ancien secret ne permet plus l'authentification
   (`password authentication failed for user 'neondb_owner'` observé avant la
   mise à jour de `backend/.env`).
3. `backend/.env` n'a jamais été suivi par Git.
4. La copie de travail de `.env.example` a été nettoyée :
   `postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require`
   (modification **non encore commitée**).

**Points d'attention restants**

- L'ancien secret reste lisible dans l'historique **et sur le dépôt distant**
  (`origin/main`). Il est inerte (roté), mais doit être considéré comme public.
- Tant que la correction de `.env.example` n'est pas commitée, `HEAD` continue
  d'afficher l'ancienne URL.
- Avant de rendre le dépôt public ou de le partager largement :
  - soit conserver l'historique en sachant que le secret est révoqué ;
  - soit réécrire l'historique (`git filter-repo` / BFG) puis
    `git push --force-with-lease` — **opérations destructrices**, à valider
    explicitement avant exécution.
- Si le dépôt est public, activer GitHub Secret Scanning / Push Protection.

Ne jamais pousser un commit contenant un secret réel.

## 3. Scan effectué

- URLs `postgresql://` avec mot de passe réel dans les fichiers **suivis de la
  copie de travail** : **aucune**.
- Occurrences de `npg_`, `AIza…`, `sk-…`, `ghp_…`, `AKIA…`, clé privée PEM :
  **aucune** dans les fichiers suivis.
- `.env` / `backend/.env` : non suivis, jamais commités.
- Base SQLite `backend/smart_ecommerce.db` : non suivie, jamais utilisée au
  runtime.

Commandes de contrôle (ne pas afficher les valeurs trouvées) :

```powershell
git ls-files | Select-String -Pattern '(^|/)\.env'
git grep -l -E 'npg_[A-Za-z0-9]{8,}|AIza[0-9A-Za-z_-]{20,}|ghp_[A-Za-z0-9]{20,}' -- .
git log --all --oneline -S'npg_' -- .
git log --all --oneline -- .env.example
```

## 4. Protection des endpoints sensibles

- `POST /api/v1/scraping/jobs`, `POST /api/v1/ml/train`,
  `POST /api/v1/products`, mutations de prix/avis : protégés par
  `require_scraper_auth` (clé `SCRAPER_API_KEY`, comparaison en temps constant
  sur octets UTF-8).
- En production, `SCRAPER_API_KEY` doit contenir au moins 16 caractères.
- CORS wildcard (`*`) interdit en production.
- Limite de corps HTTP : 2 Mo (`MAX_REQUEST_BODY_BYTES`).
- Rate limiting sur les POST coûteux (30 req/min par IP et par route).
- En-têtes de sécurité : `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`.
- Documentation OpenAPI/Swagger désactivée en production.
- Les erreurs 500 renvoient un message générique (pas de trace interne).
- `/api/v1/health` masque les détails internes en production.
- Protection SSRF : schémas `http`/`https` uniquement, redirections vers
  IP internes/loopback/métadonnées cloud bloquées.
- Exports Excel : neutralisation des formules (`=`, `+`, `-`, `@`) ; PDF :
  échappement XML des chaînes issues du scraping.

## 5. Accès base de données

- Seul PostgreSQL/Neon est accepté au runtime ; SQLite est rejeté.
- TLS forcé pour les hôtes `neon.tech` si `sslmode` est absent.
- Connexions validées (`pool_pre_ping`) et recyclées (`pool_recycle=300`).
- Vérification `SELECT 1` + base courante au démarrage ; l'API refuse de
  démarrer si la base n'est pas PostgreSQL.
- Les tests utilisent une base SQLite **en mémoire** isolée
  (`APP_ENV=test`), jamais Neon.

## 6. Collecte de données et conformité

- Jumia / UltraPC / Books to Scrape : respect de `robots.txt`, délai minimal
  entre requêtes, User-Agent identifiable, arrêt sur challenge anti-bot.
- Amazon : **bloqué** (`blocked_policy`) sans identifiants officiels PA-API.
  Aucun contournement CAPTCHA, aucune authentification forcée.
- Aucun scraping lancé pendant cette mission sans autorisation explicite.
- Aucune donnée (prix, avis, vendeur, statistique) n'est inventée : les
  indisponibilités sont affichées comme telles.

## 7. À faire avant mise en production

1. Commiter la correction de `.env.example` (placeholder) — et décider du
   traitement de l'historique.
2. Définir un `SCRAPER_API_KEY` robuste (≥ 32 caractères aléatoires) via le
   gestionnaire de secrets.
3. Définir `APP_ENV=production` et des origines CORS explicites.
4. Ne pas exposer `backend/.env` ni le port `8001` publiquement (le proxy
   `server.ts`/Nginx doit rester le seul point d'entrée).
5. Activer GitHub Secret Scanning / Push Protection.
6. Vérifier la rotation de tout secret ayant transité par un chat, un ticket
   ou un historique Git.
