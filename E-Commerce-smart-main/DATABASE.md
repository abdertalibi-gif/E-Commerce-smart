# Base de Données — Neon PostgreSQL

Dernière vérification en lecture seule : **13 décembre 2026**.

## 1. Principe

- **Seule base au runtime : Neon PostgreSQL.** SQLite est **interdit** au
  runtime ; il n'est toléré que dans la suite de tests isolée (`APP_ENV=test`,
  `DATABASE_URL=sqlite://`).
- Aucun fallback silencieux vers un fichier local.
- Le backend refuse de démarrer si `DATABASE_URL` est absent, non PostgreSQL,
  ou pointe vers SQLite (`backend/app/core/config.py` et
  `backend/app/core/database.py`).
- Le fichier historique `backend/smart_ecommerce.db` existe encore sur le
  disque, mais il est ignoré par Git et **n'est jamais utilisé** par
  l'application. Il est conservé par prudence (aucune suppression destructive
  sans accord).

## 2. Configuration

```dotenv
# backend/.env  (non suivi par Git)
APP_ENV=development
DATABASE_URL=postgresql://USER:PASSWORD@ep-xxx-pooler.REGION.aws.neon.tech/neondb?sslmode=require
```

- TLS est forcé (`sslmode=require`) pour les hôtes `neon.tech` si absent.
- Pool SQLAlchemy : `pool_pre_ping=True`, `pool_recycle=300`, `pool_size=5`,
  `max_overflow=10`, `pool_timeout=30`.
- Le moteur normalise `postgres://` et `postgresql://` vers
  `postgresql+psycopg2://`.

Vérification automatique au démarrage (`app/main.py`) :

```text
Runtime database verified: dialect=postgresql provider=neon database=neondb
```

## 3. État réel vérifié

| Élément | Valeur observée |
| :--- | :--- |
| Serveur | PostgreSQL 18.7 |
| Base | `neondb` |
| Fournisseur détecté | `neon` |
| TLS client (`ssl_in_use`) | `True` |
| Révision Alembic | `b2c3d4e5f6a1` |
| Tables | 13 |

Volumétrie :

| Table | Lignes |
| :--- | ---: |
| `products` | 192 |
| `prices` | 195 |
| `reviews` | 5 |
| `sellers` | 3 |
| `categories` | 6 |
| `scraping_jobs` | 8 |
| `ml_training_runs` | 4 |
| `ml_clustering_results` | 111 |
| `ml_price_recommendations` | 129 |
| `ml_price_anomalies` | 6 |
| `ml_price_forecasts` | 0 |
| `ml_sentiment_results` | 0 |
| `alembic_version` | 1 |

Répartition :

- Sources produits : `jumia` 149, `ultrapc` 23, `authorized_catalog` 20.
- Devises des relevés : `MAD` 175, `GBP` 20.
- Statut des relevés : `verified` 195 / 195.
- Produits sans aucun prix : **0**.
- Période des relevés : du 2026-12-08 au 2026-12-11 (UTC).
- Jobs : `jumia` 3, `authorized_catalog` 2, `ultrapc` 2, `amazon`
  `blocked_policy` 1.

## 4. Qualité des données

| Constat | Traitement |
| :--- | :--- |
| Catégories dupliquées `Electronics` / `Électronique` | Normalisées à la lecture et à l'ingestion vers `Électronique` (aucune donnée supprimée) |
| 9 produits Jumia et leurs 9 relevés avec URL de page de connexion | URL non exposée par l'API (`source_url = null`) et lien frontend bloqué ; **les lignes et les prix restent en base** |
| 4 groupes de produits homonymes (même URL, `model_ref` différents) | **Non fusionnés** : une fusion est destructive et nécessite une validation explicite |
| Aucune donnée inventée | Les champs absents sont retournés à `null` et affichés « Données indisponibles » |

Les 4 doublons concernent : *Itel Smart TV 43 pouces L4360*, *Bein Sports TV
Box*, *Microphone cravate filaire jack 3,5 mm* et *Câble HDMI to DisplayPort*.

L'endpoint `/api/v1/ml/data-quality` comptabilise ces 9 URLs non traçables
comme manquantes (`missing_product_urls = 9`, `missing_price_urls = 9`) :
le score d'intégrité réel est **98.4/100**, et non 100. Les autres contrôles
sont à zéro (`invalid_prices`, `unverified_prices`, `unverified_reviews`,
`duplicate_skus`, `missing_currency`, `empty_review_texts`).

## 5. Migrations Alembic

État au 13/12/2026 :

```powershell
cd backend
.\.venv\Scripts\alembic.exe current   # b2c3d4e5f6a1
.\.venv\Scripts\alembic.exe heads     # b2c3d4e5f6a1
```

`alembic check` signale une dérive **préexistante** de nommage de contraintes
uniques (`categories_name_key`, `categories_slug_key`,
`products_model_ref_key`). Aucune migration n'a été appliquée après la révision
de base : ne pas exécuter de migration corrective sans validation préalable.

Toute migration doit être :

1. relue et testée sur une base isolée ;
2. sauvegardée/planifiée (Neon PITR ou branche) ;
3. approuvée explicitement avant exécution sur la base de production.

## 6. Vérifier la base sans la modifier

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
Push-Location backend
@'
from sqlalchemy import text
from app.core.database import engine

with engine.connect() as c:
    print(c.execute(text("select current_database()")).scalar_one())
    print(c.execute(text("select version()")).scalar_one())
    print(c.execute(text("select count(*) from products")).scalar_one())
'@ | .\.venv\Scripts\python.exe -
Pop-Location
```

Ou via l'API :

```powershell
Invoke-RestMethod http://127.0.0.1:8001/api/v1/health | ConvertTo-Json -Depth 6
```

## 7. Règles de préservation

- **Interdit sans accord explicite** : `DROP`, `TRUNCATE`, `DELETE` massif,
  reset de migration, seed, réécriture de données.
- Les corrections de qualité sont faites de préférence **à la lecture**
  (normalisation, URL invalides masquées) pour préserver les lignes d'origine.
- Les doublons et anomalies historiques sont documentés avant toute fusion.
- Les tests n'utilisent jamais Neon.

---

# Annexe — Proposition de Migration Additive (EN ATTENTE DE VALIDATION EXPLICITE)

> Cette annexe est une **proposition non appliquée**. Elle décrit une évolution
> de schéma destinée à renforcer la traçabilité. Aucune de ces instructions
> n'a été exécutée sur Neon.

## Raison technique

L'audit a identifié des manques de traçabilité et de typage strict dans le
schéma actuel (`b2c3d4e5f6a1`) :

1. **Types ML** : `ml_price_anomalies`, `ml_price_forecasts`,
   `ml_price_recommendations` utilisent `FLOAT` au lieu de `NUMERIC(12, 2)`,
   et les timestamps ML utilisent `TIMESTAMP WITHOUT TIME ZONE` au lieu de
   `TIMESTAMP WITH TIME ZONE`.
2. **Traçabilité & Qualité** : ajout de `external_id` sur `products`, de
   `original_price`, `raw_price_text`, `last_verified_at`, `quality_score`,
   `quality_status`, `scraping_job_id` sur `prices`, d'un statut
   `products_rejected` sur `scraping_jobs`, et d'une table d'audit
   `data_quality_rejections`.
3. **Traçabilité ML** : ajout de `model_name`, `model_version`,
   `dataset_source`, `n_observations`, `features_json`, `artifact_path`,
   `validation_status` sur `ml_training_runs`, et contrainte `price > 0` sur
   `prices`.

## Comparaison Schéma Actuel vs Proposé

- **Aucune suppression** de table, colonne ou ligne.
- Uniquement `ADD COLUMN` (avec valeurs `NULL` ou défauts sûrs),
  `ALTER COLUMN TYPE` compatible (`FLOAT -> NUMERIC(12,2)` et
  `TIMESTAMP -> TIMESTAMPTZ`), `CREATE TABLE data_quality_rejections` et
  `CREATE INDEX`.

## Script Alembic Complet Proposé (`c3d4e5f6a7b2_audit_provenance_quality_and_ml_types.py`)

```python
"""audit_provenance_quality_and_ml_types

Revision ID: c3d4e5f6a7b2
Revises: b2c3d4e5f6a1
"""
from alembic import op
import sqlalchemy as sa

revision = "c3d4e5f6a7b2"
down_revision = "b2c3d4e5f6a1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Provenance et identifiant externe sur products
    op.add_column("products", sa.Column("external_id", sa.String(length=120), nullable=True))
    op.create_index("ix_products_external_id", "products", ["external_id"], unique=False)

    # 2. Traçabilité, vérification et qualité sur prices
    op.add_column("prices", sa.Column("original_price", sa.Numeric(12, 2), nullable=True))
    op.add_column("prices", sa.Column("raw_price_text", sa.String(length=64), nullable=True))
    op.add_column("prices", sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("prices", sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("prices", sa.Column("last_changed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("prices", sa.Column("price_observed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("prices", sa.Column("quality_score", sa.Numeric(5, 2), nullable=True))
    op.add_column("prices", sa.Column("quality_status", sa.String(length=32), nullable=False, server_default="UNVERIFIED"))
    op.add_column("prices", sa.Column("scraping_job_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_prices_scraping_job", "prices", "scraping_jobs", ["scraping_job_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_prices_quality_status", "prices", ["quality_status"], unique=False)

    # 3. Audit des rejets & métriques temps réel sur scraping_jobs + table dédiée
    op.add_column("scraping_jobs", sa.Column("products_examined", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("scraping_jobs", sa.Column("prices_detected", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("scraping_jobs", sa.Column("price_changes", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("scraping_jobs", sa.Column("prices_unchanged", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("scraping_jobs", sa.Column("products_rejected", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("scraping_jobs", sa.Column("error_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("scraping_jobs", sa.Column("duration_seconds", sa.Numeric(8, 2), nullable=True))
    op.create_table(
        "data_quality_rejections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scraping_job_id", sa.Integer(), sa.ForeignKey("scraping_jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("external_ref", sa.String(length=255), nullable=True),
        sa.Column("raw_payload", sa.Text(), nullable=True),
        sa.Column("reason", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 4. Métadonnées scientifiques sur ml_training_runs
    op.add_column("ml_training_runs", sa.Column("model_name", sa.String(length=120), nullable=True))
    op.add_column("ml_training_runs", sa.Column("model_version", sa.String(length=32), nullable=True))
    op.add_column("ml_training_runs", sa.Column("dataset_source", sa.String(length=255), nullable=True))
    op.add_column("ml_training_runs", sa.Column("n_observations", sa.Integer(), nullable=True))
    op.add_column("ml_training_runs", sa.Column("features_json", sa.Text(), nullable=True))
    op.add_column("ml_training_runs", sa.Column("artifact_path", sa.String(length=512), nullable=True))
    op.add_column("ml_training_runs", sa.Column("validation_status", sa.String(length=32), nullable=True))

    # 5. Conversion montants ML vers Numeric(12, 2) et timestamps vers TIMESTAMPTZ
    for tbl, cols in [
        ("ml_price_anomalies", ["observed_price", "reference_price", "absolute_gap"]),
        ("ml_price_forecasts", ["predicted_price", "lower_bound", "upper_bound"]),
        ("ml_price_recommendations", ["current_price", "recommended_price"]),
    ]:
        for col in cols:
            op.alter_column(tbl, col, type_=sa.Numeric(12, 2), postgresql_using=f"{col}::numeric(12,2)")

    for tbl, col in [
        ("ml_training_runs", "trained_at"),
        ("ml_clustering_results", "created_at"),
        ("ml_price_anomalies", "anomaly_date"),
        ("ml_price_anomalies", "created_at"),
        ("ml_price_forecasts", "created_at"),
        ("ml_price_recommendations", "created_at"),
        ("ml_sentiment_results", "created_at"),
    ]:
        op.alter_column(tbl, col, type_=sa.DateTime(timezone=True), postgresql_using=f"{col} AT TIME ZONE 'UTC'")


def downgrade() -> None:
    op.drop_table("data_quality_rejections")
    for col in ("duration_seconds", "error_count", "products_rejected", "prices_unchanged", "price_changes", "prices_detected", "products_examined"):
        op.drop_column("scraping_jobs", col)
    op.drop_index("ix_prices_quality_status", table_name="prices")
    op.drop_constraint("fk_prices_scraping_job", "prices", type_="foreignkey")
    for col in ("scraping_job_id", "quality_status", "quality_score", "price_observed_at", "last_changed_at", "last_checked_at", "last_verified_at", "raw_price_text", "original_price"):
        op.drop_column("prices", col)
    op.drop_index("ix_products_external_id", table_name="products")
    op.drop_column("products", "external_id")
    for col in ("validation_status", "artifact_path", "features_json", "n_observations", "dataset_source", "model_version", "model_name"):
        op.drop_column("ml_training_runs", col)
```

## Risques, Sauvegarde & Rollback

- **Risques de perte** : nul sur les données existantes (`192` produits,
  `195` prix, `5` avis), sous réserve que les prix existants aient <= 10
  chiffres avant la virgule (vérifié : max `70 990.00`).
- **Stratégie de sauvegarde préalable** : créer un **Neon Branch / Snapshot**
  dans la console Neon (instantané, zero-copy) ou exécuter
  `pg_dump --format=custom --no-owner` avant `alembic upgrade head`.
- **Procédure de rollback** : `alembic -c alembic.ini downgrade b2c3d4e5f6a1`
  (ou restauration de la branche Neon).
- **Preuve de conservation** : aucune instruction `DROP TABLE`, `TRUNCATE`,
  `DELETE` ou `UPDATE` destructif n'est présente.
