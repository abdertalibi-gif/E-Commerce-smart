# Rapport de Vérification — Exigence Données 100 % Réelles

**Date de génération & de vérification réelle :** `2026-12-08` (`13:10 UTC`)  
**Base vérifiée :** `backend/smart_ecommerce.db` (schéma migré à la révision Alembic `b2c3d4e5f6a1`)  
**Principe directeur appliqué :** Zéro donnée inventée, zéro taux de change fictif, zéro avis synthétique, séparation stricte DEMO / LIVE sans fallback automatique.

---

## 1. Sources réellement opérationnelles (tests de collecte exécutés)

| Source | Plateforme / URL | Statut vérifié | Produits collectés | Devise réelle | Avis réels collectés | Horodatage de collecte (UTC) |
|---|---|---|---:|---|---:|---|
| **Jumia Maroc** (`jumia`) | `https://www.jumia.ma/electronique/` (2 pages) | `completed` (`ready`) | **95** | `MAD` | **5** (avis clients vérifiés via `/catalog/productratingsreviews/sku/{sku}/`) | `2026-12-08 13:10:12` → `2026-12-08 13:10:27` |
| **UltraPC Maroc** (`ultrapc`) | `https://www.ultrapc.ma/12-pc-pro` (2 pages) | `completed` (`ready`) | **16** | `MAD` | **0** (source sans texte d'avis ; aucun avis fabriqué) | `2026-12-08 13:10:04` → `2026-12-08 13:10:05` |
| **Books to Scrape** (`authorized_catalog`) | `https://books.toscrape.com/catalogue/page-1.html` (1 page) | `completed` (`ready`) | **20** | `GBP` | **0** (source sans texte d'avis ; aucun avis fabriqué) | `2026-12-08 13:10:05` → `2026-12-08 13:10:06` |

---

## 2. Synthèse quantitative des données réelles collectées

- **Nombre réel de produits collectés :** **131**
  - Jumia Maroc : `95`
  - UltraPC Maroc : `16`
  - Books to Scrape : `20`
  - Amazon : `0`
- **Nombre réel d'observations de prix (`prices`) :** **131**
  - Observations en **MAD** : `111` (moyenne : `3 785.18 MAD`, min : `15.00 MAD`, max : `70 990.00 MAD`)
  - Observations en **GBP** : `20` (moyenne : `38.05 GBP`, min : `13.99 GBP`, max : `57.25 GBP`)
  - Prix invalides / devises manquantes : `0`
  - Variations longitudinales détectées (`price_changes_detected`) : `0` (chaque produit dispose à ce stade d'un seul relevé daté du `2026-12-08`)
- **Nombre réel de vendeurs (`sellers`) :** **3** (`Jumia Maroc`, `UltraPC Maroc`, `Books to Scrape`)
- **Nombre réel d'avis clients disponibles (`reviews`) :** **5**
  - Source : `jumia` uniquement (`5` avis marqués `verification_status = "verified"`)
  - Répartition des notes : `4` avis à `5/5`, `1` avis à `4/5` (moyenne globale : `4.80 / 5`)
  - Répartition linguistique détectée : `ar` (`3`), `fr` (`1`), `en` (`1`)
- **Dates de collecte :** `2026-12-08` entre `13:10:04 UTC` et `13:10:27 UTC` (traçabilité complète par ligne : `source`, `source_url`, `collected_at`, `currency`, `availability`, `verification_status`).
- **Comparaisons multi-vendeurs strictes (`model_ref` partagé entre ≥ 2 vendeurs) :** `0` (aucune référence SKU constructeur n'étant encore partagée simultanément entre Jumia et UltraPC sur ces pages ; aucune fusion approximative par nom n'est pratiquée).

---

## 3. Sources indisponibles ou bloquées par conformité

| Source | URL testée | Statut constaté lors du test réel | Cause technique / conformité |
|---|---|---|---|
| **Amazon FR/EU** (`amazon`) | `https://www.amazon.fr` | `blocked_policy` (`products=0`) | Absence d'identifiants officiels `AMAZON_PAAPI_ACCESS_KEY` / `AMAZON_PAAPI_SECRET_KEY`. Aucun contournement CAPTCHA/anti-bot ni scraping HTML non autorisé. |
| **Fnac** | `https://www.fnac.com/` | `HTTP 403 Forbidden` (sonde directe du `2026-12-08`) | Protection anti-bot / blocage d'accès automatisé côté serveur. Non intégrée comme source active. |
| **Cdiscount** | `https://www.cdiscount.com/` | `HTTP 403 Forbidden` (sonde directe du `2026-12-08`) | Protection anti-bot / blocage d'accès automatisé côté serveur. Non intégrée comme source active. |
| **Electroplanet Maroc** | `https://www.electroplanet.ma/` | `HTTP 403 Forbidden` (sonde directe du `2026-12-08`) | Blocage Cloudflare / HTTP 403 envers les collecteurs automatisés. |
| **Open Food Facts** | `https://world.openfoodfacts.org/robots.txt` | `HTTP 200` (`robots.txt` restrictif pour HTML) | L'usage sur le web public est restreint par `robots.txt` pour le scraping HTML ; non utilisé sans flux API dédié configuré. |

---

## 4. Limites légales, méthodologiques et techniques

1. **Conformité ToS & `robots.txt` :** Tout collecteur vérifie `robots.txt` avant requête, s'identifie via `SmartEcommerceIntelligenceBot/1.0`, applique un délai minimal (`2.5 s`) et s'interrompt immédiatement sur `401`/`403`/`429`/CAPTCHA en renvoyant `blocked_policy` ou `source_unavailable`.
2. **Hétérogénéité des devises (Règle 5) :** `MAD` (`111` offres) et `GBP` (`20` offres) ne sont jamais mélangés ni convertis par un taux fixe fictif. Les KPI principaux isolent la devise dominante (`MAD`) et le détail multi-devises reste exposé séparément (`currency_breakdown`).
3. **Appariement strict par référence (`model_ref`) :** Les fiches Jumia (`JUM-*`), UltraPC (`UPC-*`) et BooksToScrape (`BOOK-*`) portent leurs identifiants sources réels ; sans table de correspondance EAN/MPN validée, deux sources distinctes ne sont pas comparées artificiellement.
4. **Profondeur temporelle initiale :** Une seule session de collecte (`2026-12-08`) ne fournit qu'un point par produit (`1` observation), ce qui empêche le calcul de tendances multi-jours et la prévision de séries temporelles tant que des collectes planifiées successives n'auront pas accumulé ≥ 6 dates par produit.
5. **Multilinguisme des avis :** Le corpus réel Jumia contient majoritairement de l'arabe / darija (`3/5`) ; un classifieur TF-IDF basique nécessitera un volume suffisant d'avis annotés par langue pour être statistiquement représentatif.

---

## 5. Métriques Machine Learning réellement calculées

Exécution du pipeline ML (`app.ml.*`) exclusivement sur les **131 produits / 131 relevés / 5 avis réels** :

| Module ML | Statut réel | Détails et métriques exactes calculées |
|---|---|---|
| **Analyse de Sentiments (NLP — TF-IDF + LogReg)** | **`insufficient_data`** | **5** avis réels valides en base (seuil minimal configuré : `12`–`15` avis multi-classes). Aucun avis ni corpus d'entraînement synthétique n'a été généré. |
| **Prévision Temporelle des Prix (Ridge Regression)** | **`insufficient_data`** | `1 / 6` observations temporelles disponibles par produit (`forecast_eligible_series = 0`). Explication affichée : historique insuffisant pour un découpage chronologique 80/20 fiable. |
| **Clustering Produits (K-Means)** | **`ready` (`success`)** | Exécuté uniquement sur les **111** produits en **MAD** (exclusion des 20 produits GBP). `K = 4` sélectionné par recherche de score de silhouette : **Silhouette Score = `0.9465`** (`k=2: 0.9413`, `k=3: 0.9347`, `k=4: 0.9465`, `k=5: 0.8558`). Répartition : `105` / `4` / `1` / `1`. |
| **Détection d'Anomalies Tarifaires (Isolation Forest + IQR)** | **`ready` (`success`)** | **129** observations analysées au sein de groupes comparables `(catégorie, devise)` (≥ 5 obs./groupe). **6 anomalies** détectées (**`4.65 %`**, `6` pics hauts, `0` baisses atypiques) reflétant l'hétérogénéité interne de catégories larges comme *Électronique* / *Informatique*. |
| **Recommandations Tarifaires** | **`ready` (`success`)** | **129** recommandations calculées strictement sur pairs comparables de même catégorie et même devise (`2` produits ignorés pour pairs insuffisants). |

---

## 6. Vérification logicielle associée

- **Migrations Alembic :** appliquées jusqu'à `b2c3d4e5f6a1` (`add_provenance_and_verification_fields`).
- **Tests automatisés (`pytest`) :** **31 / 31 tests réussis** (`30` tests unitaires/intégration backend : scrapers, parsers sans taux fictif, isolation multi-devises, provenance, endpoints API, ML, sécurité SSRF/CORS/auth + `1` test end-to-end Playwright complet sur les 12 pages en mode DEMO et LIVE).
- **Mode LIVE vs DEMO :** le frontend en mode `LIVE` consomme exclusivement l'API FastAPI sans aucun fallback automatique vers les données `DEMO`, affiche les statuts réels (`insufficient_data`, `blocked_policy`, `source_unavailable`, `"Aucune donnée réelle disponible"`), et conserve les devises et URL sources exactes.
