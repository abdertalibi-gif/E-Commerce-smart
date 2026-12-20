"""add_verification_trace_and_stable_identity

Revision ID: d4e5f6a7b8c9
Revises: b2c3d4e5f6a1
Create Date: 2026-12-14 16:00:00.000000

MIGRATION ADDITIVE — PROPOSÉE, **NON EXÉCUTÉE**.

Aucune migration de production ne doit être lancée sans approbation explicite.
`upgrade()` ne fait que CREATE TABLE / ADD COLUMN / CREATE INDEX : aucune
suppression, aucune modification de ligne existante, aucun TRUNCATE.
Le backfill éventuel de `product_identities` est fourni en commentaire et n'est
pas exécuté par cette révision.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, None] = "b2c3d4e5f6a1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


COMPARISON_RESULTS = (
    "unchanged",
    "changed",
    "unavailable",
    "invalid",
    "source_unavailable",
)


def upgrade() -> None:
    op.create_table(
        "verification_observations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "seller_id",
            sa.Integer(),
            sa.ForeignKey("sellers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("price", sa.Numeric(12, 2), nullable=True),
        sa.Column("previous_price", sa.Numeric(12, 2), nullable=True),
        sa.Column("currency", sa.String(length=8), nullable=True),
        sa.Column(
            "verification_status",
            sa.String(length=32),
            nullable=False,
            server_default="verified",
        ),
        sa.Column("comparison_result", sa.String(length=32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "comparison_result IN (" + ",".join(f"'{v}'" for v in COMPARISON_RESULTS) + ")",
            name="ck_verification_comparison_result",
        ),
        sa.CheckConstraint(
            "price IS NULL OR price >= 0", name="ck_verification_price_non_negative"
        ),
    )
    op.create_index(
        "ix_verification_product_checked",
        "verification_observations",
        ["product_id", "checked_at"],
        unique=False,
    )
    op.create_index(
        "ix_verification_source_checked",
        "verification_observations",
        ["source", "checked_at"],
        unique=False,
    )

    op.create_table(
        "product_identities",
        sa.Column("identity_key", sa.String(length=32), primary_key=True),
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_product_identities_product",
        "product_identities",
        ["product_id"],
        unique=False,
    )

    for column in (
        sa.Column("owner_pid", sa.Integer(), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("products_examined", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("prices_detected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("price_changes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("prices_unchanged", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejected_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("verification_writes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pages_visited", sa.Integer(), nullable=False, server_default="0"),
    ):
        op.add_column("scraping_jobs", column)

    op.create_index(
        "ix_scraping_jobs_status_started",
        "scraping_jobs",
        ["status", "started_at"],
        unique=False,
    )

    # BACKFILL OPTIONNEL — NON EXÉCUTÉ. À soumettre séparément après validation
    # manuelle des 23 doublons connus (20 Books to Scrape + 3 Jumia) :
    #
    # INSERT INTO product_identities (identity_key, product_id, source, source_url, created_at)
    # SELECT substring(
    #            encode(sha256(convert_to(
    #                lower(source) || '|' ||
    #                regexp_replace(lower(source_url), '[?#].*$', ''), 'UTF8')), 'hex')
    #            from 1 for 32) AS identity_key,
    #        MIN(id) AS product_id, source, MIN(source_url), NOW()
    # FROM products
    # WHERE source_url IS NOT NULL
    # GROUP BY source, regexp_replace(lower(source_url), '[?#].*$', '')
    # ON CONFLICT (identity_key) DO NOTHING;
    #
    # La clé appliquée par l'application est `source_identity_key()` (SHA-256,
    # 32 premiers caractères) : tout backfill doit produire exactement la même
    # valeur, sinon de nouveaux doublons resteraient possibles.


def downgrade() -> None:
    """Inversement technique uniquement — ne jamais exécuter sur Neon en production."""

    op.drop_index("ix_scraping_jobs_status_started", table_name="scraping_jobs")
    for name in (
        "pages_visited",
        "last_checked_at",
        "verification_writes",
        "rejected_count",
        "prices_unchanged",
        "price_changes",
        "prices_detected",
        "products_examined",
        "cancel_requested_at",
        "deadline_at",
        "heartbeat_at",
        "owner_pid",
    ):
        op.drop_column("scraping_jobs", name)

    op.drop_index("ix_product_identities_product", table_name="product_identities")
    op.drop_table("product_identities")

    op.drop_index("ix_verification_source_checked", table_name="verification_observations")
    op.drop_index("ix_verification_product_checked", table_name="verification_observations")
    op.drop_table("verification_observations")
