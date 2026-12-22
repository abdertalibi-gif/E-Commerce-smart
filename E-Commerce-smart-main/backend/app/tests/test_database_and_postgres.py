from datetime import datetime, timedelta, timezone
import os
import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateTable

from app.core.database import Base, build_engine, check_database_health
from app.models import Category, PriceHistory, Product, Review, ScrapingJob, Seller
from app.schemas import ProductCreate
from app.services import price_service, product_service, review_service


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_postgres_dialect_and_ddl_compilation():
    """Vérifie que tous les modèles compilent proprement en DDL PostgreSQL."""
    pg_engine = build_engine("postgresql+psycopg2://postgres:postgres@localhost:5432/smart_ecommerce")
    assert pg_engine.dialect.name == "postgresql"

    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
        assert f"CREATE TABLE {table.name}" in ddl

    live_pg_url = os.getenv("TEST_POSTGRES_URL")
    if live_pg_url:
        live_engine = build_engine(live_pg_url)
        SessionPg = sessionmaker(bind=live_engine)
        with SessionPg() as s:
            health = check_database_health(s)
            assert health["connected"] is True
            assert health["dialect"] == "postgresql"


def test_table_creation_and_health(db_session):
    health = check_database_health(db_session)
    assert health["connected"] is True

    inspector = inspect(db_session.bind)
    tables = set(inspector.get_table_names())
    assert {"categories", "products", "sellers", "prices", "reviews", "scraping_jobs"}.issubset(
        tables
    )


def test_crud_products(db_session):
    created = product_service.create_product(
        db_session,
        ProductCreate(
            name="Sony WH-1000XM5",
            brand="Sony",
            model_ref="WH-1000XM5-BLK",
            category="Audio",
            description="Casque ANC",
        ),
    )
    assert created.id is not None
    assert created.model_ref == "WH-1000XM5-BLK"

    # Unicité model_ref
    with pytest.raises(ValueError):
        product_service.create_product(
            db_session,
            ProductCreate(
                name="Doublon",
                brand="Sony",
                model_ref="WH-1000XM5-BLK",
                category="Audio",
            ),
        )

    listing = product_service.list_products(db_session, search="WH-1000XM5")
    assert listing.total == 1
    assert listing.items[0].name == "Sony WH-1000XM5"


def test_crud_prices_and_deduplication(db_session):
    prod = product_service.create_product(
        db_session,
        ProductCreate(
            name="Garmin Forerunner 265",
            brand="Garmin",
            model_ref="FR265-BLK",
            category="Objets Connectés",
        ),
    )
    seller = price_service.get_or_create_seller(
        db_session, name="Amazon EU", platform="Amazon", website_url="https://www.amazon.fr"
    )
    db_session.commit()

    t1 = datetime.now(timezone.utc) - timedelta(days=2)
    t2 = datetime.now(timezone.utc) - timedelta(days=1)
    t3 = datetime.now(timezone.utc)

    _, c1 = price_service.record_price_snapshot(
        db_session, prod.id, seller.id, price=4500.0, collected_at=t1
    )
    # Même prix immédiatement -> dédupliqué
    _, c2 = price_service.record_price_snapshot(
        db_session, prod.id, seller.id, price=4500.0, collected_at=t2
    )
    # Prix modifié -> conservé dans l'historique
    _, c3 = price_service.record_price_snapshot(
        db_session, prod.id, seller.id, price=4290.0, collected_at=t3
    )
    db_session.commit()

    assert c1 is True
    assert c2 is False
    assert c3 is True

    history = price_service.get_price_history_for_product(db_session, prod.id)
    assert history is not None
    assert history.total_points == 2
    assert history.history[1].variation_amount == -210.0


def test_crud_reviews_and_constraints(db_session):
    prod = product_service.create_product(
        db_session,
        ProductCreate(
            name="MacBook Air M3",
            brand="Apple",
            model_ref="MBA-M3-256",
            category="Informatique",
        ),
    )
    seller = price_service.get_or_create_seller(
        db_session, name="Fnac Direct", platform="Fnac", website_url="https://www.fnac.com"
    )
    db_session.commit()

    _, added1 = review_service.add_review_if_new(
        db_session, prod.id, seller.id, rating=5, review_text="Autonomie remarquable."
    )
    _, added2 = review_service.add_review_if_new(
        db_session, prod.id, seller.id, rating=5, review_text="Autonomie remarquable."
    )
    db_session.commit()
    assert added1 is True
    assert added2 is False

    with pytest.raises(ValueError):
        review_service.add_review_if_new(
            db_session, prod.id, seller.id, rating=6, review_text="Note invalide"
        )
