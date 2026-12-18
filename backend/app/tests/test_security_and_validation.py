from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.database import Base, get_db
from app.main import app
from app.ml.forecasting.price_forecasting import forecast_product_price
from app.ml.recommendations.price_recommendations import generate_price_recommendations
from app.ml.sentiment.sentiment_model import predict_sentiment
from app.models.ml_models import SentimentAnalysisResult
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review
from app.models.seller import Seller
from app.scrapers.jumia_scraper import JumiaScraper
from app.scrapers.base_scraper import BaseScraper, ScrapeResult, ScrapedProduct
from app.scrapers.jumia_scraper import JumiaScraper
from app.services import comparison_service, price_service, product_service, scraping_service
from app.services.excel_report_service import build_excel_report


def test_settings_env_file_is_backend_relative():
    expected_env_file = Path(__file__).resolve().parents[2] / ".env"
    assert Settings.model_config["env_file"] == str(expected_env_file)


@pytest.fixture()
def isolated_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    test_settings = Settings(
        app_env="test",
        database_url="sqlite://",
        scraper_api_key="test-sec-key-12345678",
        scheduler_enabled=False,
    )
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    with TestClient(app) as client:
        yield client, TestingSession, test_settings

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def test_settings_reject_sqlite_and_missing_prod_key():
    with pytest.raises(ValueError, match="SQLite is not supported"):
        Settings(app_env="development", database_url="sqlite:///local.db")

    with pytest.raises(ValueError, match="SCRAPER_API_KEY"):
        Settings(
            app_env="production",
            database_url="postgresql://user:pass@ep-test.neon.tech/neondb",
            cors_origins="https://app.example.com",
            scraper_api_key="",
        )


def test_auth_503_x_api_key_and_non_ascii_header(isolated_client):
    client, _, test_settings = isolated_client

    # X-API-Key header works
    r_ok = client.post(
        "/api/v1/products",
        headers={"X-API-Key": "test-sec-key-12345678"},
        json={
            "name": "Test Router",
            "brand": "TP-Link",
            "model_ref": "TPL-AX55",
            "category": "Réseau",
            "source_url": "https://www.jumia.ma/tplink-ax55.html",
        },
    )
    assert r_ok.status_code == 201
    assert r_ok.json()["currency"] is None

    # Duplicate model_ref -> 409 Conflict
    r_dup = client.post(
        "/api/v1/products",
        headers={"X-API-Key": "test-sec-key-12345678"},
        json={
            "name": "Test Router Dup",
            "brand": "TP-Link",
            "model_ref": "TPL-AX55",
            "category": "Réseau",
        },
    )
    assert r_dup.status_code == 409

    # Invalid javascript: URL -> 422
    r_xss_url = client.post(
        "/api/v1/products",
        headers={"X-API-Key": "test-sec-key-12345678"},
        json={
            "name": "XSS Item",
            "brand": "Test",
            "model_ref": "XSS-001",
            "category": "Test",
            "source_url": "javascript:alert(1)",
        },
    )
    assert r_xss_url.status_code == 422

    # Non-ASCII Bearer token -> 401 (never 500 TypeError).
    # httpx requires ASCII for str header values, so send the UTF-8 bytes.
    r_non_ascii = client.post(
        "/api/v1/products",
        headers={"Authorization": "Bearer clé-invalide-éà".encode("utf-8")},
        json={
            "name": "Bad Auth",
            "brand": "Test",
            "model_ref": "BAD-001",
            "category": "Test",
        },
    )
    assert r_non_ascii.status_code == 401

    # Unconfigured SCRAPER_API_KEY -> 503
    no_key_settings = Settings(
        app_env="test",
        database_url="sqlite://",
        scraper_api_key="",
        scheduler_enabled=False,
    )
    app.dependency_overrides[get_settings] = lambda: no_key_settings
    r_503 = client.post(
        "/api/v1/products",
        headers={"Authorization": "Bearer anything"},
        json={
            "name": "No Key",
            "brand": "Test",
            "model_ref": "NK-001",
            "category": "Test",
        },
    )
    assert r_503.status_code == 503
    app.dependency_overrides[get_settings] = lambda: test_settings


def test_health_returns_503_on_db_error(isolated_client, monkeypatch):
    client, _, _ = isolated_client

    def fail_health(_db):
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setattr("app.main.check_database_health", fail_health)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "error"
    assert body["database"]["connected"] is False


def test_parse_price_and_ssrf_redirect_and_robots_429(monkeypatch):
    assert BaseScraper.parse_price("1.299 MAD") == 1299.0
    assert BaseScraper.parse_price("1.299,99 €") == 1299.99
    assert BaseScraper.parse_price("2,149.00 Dhs") == 2149.0
    assert BaseScraper.parse_price("299,00 MAD 399,00 MAD") == 299.0

    scraper = JumiaScraper()

    # SSRF redirect to loopback must be blocked
    def fake_get(url, timeout=5.0, allow_redirects=False):
        return SimpleNamespace(
            status_code=302,
            is_redirect=True,
            headers={"Location": "http://127.0.0.1:8001/admin"},
            text="",
        )

    monkeypatch.setattr(scraper.session, "get", fake_get)
    with pytest.raises(ValueError, match="locales bloqué"):
        scraper._safe_get("https://www.jumia.ma/promo", timeout=5.0)

    # robots.txt 429 / 503 must return False (not allowed)
    monkeypatch.setattr(
        scraper,
        "_safe_get",
        lambda url, timeout=5.0: SimpleNamespace(status_code=429, is_redirect=False, headers={}, text=""),
    )
    assert scraper.is_allowed_by_robots("https://www.jumia.ma/electronique/") is False


def test_authorized_scraper_no_id_collision():
    html = """
    <article class="product_pod">
      <h3><a href="book-alpha_10001/index.html" title="Book Alpha">Book Alpha</a></h3>
      <p class="price_color">£12.50</p>
      <p class="instock availability">In stock</p>
    </article>
    <article class="product_pod">
      <h3><a href="book-beta_20001/index.html" title="Book Beta">Book Beta</a></h3>
      <p class="price_color">£18.00</p>
      <p class="instock availability">In stock</p>
    </article>
    """
    scraper = AuthorizedSourceScraper()
    items, _ = scraper.parse_books_html(html)
    assert len(items) == 2
    assert items[0].model_ref != items[1].model_ref


def test_excel_and_pdf_injection_guards(isolated_client):
    client, TestingSession, _ = isolated_client
    db = TestingSession()
    p = product_service.upsert_product(
        db,
        name='=CMD("calc") <script>alert(1)</script> & Co',
        brand="TestBrand",
        model_ref="SEC-PDF-1",
        category="Test",
        source="jumia",
        source_url="https://www.jumia.ma/sec-1.html",
    )
    s = price_service.get_or_create_seller(db, "Jumia Maroc", "Jumia", "https://www.jumia.ma")
    price_service.record_price_snapshot(db, p.id, s.id, 199.0, currency="MAD")
    rev, _ = review_service_add(db, p.id, s.id, 5, "=HYPERLINK(\"http://evil\",\"click\") <b>ok</b>")
    db.add(
        SentimentAnalysisResult(
            product_id=p.id,
            review_id=rev.id,
            sentiment="positive",
            confidence=0.91,
            model_name="TF-IDF + LogisticRegression",
        )
    )
    db.commit()

    # Excel generation must succeed with SentimentAnalysisResult and neutralize formula injection
    r_xlsx = client.post("/api/v1/reports/excel", json={"title": "Test <Audit>"})
    assert r_xlsx.status_code == 200
    assert r_xlsx.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    import io
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
    ws_prod = wb["Produits"]
    assert str(ws_prod.cell(row=2, column=2).value).startswith("'=CMD")

    # PDF generation must escape XML characters safely without ReportLab crash
    r_pdf = client.post("/api/v1/reports/pdf", json={"title": "Audit <XML> & Security"})
    assert r_pdf.status_code == 200
    assert r_pdf.content.startswith(b"%PDF")
    db.close()


def review_service_add(db, product_id: int, seller_id: int, rating: int, text: str):
    from app.services import review_service

    return review_service.add_review_if_new(db, product_id, seller_id, rating, text)


def test_scraping_job_rollback_on_db_error(isolated_client, monkeypatch):
    _, TestingSession, _ = isolated_client
    db = TestingSession()

    class BrokenScraper:
        def scrape(self, target_url=None, max_pages=1):
            return ScrapeResult(
                source="authorized_catalog",
                status="completed",
                products=[
                    ScrapedProduct(
                        name="Book Test",
                        brand="Brand",
                        model_ref="BK-ERR-1",
                        category="Livres",
                        price=20.0,
                        currency="GBP",
                        seller_name="Books to Scrape",
                        platform="BooksToScrape",
                        website_url="https://books.toscrape.com",
                        source_url="https://books.toscrape.com/1.html",
                    )
                ],
            )

    monkeypatch.setattr(scraping_service, "AuthorizedSourceScraper", lambda **_kw: BrokenScraper())

    def boom_upsert(*_a, **_kw):
        raise RuntimeError("simulated DB failure")

    monkeypatch.setattr(scraping_service, "upsert_product", boom_upsert)
    job = scraping_service.run_scraping_job(db=db, source="authorized_catalog")
    assert job.status == "failed"
    assert job.finished_at is not None
    assert "RuntimeError" in (job.errors or "")
    db.close()


def test_single_offer_not_comparable_and_self_contamination_guard(isolated_client):
    _, TestingSession, _ = isolated_client
    db = TestingSession()
    p1 = product_service.upsert_product(db, "Solo Item", "BrandA", "SOLO-1", "Audio")
    p2 = product_service.upsert_product(db, "Pair Item", "BrandA", "PAIR-2", "Audio")
    s1 = price_service.get_or_create_seller(db, "Seller 1", "Jumia", "https://www.jumia.ma")
    price_service.record_price_snapshot(db, p1.id, s1.id, 500.0, currency="MAD")
    price_service.record_price_snapshot(db, p2.id, s1.id, 900.0, currency="MAD")
    db.commit()

    cmp_res = comparison_service.get_comparison_by_model_ref(db, "SOLO-1")
    assert cmp_res is not None
    assert cmp_res.comparable is False
    assert cmp_res.spread_amount is None
    assert cmp_res.spread_pct is None

    # Only 2 products in Audio with 1 offer each -> external peers count is 1 (< 2), so no recommendation fabricated
    rec_res = generate_price_recommendations(db)
    assert rec_res["status"] == "insufficient_data"
    assert rec_res["recommendations_generated"] == 0
    db.close()


def test_forecasting_get_is_readonly_and_darija_abstains(isolated_client, tmp_path):
    client, TestingSession, _ = isolated_client
    db = TestingSession()
    p = product_service.upsert_product(db, "PC Test", "Dell", "DELL-FC-1", "Informatique")
    s1 = price_service.get_or_create_seller(db, "Seller A", "Jumia", "https://www.jumia.ma")
    s2 = price_service.get_or_create_seller(db, "Seller B", "UltraPC", "https://www.ultrapc.ma")
    base_t = datetime(2026, 11, 1, tzinfo=timezone.utc)
    for i in range(6):
        db.add(
            PriceHistory(
                product_id=p.id,
                seller_id=s1.id,
                price=5000.0 + i * 50,
                currency="MAD",
                availability="in_stock",
                verification_status="verified",
                collected_at=base_t + timedelta(days=i * 2),
            )
        )
    # Single point from Seller B must not be interleaved with Seller A
    db.add(
        PriceHistory(
            product_id=p.id,
            seller_id=s2.id,
            price=9999.0,
            currency="MAD",
            availability="in_stock",
            verification_status="verified",
            collected_at=base_t + timedelta(days=3),
        )
    )
    db.commit()

    from app.models.ml_models import PriceForecastRecord

    r_get = client.get(f"/api/v1/ml/forecast/{p.id}")
    assert r_get.status_code == 200
    body = r_get.json()
    assert body["status"] == "success"
    assert body["seller_id"] == s1.id
    assert body["observations"] == 6
    # GET must NOT persist forecast rows
    assert db.query(PriceForecastRecord).count() == 0

    # Darija / Arabic abstention test (with dummy trained artifacts)
    import joblib
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression

    vec = TfidfVectorizer()
    X = vec.fit_transform(["bon produit rapide", "mauvais produit lent"])
    clf = LogisticRegression().fit(X, ["positive", "negative"])
    m_path = str(tmp_path / "m.joblib")
    v_path = str(tmp_path / "v.joblib")
    joblib.dump(clf, m_path)
    joblib.dump(vec, v_path)

    res_darija = predict_sentiment("hadchi zwin bzaf walakin ghali", model_path=m_path, vectorizer_path=v_path)
    assert res_darija["status"] == "unsupported_language"
    assert res_darija["sentiment"] is None
    res_ar = predict_sentiment("منتج ممتاز جدا", model_path=m_path, vectorizer_path=v_path)
    assert res_ar["status"] == "unsupported_language"
    assert res_ar["sentiment"] is None
    db.close()
