from __future__ import annotations

import os
import socket
from datetime import datetime, timedelta, timezone

import joblib
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.database import Base, get_db
from app.main import app
from app.ml.clustering.product_clustering import train_product_clustering
from app.ml.sentiment.sentiment_model import predict_sentiment
from app.ml.sentiment.sentiment_training import train_sentiment_model
from app.models.category import Category
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review
from app.models.seller import Seller
from app.scrapers.jumia_scraper import JumiaScraper


def test_production_wildcard_cors_rejected():
    production_db = "postgresql+psycopg2://user:password@localhost:5432/smart_ecommerce"
    production_key = "a-strong-production-scraper-key"
    with pytest.raises(ValueError, match="Wildcard CORS"):
        Settings(
            app_env="production",
            cors_origins="*",
            database_url=production_db,
            scraper_api_key=production_key,
        )

    valid = Settings(
        app_env="production",
        cors_origins="https://smart-ecommerce.example.com",
        database_url=production_db,
        scraper_api_key=production_key,
    )
    assert valid.cors_origins_list == ["https://smart-ecommerce.example.com"]


def test_alembic_migrations_upgrade_head(tmp_path, monkeypatch):
    db_path = tmp_path / "alembic_verify.db"
    db_url = f"sqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("APP_ENV", "test")
    get_settings.cache_clear()

    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
    alembic_cfg = Config(os.path.join(backend_dir, "alembic.ini"))
    alembic_cfg.set_main_option("script_location", os.path.join(backend_dir, "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "head")

    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    expected = {
        "alembic_version",
        "categories",
        "products",
        "sellers",
        "prices",
        "reviews",
        "scraping_jobs",
        "ml_sentiment_results",
        "ml_clustering_results",
        "ml_price_anomalies",
        "ml_price_forecasts",
        "ml_price_recommendations",
        "ml_training_runs",
    }
    assert expected.issubset(tables)
    get_settings.cache_clear()


def test_product_mutation_auth_and_payload_limit():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    test_settings = Settings(
        app_env="test",
        database_url="sqlite://",
        scraper_api_key="part4-security-key",
        scheduler_enabled=False,
        max_request_body_bytes=1024,
    )
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    payload = {
        "name": "Logitech MX Master 3S",
        "brand": "Logitech",
        "model_ref": "MX-MASTER-3S",
        "category": "Informatique",
    }

    with TestClient(app) as client:
        # Mutation sans clé -> 401
        r_unauth = client.post("/api/v1/products", json=payload)
        assert r_unauth.status_code == 401

        # Mutation authentifiée -> 201
        r_ok = client.post(
            "/api/v1/products",
            headers={"Authorization": "Bearer part4-security-key"},
            json=payload,
        )
        assert r_ok.status_code == 201
        assert r_ok.json()["model_ref"] == "MX-MASTER-3S"

        # Content-Length > max_request_body_bytes -> 413
        r_large = client.post(
            "/api/v1/products",
            headers={
                "Authorization": "Bearer part4-security-key",
                "Content-Length": "5000000",
            },
            json=payload,
        )
        assert r_large.status_code == 413

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def test_dns_ssrf_private_resolution_blocked(monkeypatch):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    scraper = JumiaScraper()
    with pytest.raises(ValueError, match="IP interne bloquée"):
        scraper.validate_target_url("https://www.jumia.ma/electronics")


def test_ml_joblib_artifacts_lifecycle_and_loading(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()

    cat = Category(name="Informatique", slug="informatique")
    seller = Seller(name="Amazon EU", platform="Amazon", website_url="https://amazon.fr")
    db.add_all([cat, seller])
    db.commit()

    products = []
    prices_list = [1200.0, 3500.0, 7900.0, 14500.0]
    for idx, pr in enumerate(prices_list):
        p = Product(
            name=f"Produit Test {idx}",
            brand="BrandX",
            model_ref=f"REF-{idx}",
            category="Informatique",
            category_id=cat.id,
        )
        db.add(p)
        db.commit()
        db.refresh(p)
        products.append(p)
        db.add(
            PriceHistory(
                product_id=p.id,
                seller_id=seller.id,
                price=pr,
                currency="MAD",
                availability="in_stock",
                collected_at=datetime.now(timezone.utc) - timedelta(days=idx + 1),
            )
        )

    texts = [
        (5, "Excellent produit très rapide et fiable"),
        (5, "Super qualité batterie excellente"),
        (5, "Très satisfait livraison rapide"),
        (4, "Bon rapport qualité prix"),
        (4, "Fonctionne parfaitement bien"),
        (3, "Produit correct sans plus"),
        (3, "Moyen pour le prix demandé"),
        (3, "Acceptable mais emballage simple"),
        (2, "Déçu par la qualité médiocre"),
        (1, "Mauvais produit en panne rapide"),
        (1, "Horrible service client inexistant"),
        (2, "Lent et bruyant je ne recommande pas"),
        (5, "Parfait écran lumineux et fluide"),
        (1, "Catastrophe cassé à la réception"),
    ]
    for i, (rating, txt) in enumerate(texts):
        db.add(
            Review(
                product_id=products[i % len(products)].id,
                seller_id=seller.id,
                rating=rating,
                review_text=txt,
                review_date=datetime.now(timezone.utc) - timedelta(days=i),
            )
        )
    db.commit()

    sent_path = str(tmp_path / "sentiment_model.joblib")
    vec_path = str(tmp_path / "tfidf_vectorizer.joblib")
    km_path = str(tmp_path / "kmeans_model.joblib")
    sc_path = str(tmp_path / "kmeans_scaler.joblib")

    s_res = train_sentiment_model(db, model_path=sent_path, vectorizer_path=vec_path)
    c_res = train_product_clustering(db, model_path=km_path, scaler_path=sc_path)
    assert s_res["status"] == "success"
    assert c_res["status"] == "success"

    # Vérifier présence, taille non nulle et rechargement joblib des 4 artefacts
    for artifact in (sent_path, vec_path, km_path, sc_path):
        assert os.path.exists(artifact)
        assert os.path.getsize(artifact) > 0
        loaded = joblib.load(artifact)
        assert loaded is not None

    pred = predict_sentiment(
        "Excellent ordinateur rapide et fiable",
        model_path=sent_path,
        vectorizer_path=vec_path,
    )
    assert pred["status"] == "success"
    assert pred["sentiment"] in ("positive", "neutral", "negative")

    db.close()
    Base.metadata.drop_all(bind=engine)
