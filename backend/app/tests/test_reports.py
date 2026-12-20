from datetime import datetime, timezone
import io
import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
import app.models.ml_models  # noqa: F401
from app.core.database import Base, get_db
from app.main import app
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review
from app.models.scraping_job import ScrapingJob
from app.models.seller import Seller
from app.services.report_data_service import fetch_report_data
from app.schemas.schemas import ReportFilterRequest


@pytest.fixture()
def client_and_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()

    def override_get_db():
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db

    # Inserer des donnees reelles de test
    p1 = Product(
        name="Samsung Galaxy S24 Ultra",
        brand="Samsung",
        model_ref="JUM-S24U-TEST",
        category="Smartphones",
        source="jumia",
        source_url="https://www.jumia.ma/test-s24.html",
    )
    s1 = Seller(
        name="Jumia Maroc",
        platform="Jumia",
        website_url="https://www.jumia.ma",
    )
    session.add_all([p1, s1])
    session.commit()

    pr1 = PriceHistory(
        product_id=p1.id,
        seller_id=s1.id,
        price=12499.0,
        currency="MAD",
        availability="in_stock",
        source="jumia",
        source_url="https://www.jumia.ma/test-s24.html",
        verification_status="verified",
    )
    rev1 = Review(
        product_id=p1.id,
        seller_id=s1.id,
        rating=5,
        review_text="Excellent smartphone, autonomie parfaite.",
        author="Ahmed",
        source="jumia",
        review_date=datetime.now(timezone.utc),
        verification_status="verified",
    )
    job1 = ScrapingJob(
        source="jumia",
        status="completed",
        products_collected=1,
    )
    session.add_all([pr1, rev1, job1])
    session.commit()

    test_client = TestClient(app)
    try:
        yield test_client, session
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(bind=engine)


def test_reports_preview_endpoint(client_and_db):
    client, _ = client_and_db
    res = client.post(
        "/api/v1/reports/preview",
        json={"title": "Rapport Test E-Commerce", "period": "all", "source": "all", "category": "all"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["title"] == "Rapport Test E-Commerce"
    assert data["total_products"] == 1
    assert data["total_prices"] == 1
    assert data["total_reviews"] == 1
    assert data["total_sellers"] == 1
    assert len(data["sample_products"]) == 1
    assert data["sample_products"][0]["name"].startswith("Samsung Galaxy")


def test_reports_pdf_generation(client_and_db):
    client, _ = client_and_db
    res = client.post(
        "/api/v1/reports/pdf",
        json={"title": "Audit Tarifaire Q4", "period": "all"},
    )
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/pdf"
    assert "attachment; filename=" in res.headers["content-disposition"]
    # Un fichier PDF valide commence par l'en-tête %PDF
    assert res.content.startswith(b"%PDF")
    assert len(res.content) > 1000  # Doit contenir la mise en page, graphiques et polices


def test_reports_excel_generation(client_and_db):
    client, _ = client_and_db
    res = client.post(
        "/api/v1/reports/excel",
        json={"title": "Rapport Excel Pro", "period": "all"},
    )
    assert res.status_code == 200
    assert "spreadsheetml" in res.headers["content-type"]
    assert "attachment; filename=" in res.headers["content-disposition"]
    # Vérification que le fichier est un classeur Excel valide et non corrompu
    excel_file = io.BytesIO(res.content)
    wb = openpyxl.load_workbook(excel_file)
    expected_sheets = [
        "Résumé",
        "Produits",
        "Prix",
        "Vendeurs",
        "Avis",
        "Sentiments",
        "Clustering",
        "Anomalies",
        "Prévisions",
        "Recommandations",
        "Sources",
    ]
    for name in expected_sheets:
        assert name in wb.sheetnames, f"La feuille '{name}' est manquante dans le classeur Excel"

    # Vérifier le contenu de la feuille Produits
    ws_prod = wb["Produits"]
    assert ws_prod.max_row >= 2
    assert ws_prod.cell(row=2, column=2).value == "Samsung Galaxy S24 Ultra"
    assert ws_prod.cell(row=2, column=6).value == 12499.0


def test_reports_with_empty_database():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()

    def override_get_db():
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    try:
        # Preview vide
        res_prev = client.post("/api/v1/reports/preview", json={})
        assert res_prev.status_code == 200
        assert res_prev.json()["total_products"] == 0

        # PDF avec base vide (ne doit pas planter ni injecter de fausses donnees)
        res_pdf = client.post("/api/v1/reports/pdf", json={})
        assert res_pdf.status_code == 200
        assert res_pdf.content.startswith(b"%PDF")

        # Excel avec base vide
        res_xl = client.post("/api/v1/reports/excel", json={})
        assert res_xl.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(res_xl.content))
        # Doit afficher le message d'absence de données sans crash
        assert "Aucune donnée" in str(wb["Produits"].cell(row=2, column=1).value)
    finally:
        app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(bind=engine)
