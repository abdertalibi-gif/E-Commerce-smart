"""add_provenance_and_verification_fields

Revision ID: b2c3d4e5f6a1
Revises: f6fe4b42c6ac
Create Date: 2026-12-08 05:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "b2c3d4e5f6a1"
down_revision: Union[str, None] = "f6fe4b42c6ac"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column("source", sa.String(length=64), nullable=False, server_default="manual"),
    )
    op.add_column(
        "products",
        sa.Column("source_url", sa.String(length=512), nullable=True),
    )

    op.add_column(
        "prices",
        sa.Column("source", sa.String(length=64), nullable=False, server_default="manual"),
    )
    op.add_column(
        "prices",
        sa.Column("source_url", sa.String(length=512), nullable=True),
    )
    op.add_column(
        "prices",
        sa.Column(
            "verification_status",
            sa.String(length=32),
            nullable=False,
            server_default="verified",
        ),
    )
    op.create_index(op.f("ix_prices_source"), "prices", ["source"], unique=False)

    op.add_column(
        "reviews",
        sa.Column("author", sa.String(length=120), nullable=True),
    )
    op.add_column(
        "reviews",
        sa.Column("source", sa.String(length=64), nullable=False, server_default="manual"),
    )
    op.add_column(
        "reviews",
        sa.Column("source_url", sa.String(length=512), nullable=True),
    )
    op.add_column(
        "reviews",
        sa.Column(
            "verification_status",
            sa.String(length=32),
            nullable=False,
            server_default="verified",
        ),
    )
    op.create_index(op.f("ix_reviews_source"), "reviews", ["source"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_reviews_source"), table_name="reviews")
    op.drop_column("reviews", "verification_status")
    op.drop_column("reviews", "source_url")
    op.drop_column("reviews", "source")
    op.drop_column("reviews", "author")

    op.drop_index(op.f("ix_prices_source"), table_name="prices")
    op.drop_column("prices", "verification_status")
    op.drop_column("prices", "source_url")
    op.drop_column("prices", "source")

    op.drop_column("products", "source_url")
    op.drop_column("products", "source")
