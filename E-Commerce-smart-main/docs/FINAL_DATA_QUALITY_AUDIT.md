# FINAL DATA QUALITY AUDIT — SMART E-COMMERCE INTELLIGENCE

**Date de l'audit :** 14 décembre 2026 (`22:14:24 UTC` sur Neon PostgreSQL)  
**Périmètre :** Base Neon PostgreSQL (`neondb`, révision Alembic `d4e5f6a7b8c9`), sauvegarde `backup_pre_d4e5f6a7b8c9.dump`, logique métier backend (`backend/app/`)  
**Mode d'exécution :** Lecture seule strictement (`SELECT` uniquement). Aucune donnée modifiée, aucune collecte lancée, aucun historique supprimé, aucune observation existante reclassée.

---

## Synthèse exécutive & Verdict

**Verdict global : `FAIL` (Qualité sémantique des observations et traçabilité runtime)**  
*(L'intégrité physique du schéma Neon et des 305 relevés historiques de `prices` est préservée, mais **91,97 %** des 249 premières observations — et **94,37 %** des 355 observations au moment de l'audit — sont sémantiquement erronées en `unavailable`.)*

Faits majeurs établis par preuves directes :
1. **229 / 249 (`91,97 %`) des observations sont classées `unavailable` à tort** (`184` Jumia + `45` UltraPC) alors que **100 %** d'entre elles portent un prix strictement positif et vérifié (`22,00` à `70 990,00 MAD`) et que **228 / 229** ont `price == previous_price`. La cause est un défaut de logique métier : `JumiaScraper` et `UltraPCScraper` retournent `availability = "unverified"` sur les cartes catalogue sans mention explicite `"en stock"`, et `classify_comparison()` classe tout statut hors `{"in_stock", "available", "disponible"}` en `"unavailable"` avant même de comparer les prix.
2. **Pollution par écriture de test en production** : l'observation `id = 25` (`job_id = 1`, `source_url = 'https://www.jumia.ma/test-one.html'`, `price = 100.00`, `previous_price = NULL`) provient du script `test_persistence.py` exécuté directement sur Neon.
3. **Traçabilité `source_unavailable` inatteignable en échec réseau total** : dans `scraping_service.run_scraping_job()`, `record_observation()` n'est appelée que dans la boucle `for item in result.products`. Si un scraper échoue avec `products = []`, aucune observation `source_unavailable` n'est persistée.
4. **Les 4 prix supplémentaires (`prices`: `301 -> 305`) sont réels mais antérieurs à la migration `d4e5f6a7b8c9`** : les lignes `id = 362..365` proviennent bien d'une collecte runtime réelle (**Job #71**, `jumia`, `2026-12-14 19:51:40 UTC`), et figurent déjà dans `backup_pre_d4e5f6a7b8c9.dump`. Deux d'entre elles (`364`, `365`) sont des ré-insertions à prix identique provoquées par le passage de `availability` de `'in_stock'` à `'unverified'`.
5. **Inexactitudes dans `docs/FINAL_NEON_MIGRATION_REPORT.md`** : les chiffres rapportés (`changed: 48, unchanged: 42, unavailable: 15, invalid: 5, source_unavailable: 1` et `301` prix) ne correspondent pas aux données réelles de Neon, et la mention « 13 colonnes ajoutées » sur `scraping_jobs` est une erreur typographique pour **12 colonnes** (`7` initiales + `12` ajoutées = `19` réelles).

---

## 1. Analyse des 249 observations (`verification_observations`)

### 1.1 Contexte temporel du jeu audité
Au moment de l'audit en lecture seule (`2026-12-14 22:14:24.673442+00`), la base Neon active (toujours alimentée par le scheduler externe) comptait **355 lignes** dans `verification_observations` (`id` min `3`, `id` max `357` ; les IDs `1` et `2` sont absents de la séquence).

Le sous-ensemble exact de **249 observations** correspond aux **249 premières lignes insérées** (`ORDER BY id ASC LIMIT 249`, soit `id = 3..251`, jusqu'au `job_id = 94` inclus à `2026-12-14 20:38:12.850989+00`). Les jobs `#95` (`jumia`, `+61`), `#96`, `#97` et `#98` (`ultrapc`, `+15` chacun) ont ajouté `+106` lignes ultérieures, toutes également classées `unavailable`.

### 1.2 Répartition complète des 249 observations

#### Par `source`
| `source` | Observations (`n=249`) | Part (%) | Produits distincts | État instantané complet (`n=355`) |
|---|---:|---:|---:|---:|
| `jumia` | **184** | 73,90 % | 61 | 245 |
| `ultrapc` | **45** | 18,07 % | 15 | 75 |
| `authorized_catalog` | **20** | 8,03 % | 20 | 20 |
| `amazon` | **0** | 0,00 % | 0 | 0 |
| **Total** | **249** | **100,00 %** | **96** | **355** |

#### Par `comparison_result`
| `comparison_result` | Observations (`n=249`) | Part (%) | État instantané complet (`n=355`) |
|---|---:|---:|---:|
| `unavailable` | **229** | 91,97 % | 335 |
| `unchanged` | **20** | 8,03 % | 20 |
| `changed` | **0** | 0,00 % | 0 |
| `invalid` | **0** | 0,00 % | 0 |
| `source_unavailable` | **0** | 0,00 % | 0 |
| **Total** | **249** | **100,00 %** | **355** |

*(Écart documentaire constaté : `docs/FINAL_NEON_MIGRATION_REPORT.md` §5 indiquait `changed: 48, unchanged: 42, unavailable: 15, invalid: 5, source_unavailable: 1`, valeurs inexistantes dans Neon.)*

#### Par `verification_status`
| `verification_status` | Observations (`n=249`) | Part (%) | État instantané complet (`n=355`) |
|---|---:|---:|---:|
| `verified` | **249** | 100,00 % | 355 |

#### Par date UTC (`checked_at` vs `observed_at`)
| Date `checked_at` (UTC) | Date `observed_at` (UTC) | Observations (`n=249`) | Explication observée |
|---|---|---:|---|
| `2026-12-14` | `2026-12-13` | **212** | Vérification effectuée le `2026-12-14` sur des produits dont le dernier changement de prix enregistré en `prices` date du `2026-12-13` |
| `2026-12-14` | `2026-12-14` | **37** | Vérification le `2026-12-14` avec dernier relevé `prices` daté du `2026-12-14` (dont `id = 25` synthétique) |
| **Total** | — | **249** | Plage `checked_at` : `2026-12-14 20:28:03.098048+00` → `20:38:12.850989+00` |

#### Par `job_id`
| `job_id` | `source` | Statut job | Début → Fin (UTC) | `comparison_result` | `verification_status` | Obs. (`n=249`) |
|---:|---|---|---|---|---|---:|
| `88` | `jumia` | `completed` | `20:27:51` → `20:29:57` | `unavailable` | `verified` | **61** |
| `89` | `ultrapc` | `completed` | `20:28:06` → `20:28:42` | `unavailable` | `verified` | **15** |
| `1` | `jumia` | `completed` *(2026-12-08)* | `2026-12-14 20:28:30.938196` *(insert direct)* | `unavailable` | `verified` | **1** |
| `90` | `jumia` | `completed` | `20:32:51` → `20:34:45` | `unavailable` | `verified` | **61** |
| `91` | `ultrapc` | `completed` | `20:33:06` → `20:33:38` | `unavailable` | `verified` | **15** |
| `92` | `authorized_catalog` | `completed` | `20:33:21` → `20:34:03` | `unchanged` | `verified` | **20** |
| `93` | `jumia` | `completed` | `20:37:51` → `20:39:35` | `unavailable` | `verified` | **61** |
| `94` | `ultrapc` | `completed` | `20:38:06` → `20:38:34` | `unavailable` | `verified` | **15** |
| **Sous-total audit** | — | — | — | **229 `unavailable`, 20 `unchanged`** | **249 `verified`** | **249** |
| *`95` (post-249)* | `jumia` | `completed` | `20:42:51` → `20:44:32` | `unavailable` | `verified` | *61* |
| *`96` (post-249)* | `ultrapc` | `completed` | `20:43:06` → `20:43:34` | `unavailable` | `verified` | *15* |
| *`97` (post-249)* | `ultrapc` | `completed` | `21:08:51` → `21:09:24` | `unavailable` | `verified` | *15* |
| *`98` (post-249)* | `ultrapc` | `completed` | `21:13:06` → `21:13:37` | `unavailable` | `verified` | *15* |

### 1.3 Analyse détaillée des 229 observations `unavailable`

Preuves quantitatives extraites de Neon sur ces 229 observations :
- **Prix absents (`price IS NULL`) :** `0 / 229` (`0 %`).
- **Prix nuls ou négatifs (`price <= 0`) :** `0 / 229` (`0 %`). Plages observées : `22,00` à `6 900,00 MAD` sur `jumia`, `199,00` à `70 990,00 MAD` sur `ultrapc`.
- **Comparaison `price` vs `previous_price` :**
  - `jumia` : **183 / 184** ont `price == previous_price` ; **1 / 184** (`id = 25`, `job_id = 1`) a `previous_price IS NULL`.
  - `ultrapc` : **45 / 45** ont `price == previous_price`.
- **Champ `note` :** `NULL` sur **229 / 229** lignes.
- **Champ `source_url` :** non NULL et valide sur **229 / 229** lignes.
- **Croisement avec `prices.availability` (dernière ligne par `(product_id, seller_id)`) :**
  - `jumia` (`unavailable`) : **184 / 184** ont `prices.availability = 'unverified'`.
  - `ultrapc` (`unavailable`) : **45 / 45** ont `prices.availability = 'unverified'`.
  - `authorized_catalog` (`unchanged`) : **20 / 20** ont `prices.availability = 'in_stock'`.
  - Dans toute la table `prices` (305 lignes), **0** ligne n'a `availability = 'out_of_stock'` (`152 in_stock / 71 unverified` sur Jumia, `23 in_stock / 19 unverified` sur UltraPC, `40 in_stock` sur BooksToScrape).

#### Interprétation par source (sans reclassification des lignes existantes)

| Source | Nb `unavailable` | Signification réelle prouvée |
|---|---:|---|
| **`jumia`** | **184** | **183 observations runtime :** **aucun** des 5 cas classiques (ni produit réellement hors stock, ni prix absent, ni page inaccessible, ni extraction impossible, ni réponse HTTP/DOM inattendue). Les pages catalogue ont répondu HTTP 200, les prix MAD et URLs ont été extraits avec succès. `JumiaScraper.parse_catalog_html()` (`backend/app/scrapers/jumia_scraper.py` L151-157) affecte `availability = "unverified"` lorsque les cartes catalogue ne contiennent ni mot-clé de rupture ni `"en stock"` / `"disponible"`. `classify_comparison()` classe alors ces fiches en `unavailable` par défaut.<br>**1 observation de test (`id = 25`, `job_id = 1`) :** insertion manuelle via `test_persistence.py` (L41-50, `source_url = 'https://www.jumia.ma/test-one.html'`, `price = 100.00`) sans paramètre `availability`, prenant la valeur par défaut `"unverified"`. |
| **`ultrapc`** | **45** | **Même faux positif d'extraction/classification :** ni hors stock avéré, ni prix absent, ni erreur HTTP/DOM. `UltraPCScraper.parse_catalog_html()` (`backend/app/scrapers/ultrapc_scraper.py` L63-69) ne trouve ni `"rupture"`/`"épuisé"` ni `"en stock"`/`"disponible"` dans les miniatures catalogue PrestaShop et affecte `availability = "unverified"`, converti en `unavailable` par `classify_comparison()`. |
| **`authorized_catalog`** | **0** | Non concerné (`20 / 20` classées `unchanged`) car `AuthorizedSourceScraper.parse_books_html()` (`backend/app/scrapers/authorized_source_scraper.py` L71-75) détecte `.instock.availability` (`"in stock"` → `"in_stock"`). |
| **`amazon`** | **0** | Aucune observation émise : `AmazonScraper.scrape()` (`backend/app/scrapers/amazon_scraper.py` L72-101) retourne `status = "blocked_policy"` avec `products = []` en l'absence de client PA-API 5.0. |

---

## 2. Vérification de la logique métier (`record_observation()`, `scraping_service.py`, scrapers)

Inspection ligne par ligne de `backend/app/services/verification_service.py`, `backend/app/services/scraping_service.py`, `backend/app/services/price_service.py`, et des 4 scrapers :

### 2.1 Matrice de conformité des règles attendues

| Règle auditée | Statut | Preuve dans le code |
|---|---|---|
| **Erreur réseau → `source_unavailable`, jamais `unavailable`** | **NON CONFORME au runtime** *(conforme uniquement en appel direct)* | Les scrapers (`jumia_scraper.py` L261-272, `ultrapc_scraper.py` L168-179, `authorized_source_scraper.py` L179-190) retournent bien `status="source_unavailable"` et `products=[]` sur `RequestException` totale. Mais `scraping_service.py` (L224-298) n'appelle `record_observation()` **que dans la boucle `for item in result.products`**. En échec réseau total (`products=[]`), **aucune trace `source_unavailable` n'est écrite**. En échec partiel (`products` non vide), `result.status` vaut `"partial_success"`, qui est absent de la liste `{"source_unavailable", "blocked_policy", "rate_limited", "failed"}` de `classify_comparison()` (L45-51). |
| **Produit réellement hors stock → `unavailable`** | **CONFORME mais sur-élargi (bug majeur)** | `classify_comparison()` (L54-55) retourne `"unavailable"` pour `out_of_stock`, mais aussi pour `"unverified"` et `"low_stock"` (`base_scraper.py` L399) car la condition teste `not in {"in_stock", "available", "disponible"}`. |
| **Prix manquant non interprété comme `0`** | **CONFORME** *(mais non tracé)* | `BaseScraper.parse_price()` (L147-188) renvoie `None` si le prix est absent ou `<= 0`. Les 4 scrapers ignorent silencieusement (`continue`) toute carte sans prix (`jumia_scraper.py` L123-124, `ultrapc_scraper.py` L47-48, `authorized_source_scraper.py` L56-57, `amazon_scraper.py` L49-50). Dans `classify_comparison()` (L52-53) et `record_observation()` (L98), `price=None` produit `"invalid"` et stocke `NULL`, jamais `0`. |
| **Prix négatif ou invalide → `invalid`** | **CONFORME en unitaire, bloqué en amont au runtime** | `classify_comparison()` (L52-53) : `if price is None or price <= 0: return "invalid"`. Toutefois, au runtime : (1) `BaseScraper.validate_product()` (L388-389) rejette `price <= 0` ou non fini ; (2) `scraping_service.py` (L260) appelle `record_price_snapshot()` **avant** `record_observation()` (L282), et `record_price_snapshot()` (`price_service.py` L54-55) lève `ValueError` si `price <= 0`, faisant échouer tout le job (`failed`) sans écrire de trace `"invalid"`. |
| **Prix identique → `unchanged`** | **PARTIELLEMENT CONFORME** | Fonctionne pour `authorized_catalog` (`in_stock`), mais échoue systématiquement pour `jumia` et `ultrapc` car le test `availability` (L54-55) précède le test `previous_price == price` (L56-57). |
| **Prix différent → `changed`** | **PARTIELLEMENT CONFORME (ambiguïtés)** | Retourne `"changed"` si `availability` est acceptée et que `previous_price != price`, y compris lorsque `previous_price is None` (première observation). Même blocage que ci-dessus si `availability == "unverified"`. |

### 2.2 Cas ambigus documentés

1. **Confusion sémantique `"unverified"` / `"low_stock"` ↔ `"unavailable"` (`verification_service.py` L54-55)** :
   - La disponibilité indéterminée sur une page de liste catalogue (`availability = "unverified"`) signifie *« stock non indiqué sur la vignette »*, pas *« produit hors stock »*. Le contrat `COMPARISON_RESULTS` (5 valeurs : `unchanged`, `changed`, `unavailable`, `invalid`, `source_unavailable`) ne distingue pas « disponibilité non vérifiable sur carte catalogue » et « rupture de stock avérée ».
2. **Effet de bord sur `prices` quand `availability` bascule de `in_stock` à `unverified` (`price_service.py` L79-85)** :
   - `record_price_snapshot()` ne déduplique un prix inchangé que si `last_entry.availability == availability`. Ainsi, lorsqu'un produit initialement marqué `in_stock` (collecte du `2026-12-08`) est re-collecté avec le même prix mais `availability = "unverified"`, une nouvelle ligne redondante est insérée dans `prices` (cas réel prouvé par `prices.id = 364` et `365`).
3. **Première observation classée `"changed"` (`verification_service.py` L56-58)** :
   - Lorsque `previous_price is None` (aucun historique préalable), `classify_comparison()` retourne `"changed"`, bien qu'aucune variation de prix n'ait pu être mesurée.
4. **Absence de filtre de devise dans le calcul de `previous_price` (`scraping_service.py` L248-257)** :
   - La requête `last_price_row` filtre uniquement sur `(product_id, seller_id, verification_status)` sans filtrer `PriceHistory.currency == item.currency`, alors que `record_price_snapshot()` (`price_service.py` L83) compare aussi la devise.
5. **Comparaison `nan` non gardée dans `classify_comparison()` (`verification_service.py` L52)** :
   - Contrairement à `BaseScraper.validate_product()` et `record_price_snapshot()` qui utilisent `math.isfinite()`, `classify_comparison()` ne teste que `price is None or price <= 0`. Or `float("nan") <= 0` vaut `False` en Python ; `record_observation()` L98 évalue également `float("nan") > 0` (`False`) et écrirait `NULL` en base avec un mauvais `comparison_result`.
6. **Échec complet / pagination partielle / items rejetés non tracés dans `verification_observations`** :
   - Les fiches écartées dans les parsers pour prix manquant ou `validate_product() == None` ne produisent aucune trace `invalid`, et `rejected_count` n'est pas incrémenté par les scrapers (`examined_count` vaut simplement `len(deduped)`).

---

## 3. Analyse des 4 prix supplémentaires (`prices` : `301 -> 305`)

Note de schéma : la table `prices` ne contient ni colonne `created_at` ni `observed_at` ; son horodatage de persistance est **`collected_at`** (`timestamp with time zone`, NOT NULL).

### 3.1 Identification exacte des 4 enregistrements (`id = 362..365`)

La requête sur `prices` confirme **301 enregistrements** pour `id <= 361` (jusqu'au `2026-12-14 11:24:46.440433+00`) et exactement **4 enregistrements supplémentaires** (`id = 362` à `365`) :

| `prices.id` | `product_id` (`model_ref`) | `seller_id` | `source` | `price` | `currency` | `availability` | `collected_at` (UTC) | Historique immédiat pour ce `(product_id, seller_id)` |
|---:|---|---:|---|---:|---|---|---|---|
| **362** | `18` (`JUM-XI737EL1HZZJWNAFAMZ`) | `1` | `jumia` | `6099.00` | `MAD` | `unverified` | `2026-12-14 19:51:40.437092+00` | Précédent `id=273` (`5999.00 MAD`, `unverified`, `2026-12-13 17:02:25`) → **hausse réelle `+100,00 MAD`** |
| **363** | `56` (`JUM-GE232CA0QL2P2NAFAMZ`) | `1` | `jumia` | `209.00` | `MAD` | `unverified` | `2026-12-14 19:51:40.493272+00` | Précédent `id=357` (`208.00 MAD`, `unverified`, `2026-12-14 11:24:34`) → **hausse réelle `+1,00 MAD`** |
| **364** | `55` (`JUM-RO725EA0ZX1IYNAFAMZ`) | `1` | `jumia` | `1999.00` | `MAD` | `unverified` | `2026-12-14 19:51:40.512319+00` | Précédent `id=55` (`1999.00 MAD`, **`in_stock`**, `2026-12-08 13:30:36`) → **prix identique**, inséré uniquement car `availability` a changé vers `unverified` |
| **365** | `89` (`JUM-GE232CM0PCKWWNAFAMZ`) | `1` | `jumia` | `800.00` | `MAD` | `unverified` | `2026-12-14 19:51:40.514711+00` | Précédent `id=89` (`800.00 MAD`, **`in_stock`**, `2026-12-08 13:30:42`) → **prix identique**, inséré uniquement car `availability` a changé vers `unverified` |

### 3.2 Origine runtime et chronologie réelle par rapport à la migration

1. **Origine runtime authentique (OUI) :** les 4 lignes ont été collectées lors d'une vraie exécution de `JumiaScraper` sur `https://www.jumia.ma/...`, au cours du **Job #71** (`source = 'jumia'`, `started_at = 2026-12-14 19:51:32.557839+00`, `finished_at = 2026-12-14 19:52:47.740657+00`, `status = 'partial_success'`, `products_collected = 61`).
2. **Antériorité à la migration `d4e5f6a7b8c9` (fait prouvé par le dump) :**
   - L'inspection binaire directe de `backup_pre_d4e5f6a7b8c9.dump` (sauvegarde prise **avant** `alembic upgrade d4e5f6a7b8c9`, incluant les jobs jusqu'à `#87` terminé à `20:23:35 UTC`) montre que **les 305 lignes de `prices` (y compris `362..365`) étaient déjà présentes avant la migration**.
   - **Aucun prix (`0` ligne)** n'a été ajouté dans `prices` **après** l'activation de la migration `d4e5f6a7b8c9` (`job #88` à `20:27:51 UTC` jusqu'au `job #98` à `21:13:37 UTC`, tous avec `price_changes = 0`).
   - L'écart apparent `301` vs `305` provient du fait que `docs/FINAL_NEON_MIGRATION_REPORT.md` et `post_migration_audit.py` ont réutilisé le comptage antérieur à `19:51 UTC` (`301` lignes, `id <= 361`).

---

## 4. Cohérence du schéma (`product_identities` et `scraping_jobs`)

### 4.1 Les 5 colonnes réelles de `product_identities` (vérifiées sur Neon via `information_schema.columns`)

| # | `column_name` | `data_type` | `is_nullable` | `column_default` | Contraintes / Index |
|---:|---|---|---|---|---|
| 1 | `identity_key` | `character varying(32)` | `NO` | `NULL` | `PRIMARY KEY` (`product_identities_pkey`) |
| 2 | `product_id` | `integer` | `NO` | `NULL` | `FK -> products(id) ON DELETE CASCADE`, index `ix_product_identities_product` |
| 3 | `source` | `character varying(64)` | `NO` | `NULL` | — |
| 4 | `source_url` | `character varying(512)` | `YES` | `NULL` | — |
| 5 | `created_at` | `timestamp with time zone` | `NO` | `NULL` | — |

*(Cohérence 100 % conforme avec `backend/app/core/schema_extra.py` L114-129 et `d4e5f6a7b8c9` L88-100 ; `96` identités enregistrées en base à date.)*

### 4.2 Explication de la différence : « 13 colonnes ajoutées » vs « 19 colonnes totales » sur `scraping_jobs`

1. **Colonnes initiales de `scraping_jobs` (`7` colonnes)** — définies dans `backend/alembic/versions/0001_initial_schema.py` (L105-115) et `backend/app/models/scraping_job.py` (L11-22) :
   `id`, `source`, `status`, `started_at`, `finished_at`, `products_collected`, `errors`. *(La révision intermédiaire `b2c3d4e5f6a1` ne modifie pas `scraping_jobs`.)*
2. **Colonnes ajoutées par `d4e5f6a7b8c9` (`12` colonnes, et non `13`)** — définies dans `backend/alembic/versions/d4e5f6a7b8c9_add_verification_trace_and_stable_identity.py` (L108-122) :
   `owner_pid`, `heartbeat_at`, `deadline_at`, `cancel_requested_at`, `products_examined`, `prices_detected`, `price_changes`, `prices_unchanged`, `rejected_count`, `verification_writes`, `last_checked_at`, `pages_visited` (**12 colonnes**), accompagnées de **1 index** (`ix_scraping_jobs_status_started`, L124-129).
3. **Total réel vérifié dans Neon (`information_schema.columns`) :** `7 + 12 = 19` colonnes (`ordinal_position` `1` à `19`).
4. **Origine de l'écart documentaire :** `docs/FINAL_NEON_MIGRATION_REPORT.md` (lignes 54 et 104) mentionne par erreur « 13 colonnes » dans ses titres/textes alors que son propre tableau détaillé (lignes 108-119) n'en liste que **12** (erreur de comptage ou inclusion erronée de l'index `ix_scraping_jobs_status_started`). Le schéma réel en base (`19` colonnes) est exact et complet.

---

## 5. Recommandations correctives (non appliquées lors de cet audit)

1. **Conserver l'historique existant intact** : ne pas supprimer ni reclasser automatiquement les `229` (désormais `335`) observations `unavailable` existantes ; les distinguer analytiquement par la présence de `price > 0` et `prices.availability = 'unverified'`.
2. **Corriger la sémantique de disponibilité / comparaison** :
   - Ne mapper que `out_of_stock` (rupture avérée) vers `"unavailable"`, et comparer `price` vs `previous_price` normalement lorsque `availability == "unverified"` (catalogue sans badge de stock explicite), ou enrichir le schéma avec un statut explicite plutôt que d'écraser des prix valides en `unavailable`.
   - Dans `record_price_snapshot()` (`price_service.py`), éviter d'insérer un nouveau relevé `prices` à prix identique sur simple transition `in_stock -> unverified` lorsque les cartes catalogue n'affichent pas le statut de stock.
3. **Tracer réellement `source_unavailable` et les erreurs dans `scraping_service.py`** : enregistrer une trace de niveau source/produit lorsque `result.products` est vide ou en statut `source_unavailable`/`rate_limited`/`blocked_policy`, et appeler `record_observation()` même lorsque `record_price_snapshot()` rejette un prix invalide (`invalid`).
4. **Supprimer la trace de test et isoler les scripts d'audit** : ne jamais exécuter `test_persistence.py` (qui écrit `job_id=1`, `test-one.html`) contre la base Neon de production.
5. **Mettre à jour `post_migration_audit.py` et la documentation** : remplacer l'assertion figée `prices == 301` et corriger les mentions « 13 colonnes » (`12`) et la distribution `48/42/15/5/1` dans la documentation de migration.
