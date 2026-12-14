from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.database import Base, get_db
from app.main import app
from app.scrapers.base_scraper import ScrapeResult, ScrapedProduct, ScrapedReview
from app.services import price_service, product_service, review_service, scraping_service


@pytest.fixture()
def client_and_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_settings = Settings(
        app_env="test",
        database_url="sqlite://",
        scraper_api_key="test-secret-sdia-key",
        scheduler_enabled=False,
    )

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    # Seed minimal verified data for API queries
    db = TestingSessionLocal()
    p1 = product_service.upsert_product(
        db,
        name="Sony WH-1000XM5",
        brand="Sony",
        model_ref="WH-1000XM5-BLK",
        category="Audio",
    )
    p2 = product_service.upsert_product(
        db,
        name="Samsung Galaxy S24 Ultra",
        brand="Samsung",
        model_ref="SM-S928B-256",
        category="Smartphones",
    )
    s_amz = price_service.get_or_create_seller(db, "Amazon EU", "Amazon", "https://amazon.fr")
    s_jum = price_service.get_or_create_seller(db, "Jumia Store", "Jumia", "https://jumia.ma")

    price_service.record_price_snapshot(db, p1.id, s_amz.id, 3590.0)
    price_service.record_price_snapshot(db, p1.id, s_amz.id, 3290.0)
    price_service.record_price_snapshot(db, p1.id, s_jum.id, 3740.0)
    price_service.record_price_snapshot(db, p2.id, s_jum.id, 12150.0)

    review_service.add_review_if_new(db, p1.id, s_amz.id, 5, "Excellente réduction de bruit.")
    review_service.add_review_if_new(db, p2.id, s_jum.id, 4, "Bon smartphone mais livraison lente.")
    db.commit()
    db.close()

    with TestClient(app) as client:
        yield client, TestingSessionLocal

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def test_health_endpoint(client_and_db):
    client, _ = client_and_db
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"]["connected"] is True


def test_products_pagination_search_and_validation(client_and_db):
    client, _ = client_and_db
    resp = client.get("/api/v1/products?page=1&page_size=1")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 2
    assert data["total_pages"] == 2
    assert len(data["items"]) == 1

    search_resp = client.get("/api/v1/products?search=Sony")
    assert search_resp.status_code == 200
    assert search_resp.json()["total"] == 1
    assert search_resp.json()["items"][0]["brand"] == "Sony"

    # Validation error (page=0)
    bad_resp = client.get("/api/v1/products?page=0")
    assert bad_resp.status_code == 422

    # 404 product
    not_found = client.get("/api/v1/products/9999")
    assert not_found.status_code == 404


def test_price_history_and_comparison_endpoints(client_and_db):
    client, _ = client_and_db
    hist = client.get("/api/v1/prices/history/1")
    assert hist.status_code == 200
    assert hist.json()["total_points"] == 3

    cmp_resp = client.get("/api/v1/comparison/WH-1000XM5-BLK")
    assert cmp_resp.status_code == 200
    cmp_body = cmp_resp.json()
    assert cmp_body["cheapest_platform"] == "Amazon"
    assert cmp_body["spread_amount"] == 450.0


def test_competitors_reviews_and_statistics_endpoints(client_and_db):
    client, _ = client_and_db
    comp = client.get("/api/v1/competitors")
    assert comp.status_code == 200
    assert len(comp.json()) == 2

    revs = client.get("/api/v1/reviews?rating=5")
    assert revs.status_code == 200
    assert revs.json()["total"] == 1

    stats = client.get("/api/v1/statistics/overview")
    assert stats.status_code == 200
    assert stats.json()["total_products"] == 2
    assert stats.json()["price_changes_detected"] == 1

    trends = client.get("/api/v1/statistics/market-trends")
    assert trends.status_code == 200
    assert len(trends.json()["series"]) >= 1


def test_scraping_auth_and_job_execution(client_and_db, monkeypatch):
    client, _ = client_and_db

    # Sans authentification -> 401
    unauth = client.post("/api/v1/scraping/jobs", json={"source": "authorized_catalog"})
    assert unauth.status_code == 401

    # Mauvaise clé -> 401
    bad_auth = client.post(
        "/api/v1/scraping/jobs",
        headers={"Authorization": "Bearer wrong-key"},
        json={"source": "authorized_catalog"},
    )
    assert bad_auth.status_code == 401

    # Mock du scraper réseau pour test déterministe hors-ligne
    def fake_scrape(self, target_url=None, max_pages=1, use_playwright=False):
        return ScrapeResult(
            source="authorized_catalog",
            status="completed",
            pages_visited=1,
            products=[
                ScrapedProduct(
                    name="Test Scraped Item",
                    brand="OpenLab",
                    model_ref="AUTH-TEST-01",
                    category="Tests",
                    price=199.5,
                    currency="MAD",
                    seller_name="Open Sandbox",
                    platform="AuthorizedCatalog",
                    website_url="https://books.toscrape.com",
                    reviews=[
                        ScrapedReview(
                            rating=5,
                            review_text="Parfait pour la validation.",
                            review_date=datetime.now(timezone.utc),
                        )
                    ],
                )
            ],
        )

    monkeypatch.setattr(
        scraping_service.AuthorizedSourceScraper,
        "scrape",
        fake_scrape,
    )

    ok_resp = client.post(
        "/api/v1/scraping/jobs",
        headers={"Authorization": "Bearer test-secret-sdia-key"},
        json={"source": "authorized_catalog", "max_pages": 1},
    )
    assert ok_resp.status_code == 201
    job = ok_resp.json()
    # Sans la table de vérification (migration non approuvée), la collecte ne
    # peut pas être qualifiée de "completed" : elle est explicitement partielle.
    assert job["status"] == "partial_success"
    assert "migration additive" in (job.get("errors") or "")
    assert job["products_collected"] == 1

    sources = client.get("/api/v1/scraping/sources")
    assert sources.status_code == 200
    sources_json = sources.json()
    assert len(sources_json) == 4
    assert {s["id"] for s in sources_json} == {
        "jumia",
        "ultrapc",
        "authorized_catalog",
        "amazon",
    }

    # Verify mixed-currency isolation in /comparison/{model_ref}
    db = client_and_db[1]()
    s_uk = price_service.get_or_create_seller(db, "UK Bookshop", "BooksToScrape", "https://books.toscrape.com")
    price_service.record_price_snapshot(
        db,
        product_id=1,
        seller_id=s_uk.id,
        price=290.0,
        currency="GBP",
        source="authorized_catalog",
        source_url="https://books.toscrape.com/test",
    )
    price_service.record_price_snapshot(
        db,
        product_id=2,
        seller_id=s_uk.id,
        price=850.0,
        currency="GBP",
        source="authorized_catalog",
        source_url="https://books.toscrape.com/test-2",
    )
    db.commit()
    db.close()

    mixed_cmp = client.get("/api/v1/comparison/WH-1000XM5-BLK")
    assert mixed_cmp.status_code == 200
    mixed_body = mixed_cmp.json()
    assert mixed_body["currency"] == "MAD"
    assert mixed_body["comparable"] is True
    assert len(mixed_body["offers"]) == 2
    assert len(mixed_body["coherence_warnings"]) >= 1
    assert all(o["currency"] == "MAD" for o in mixed_body["offers"])

    uncomparable_cmp = client.get("/api/v1/comparison/SM-S928B-256")
    assert uncomparable_cmp.status_code == 200
    uncomp_body = uncomparable_cmp.json()
    assert uncomp_body["comparable"] is False
    assert len(uncomp_body["coherence_warnings"]) >= 1


def test_unverified_records_excluded_from_live_endpoints(client_and_db):
    client, TestingSessionLocal = client_and_db
    db = TestingSessionLocal()
    s_jum = price_service.get_or_create_seller(db, "Jumia Store", "Jumia", "https://jumia.ma")

    # Ajouter un prix non vérifié et un avis non vérifié sur le produit 2
    price_service.record_price_snapshot(
        db,
        product_id=2,
        seller_id=s_jum.id,
        price=99999.0,
        currency="MAD",
        source="manual",
        verification_status="unverified",
    )
    review_service.add_review_if_new(
        db,
        product_id=2,
        seller_id=s_jum.id,
        rating=1,
        review_text="Avis non vérifié à exclure du mode LIVE.",
        source="jumia",
        verification_status="unverified",
    )
    db.commit()
    db.close()

    # Le prix à 99999 MAD non vérifié ne doit pas apparaître
    prod2 = client.get("/api/v1/products/2").json()
    assert prod2["latest_price"] == 12150.0
    assert prod2["review_count"] == 1

    hist2 = client.get("/api/v1/prices/history/2").json()
    assert hist2["total_points"] == 1
    assert all(pt["price"] != 99999.0 for pt in hist2["history"])

    revs = client.get("/api/v1/reviews").json()
    assert revs["total"] == 2
    assert all("exclure du mode LIVE" not in r["review_text"] for r in revs["items"])

    stats = client.get("/api/v1/statistics/overview").json()
    assert stats["max_price"] == 12150.0
    assert stats["total_reviews"] == 2


def test_live_version_fingerprint_tracks_real_changes(client_and_db):
    client, TestingSessionLocal = client_and_db

    first = client.get("/api/v1/live/version")
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["fingerprint"]
    assert first_body["changes"]["products"]["rows"] == 2
    assert first_body["changes"]["prices"]["rows"] == 4
    assert first_body["database"] == "sqlite"

    # Aucune modification : l'empreinte doit rester identique.
    second = client.get("/api/v1/live/version")
    assert second.status_code == 200
    assert second.json()["fingerprint"] == first_body["fingerprint"]

    # Ajout réel d'un produit : l'empreinte doit changer immédiatement.
    db = TestingSessionLocal()
    product_service.upsert_product(
        db,
        name="Live Sync Test Product",
        brand="TestBrand",
        model_ref="LIVE-SYNC-TEST-001",
        category="Tests",
    )
    db.commit()
    db.close()

    third = client.get("/api/v1/live/version")
    assert third.status_code == 200
    third_body = third.json()
    assert third_body["fingerprint"] != first_body["fingerprint"]
    assert third_body["changes"]["products"]["rows"] == 3

