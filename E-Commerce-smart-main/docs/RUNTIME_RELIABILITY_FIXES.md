# Corrections du runtime — audit du 14 décembre 2026

## Cause corrigée du blocage Jumia

Le job `#51` (13:48:52) n'a jamais terminé : son thread détenait encore le verrou mémoire de la source. `max_instances=1` a donc fait sauter 12 créneaux successifs. Le watchdog n'existait pas et `recover_stale_running_jobs()` ne savait pas distinguer un thread vivant d'un processus mort.

**Correctif :**
- timeout global par job (`SCRAPER_JOB_TIMEOUT_SEC`, 600 s par défaut), distinct du timeout HTTP (12 s) ;
- annulation **coopérative** (`threading.Event`) vérifiée dans `_safe_get`, les délais de rate-limit et la boucle de persistance ;
- watchdog périodique (`SCRAPER_WATCHDOG_INTERVAL_SEC`, 15 s) qui **ne libère jamais** le verrou et ne tue jamais de thread ;
- registre inter-processus avec PID, identifiant de thread, heartbeat et échéance (`job_runtime.py`) ;
- `recover_stale_running_jobs()` ne marque `INTERRUPTED` que si le PID propriétaire est mort (ou, pour les lignes héritées sans registre, si aucun verrou vivant n'existe dans ce processus) ;
- statut `STALLED` exposé quand le heartbeat disparaît, au lieu du faux `RUNNING`.

Récupération opérationnelle : arrêt contrôlé de l'instance propriétaire, vérification qu'aucun job n'était `running` en base, arrêt effectif des PID, puis démarrage d'**une seule** instance.

Preuve : jobs Jumia **#71** (19:51:32 → 19:52:47), **#74** (19:56:32 → 19:57:50) et **#76** (20:02:51 → 20:04:04), 61 produits examinés chacun, intervalles exacts de 300 s.

## Trace SQL d'une vérification (base de test isolée)

La table `verification_observations` n'existe pas encore sur Neon (migration en attente d'approbation). Le test `test_unchanged_price_creates_persistent_verification_trace` exécute l'insertion suivante sur SQLite :

```sql
INSERT INTO verification_observations
    (product_id, seller_id, source, source_url, checked_at, observed_at,
     price, previous_price, currency, verification_status, comparison_result, note, job_id)
VALUES (1, 1, 'jumia', 'https://www.jumia.ma/test-one.html', ?, ?,
        100.00, NULL, 'MAD', 'verified', 'changed', NULL, 1);

-- second cycle, prix identique :
-- ... comparison_result = 'unchanged', previous_price = 100.00
```

Le test vérifie : 2 traces (`changed` puis `unchanged`), **1 seule ligne de prix**, et un `last_checked_at` non nul. En production, la même trace apparaîtra dès que la migration sera appliquée.

## État des doublons

23 doublons historiques (20 Books to Scrape + 3 Jumia) conservés tels quels. Voir `docs/DUPLICATE_PRODUCTS_REPORT.md`. Aucun nouveau doublon créé par les 8 jobs post-redémarrage.

## Produits réellement vérifiés

La couverture reste partielle : `max_pages=1`, soit 61 produits Jumia par cycle sur 150 produits Jumia présents en base. La rotation est implémentée (`SCRAPER_PAGE_ROTATION_ENABLED`, désactivée par défaut) car elle augmente le nombre de requêtes. Un catalogue partiellement parcouru n'est **jamais** présenté comme entièrement actualisé : `stale_products_count` = 211 au dernier relevé.

## État du scheduler par source

| Source | Statut | Fréquence mesurée | Dernier job terminé |
|---|---|---|---|
| jumia | PARTIAL_SUCCESS (migration en attente) | 300 s | #76 — 20:04:04 |
| ultrapc | PARTIAL_SUCCESS | 300 s | #77 — 20:03:27 |
| authorized_catalog | PARTIAL_SUCCESS | 900 s | #78 — 20:03:49 |
| amazon | BLOCKED | — | 2026-12-08 |

`partial_success` est volontaire : la collecte a bien eu lieu et a persisté ses prix, mais la trace de vérification exigée n'a pas pu être écrite en Neon sans la migration. Un job n'est jamais qualifié de `completed` sans cette preuve.

## Horodatage

`/api/v1/dashboard/clock` mesure l'écart réel : `app_utc_now` ≈ 20:00 UTC, `database_utc_now` ≈ 21:00 UTC, `drift_seconds` ≈ 3616. Aucune compensation n'est appliquée dans le code. L'horloge Windows annonce `+01:00` alors que son heure murale correspond à l'UTC réel : correction à faire au niveau du système (par ex. `w32tm /resync` puis vérification du fuseau), pas en décalant les données. Le frontend affiche désormais explicitement `UTC`.

## Limites restantes

1. Migration `d4e5f6a7b8c9` non appliquée → vérifications non persistées, jobs `partial_success`.
2. 23 doublons historiques non fusionnés (décision humaine requise).
3. Couverture partielle du catalogue ; rotation désactivée par défaut.
4. Décalage d'horloge hôte non corrigé (diagnostic exposé).
5. Amazon reste bloqué sans PA-API 5.0 officielle.
