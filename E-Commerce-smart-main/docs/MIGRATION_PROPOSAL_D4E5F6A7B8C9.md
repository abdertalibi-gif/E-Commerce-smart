# Migration additive proposée — `d4e5f6a7b8c9`

**Statut : PROPOSÉE, NON EXÉCUTÉE SUR NEON.** Aucune commande `alembic upgrade` n'a été lancée contre la base de production. Aucune donnée existante n'a été modifiée, supprimée ou fusionnée.

Fichier : `backend/alembic/versions/d4e5f6a7b8c9_add_verification_trace_and_stable_identity.py`  
Révision précédente : `b2c3d4e5f6a1`

---

## 1. SQL exact (PostgreSQL / Neon)

```sql
CREATE TABLE verification_observations (
    id                  SERIAL PRIMARY KEY,
    product_id          INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    seller_id           INTEGER NOT NULL REFERENCES sellers(id) ON DELETE CASCADE,
    source              VARCHAR(64) NOT NULL,
    source_url          VARCHAR(512),
    checked_at          TIMESTAMPTZ NOT NULL,
    observed_at         TIMESTAMPTZ,
    price               NUMERIC(12,2),
    previous_price      NUMERIC(12,2),
    currency            VARCHAR(8),
    verification_status VARCHAR(32) NOT NULL DEFAULT 'verified',
    comparison_result   VARCHAR(32) NOT NULL,
    note                TEXT,
    job_id              INTEGER,
    CONSTRAINT ck_verification_comparison_result CHECK (
        comparison_result IN (
            'unchanged', 'changed', 'unavailable', 'invalid', 'source_unavailable'
        )
    ),
    CONSTRAINT ck_verification_price_non_negative CHECK (price IS NULL OR price >= 0)
);

CREATE INDEX ix_verification_product_checked
    ON verification_observations (product_id, checked_at);
CREATE INDEX ix_verification_source_checked
    ON verification_observations (source, checked_at);

CREATE TABLE product_identities (
    identity_key VARCHAR(32) PRIMARY KEY,
    product_id   INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    source       VARCHAR(64) NOT NULL,
    source_url   VARCHAR(512),
    created_at   TIMESTAMPTZ NOT NULL
);
CREATE INDEX ix_product_identities_product ON product_identities (product_id);

ALTER TABLE scraping_jobs
    ADD COLUMN owner_pid            INTEGER,
    ADD COLUMN heartbeat_at         TIMESTAMPTZ,
    ADD COLUMN deadline_at          TIMESTAMPTZ,
    ADD COLUMN cancel_requested_at  TIMESTAMPTZ,
    ADD COLUMN products_examined    INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN prices_detected      INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN price_changes        INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN prices_unchanged     INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN rejected_count       INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN verification_writes  INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN last_checked_at      TIMESTAMPTZ,
    ADD COLUMN pages_visited        INTEGER NOT NULL DEFAULT 0;

CREATE INDEX ix_scraping_jobs_status_started
    ON scraping_jobs (status, started_at);
```

**Aucun `DROP`, `TRUNCATE`, `DELETE`, `UPDATE` de ligne existante.** Toutes les colonnes ajoutées sont nullable ou pourvues d'un `DEFAULT` — aucune réécriture de la table `scraping_jobs`.

---

## 2. Index et contraintes

| Objet | Rôle |
|---|---|
| `ix_verification_product_checked (product_id, checked_at)` | « Quand ce produit a-t-il été vérifié pour la dernière fois ? » — requête de staleness |
| `ix_verification_source_checked (source, checked_at)` | Dernière vérification par source pour le dashboard |
| `product_identities.identity_key` (PK) | Une seule identité stable par ressource ; empêche de futurs doublons |
| `ix_product_identities_product` | Retrouver les identités rattachées à un produit |
| `ck_verification_comparison_result` | Empêche l'enregistrement d'un résultat de comparaison inconnu |
| `ck_verification_price_non_negative` | Interdit un prix négatif ; `NULL` autorisé pour « indisponible / invalide » |
| `ix_scraping_jobs_status_started` | Watchdog et récupération des jobs bloqués |

---

## 3. Risques et précautions

1. **Volume** : une trace par produit observé et par job. À 300 s et 60 produits Jumia, ≈ 17 000 lignes/jour. Une politique de rétention devra être décidée séparément ; aucune suppression n'est prévue ici.
2. **Écriture supplémentaire** : chaque observation fait un `INSERT` de plus dans la même transaction que le prix. En cas d'échec, le job est marqué `FAILED`, pas `SUCCESS`.
3. **Clé d'identité** : le backfill n'est volontairement pas exécuté. Les 23 doublons historiques restent en place. Les nouvelles collectes utilisent `source|URL normalisée` (SHA-256, 32 caractères). En cas d'identité ambiguë, le code ne fusionne pas.
4. **Colonnes de jobs** : `scraping_jobs` est petite (~73 lignes) ; l'impact de `ADD COLUMN ... DEFAULT 0` est négligeable.
5. **`downgrade()`** supprimerait les traces et les colonnes : ne jamais l'exécuter en production. Il n'est fourni que pour la complétude technique.

---

## 4. Sauvegarde et rollback

Avant toute exécution :

```powershell
$env:PGPASSWORD = "<secret injecté à l'exécution, jamais commité>"
pg_dump --format=custom --no-owner --no-privileges --file=backup_pre_d4e5f6a7b8c9.dump "$env:DATABASE_URL"
```

Rollback recommandé : restaurer le dump sur une nouvelle branche Neon (PITR) puis basculer — **pas** de `alembic downgrade` sur la base active, car cela détruirait les traces créées entre-temps.

---

## 5. Activation après approbation

1. Appliquer la migration `alembic upgrade d4e5f6a7b8c9` (uniquement après accord explicite).
2. Redémarrer l'API une seule instance.
3. Le code détecte automatiquement les tables via `information_schema` : `verification_persistence_enabled` passe à `true` dans `/api/v1/dashboard/refresh-status`.
4. Les nouveaux jobs repassent au statut `completed` (la preuve de persistance est alors disponible).
5. Le backfill de `product_identities` reste une opération distincte, à valider après examen manuel des 23 doublons.
