"""Définitions Core pour les tables additives non encore migrées.

Ces tables ne sont pas mappées en ORM afin que l'application continue de
fonctionner **avant** l'application de la migration Alembic proposée. Le code
vérifie leur existence via ``sqlalchemy.inspect`` et n'écrit dedans que lorsqu'elles
existent réellement. Aucune création de table n'est faite ici : la création est
une opération de migration, soumise à approbation.
"""

from __future__ import annotations

from sqlalchemy import (
    CheckConstraint,
    text,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    MetaData,
)

def table_exists(db, table_name: str) -> bool:
    """Vérifie l'existence d'une table via la connexion de la session.

    Ne jamais utiliser ``inspect(engine)`` ici : avec un pool StaticPool (tests
    SQLite) l'inspecteur emprunte la même connexion DBAPI que la session et
    peut y émettre un ROLLBACK, annulant des écritures non encore commitées.
    """

    dialect = db.bind.dialect.name
    if dialect == "sqlite":
        row = db.execute(
            text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:n"),
            {"n": table_name},
        ).first()
    else:
        row = db.execute(
            text(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = current_schema() AND table_name=:n"
            ),
            {"n": table_name},
        ).first()
    return row is not None


def table_columns(db, table_name: str) -> set[str]:
    """Colonnes réellement présentes, lues sur la connexion de la session."""

    dialect = db.bind.dialect.name
    if dialect == "sqlite":
        rows = db.execute(text(f"PRAGMA table_info({table_name})")).all()
        return {str(r[1]) for r in rows}
    rows = db.execute(
        text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name=:n"
        ),
        {"n": table_name},
    ).all()
    return {str(r[0]) for r in rows}


metadata = MetaData()

# Référents minimaux pour la résolution des clés étrangères lors des tests
# (les vraies tables sont créées par Base.metadata, ici `checkfirst` les ignore).
Table("products", metadata, Column("id", Integer, primary_key=True), extend_existing=True)
Table("sellers", metadata, Column("id", Integer, primary_key=True), extend_existing=True)

verification_observations = Table(
    "verification_observations",
    metadata,
    Column("id", Integer, primary_key=True),
    Column(
        "product_id",
        Integer,
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column(
        "seller_id",
        Integer,
        ForeignKey("sellers.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("source", String(64), nullable=False),
    Column("source_url", String(512), nullable=True),
    Column("checked_at", DateTime(timezone=True), nullable=False),
    Column("observed_at", DateTime(timezone=True), nullable=True),
    Column("price", Numeric(12, 2), nullable=True),
    Column("previous_price", Numeric(12, 2), nullable=True),
    Column("currency", String(8), nullable=True),
    Column("verification_status", String(32), nullable=False, default="verified"),
    Column("comparison_result", String(32), nullable=False),
    Column("note", Text, nullable=True),
    Column("job_id", Integer, nullable=True),
    Index("ix_verification_product_checked", "product_id", "checked_at"),
    Index("ix_verification_source_checked", "source", "checked_at"),
    CheckConstraint(
        "comparison_result IN "
        "('unchanged','changed','unavailable','invalid','source_unavailable')",
        name="ck_verification_comparison_result",
    ),
    CheckConstraint("price IS NULL OR price >= 0", name="ck_verification_price_non_negative"),
)

product_identities = Table(
    "product_identities",
    metadata,
    Column("identity_key", String(32), primary_key=True),
    Column(
        "product_id",
        Integer,
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column("source", String(64), nullable=False),
    Column("source_url", String(512), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("ix_product_identities_product", "product_id"),
)

scraping_job_events = Table(
    "scraping_job_events",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("job_id", Integer, nullable=False, index=True),
    Column("seq", Integer, nullable=False),
    Column("event_type", String(48), nullable=False),
    Column("source", String(64), nullable=False),
    Column("activity", String(255), nullable=True),
    Column("payload_json", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("ix_scraping_job_events_job_seq", "job_id", "seq"),
)


COMPARISON_RESULTS = (
    "unchanged",
    "changed",
    "unavailable",
    "invalid",
    "source_unavailable",
)

# Backward-compatible alias: some tests import ``metadata_extra`` (legacy name).
# The canonical object is ``metadata`` above.
metadata_extra = metadata

