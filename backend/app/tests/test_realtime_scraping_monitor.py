from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import requests
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.database import Base, get_db
from app.core.schema_extra import metadata_extra
from app.models.scraping_job import ScrapingJob
from app.scrapers.authorized_source_scraper import AuthorizedSourceScraper
from app.scrapers.base_scraper import BaseScraper, ScrapedProduct, ScrapeResult
from app.scrapers.jumia_scraper import JumiaScraper
from app.scrapers.ultrapc_scraper import UltraPCScraper
from app.services import price_service, product_service, scraping_service
from app.services.monitoring_state import reset_monitoring_state
from app.services.realtime_events import event_bus


@pytest.fixture
def rt_env(monkeypatch):
    event_bus.reset()
    reset_monitoring_state(clear_disk=False)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    metadata_extra.create_all(bind=engine)

    test_settings = Settings(
        app_env="test",
        database_url="sqlite://",
        scraper_api_key="rt-monitor-secret-key",
        scheduler_enabled=False,
        scrape_enabled=False,
        scrape_interval_seconds=300,
        rate_limit_enabled=False,
    )

    from app.main import app

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    monkeypatch.setattr("app.services.scraping_service.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.api.routes.scraping.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.monitoring_state.get_settings", lambda: test_settings)

    with TestClient(app) as client:
        yield client, TestingSessionLocal, test_settings

    app.dependency_overrides.clear()
    metadata_extra.drop_all(bind=engine)
    Base.metadata.drop_all(bind=engine)
    event_bus.reset()
    reset_monitoring_state(clear_disk=False)


def _parse_sse(raw_text: str):
    events = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip() or block.strip().startswith(":"):
            continue
        ev_data = None
        for line in block.splitlines():
            if line.startswith("data:"):
                ev_data = json.loads(line[5:].strip())
        if ev_data:
            events.append(ev_data)
    return events


def test_realtime_sse_streams_all_events_and_confirms_db_writes(rt_env, monkeypatch):
    client, TestingSession, cfg = rt_env

    # Pre-seed one product at 150.0 GBP so an update to 135.0 GBP triggers price_changed
    db = TestingSession()
    try:
        prod = product_service.upsert_product(
            db,
            name="Test Book Changed",
            brand="Catalogue Ouvert",
            model_ref="AUTH-BK-1",
            category="Livres",
            source="authorized_catalog",
            source_url="https://books.toscrape.com/catalogue/book_1/index.html",
        )
        seller = price_service.get_or_create_seller(
            db, "Books to Scrape", "BooksToScrape", "https://books.toscrape.com"
        )
        price_service.record_price_snapshot(
            db,
            prod.id,
            seller.id,
            150.0,
            currency="GBP",
            source="authorized_catalog",
        )
        db.commit()
    finally:
        db.close()

    def fake_scrape_catalog(self, target_url=None, max_pages=1, progress_callback=None):
        if progress_callback:
            progress_callback(
                "page_visited",
                "Page 1 récupérée",
                {"page": 1, "http_status": 200},
                {"current": 1, "total": 1, "measurable": True, "pct": 100.0},
            )
            progress_callback(
                "warning",
                "1 fiche ignorée (prix absent)",
                {"page": 1, "rejected_on_page": 1},
                {"current": 1, "total": 1, "measurable": True, "pct": 100.0},
            )
        return ScrapeResult(
            source="authorized_catalog",
            status="completed",
            products=[
                ScrapedProduct(
                    name="Test Book Changed",
                    brand="Catalogue Ouvert",
                    model_ref="AUTH-BK-1",
                    category="Livres",
                    price=135.0,
                    currency="GBP",
                    seller_name="Books to Scrape",
                    platform="BooksToScrape",
                    website_url="https://books.toscrape.com",
                    source_url="https://books.toscrape.com/catalogue/book_1/index.html",
                    availability="in_stock",
                ),
                ScrapedProduct(
                    name="Test Book New",
                    brand="Catalogue Ouvert",
                    model_ref="AUTH-BK-2",
                    category="Livres",
                    price=42.5,
                    currency="GBP",
                    seller_name="Books to Scrape",
                    platform="BooksToScrape",
                    website_url="https://books.toscrape.com",
                    source_url="https://books.toscrape.com/catalogue/book_2/index.html",
                    availability="in_stock",
                ),
            ],
            pages_visited=1,
            rejected_count=1,
        )

    monkeypatch.setattr(AuthorizedSourceScraper, "scrape_catalog", fake_scrape_catalog)

    start_res = client.post(
        "/api/v1/scraping/jobs/start",
        headers={"Authorization": f"Bearer {cfg.scraper_api_key}"},
        json={"source": "authorized_catalog", "max_pages": 1},
    )
    assert start_res.status_code == 202
    job_id = start_res.json()["id"]

    # Stream SSE until completion
    with client.stream("GET", f"/api/v1/scraping/jobs/{job_id}/events") as sse_res:
        assert sse_res.status_code == 200
        body = "".join(sse_res.iter_text())

    events = _parse_sse(body)
    event_types = [e["event"] for e in events]
    for expected in (
        "job_created",
        "job_started",
        "page_visited",
        "product_examined",
        "price_detected",
        "price_changed",
        "observation_persisted",
        "warning",
        "job_completed",
    ):
        assert expected in event_types

    final_ev = events[-1]
    assert final_ev["event"] == "job_completed"
    assert final_ev["status"] == "completed"
    assert final_ev["monitor_status"] == "SUCCESS"
    assert final_ev["counters"]["products_examined"] == 2
    assert final_ev["counters"]["prices_detected"] == 2
    assert final_ev["counters"]["price_changes"] >= 1
    assert final_ev["counters"]["verification_writes"] >= 1
    assert final_ev["counters"]["rejected_count"] == 1
    assert final_ev["counters"]["pages_visited"] == 1


def test_sse_reconnection_and_persistence_survive_bus_reset(rt_env, monkeypatch):
    client, _, cfg = rt_env

    def fake_scrape_ultrapc(self, target_url=None, max_pages=1, progress_callback=None):
        if progress_callback:
            progress_callback(
                "page_visited",
                "Page 1 UltraPC",
                {"page": 1, "http_status": 200},
                {"current": 1, "total": 1, "measurable": True, "pct": 100.0},
            )
        return ScrapeResult(
            source="ultrapc",
            status="completed",
            products=[
                ScrapedProduct(
                    name="Laptop Test",
                    brand="ASUS",
                    model_ref="UPC-TEST-10",
                    category="Informatique",
                    price=7990.0,
                    currency="MAD",
                    seller_name="UltraPC Maroc",
                    platform="UltraPC",
                    website_url="https://www.ultrapc.ma",
                    source_url="https://www.ultrapc.ma/10-laptop.html",
                    availability="in_stock",
                )
            ],
            pages_visited=1,
            rejected_count=0,
        )

    monkeypatch.setattr(UltraPCScraper, "scrape_catalog", fake_scrape_ultrapc)

    r = client.post(
        "/api/v1/scraping/jobs",
        headers={"Authorization": f"Bearer {cfg.scraper_api_key}"},
        json={"source": "ultrapc", "max_pages": 1, "async_mode": False},
    )
    assert r.status_code == 201
    job_id = r.json()["id"]

    # Simulate backend restart clearing in-memory event bus; DB persisted events must still replay
    event_bus.reset()

    detail_res = client.get(f"/api/v1/scraping/jobs/{job_id}?after_seq=2")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["status"] == "completed"
    assert detail["monitor_status"] == "SUCCESS"
    assert all(ev["seq"] > 2 for ev in detail["events"])

    # SSE Last-Event-ID replay resumes cleanly from seq > 2
    with client.stream(
        "GET",
        f"/api/v1/scraping/jobs/{job_id}/events",
        headers={"Last-Event-ID": "2"},
    ) as sse_res:
        replayed = _parse_sse("".join(sse_res.iter_text()))
    assert len(replayed) >= 1
    assert all(ev["seq"] > 2 for ev in replayed)
    assert replayed[-1]["event"] == "job_completed"


def test_duplicate_active_job_returns_409_and_amazon_stays_blocked(rt_env):
    client, TestingSession, cfg = rt_env
    db = TestingSession()
    try:
        db.add(ScrapingJob(source="jumia", status="running", products_collected=0))
        db.commit()
    finally:
        db.close()

    dup_res = client.post(
        "/api/v1/scraping/jobs/start",
        headers={"Authorization": f"Bearer {cfg.scraper_api_key}"},
        json={"source": "jumia", "max_pages": 1},
    )
    assert dup_res.status_code == 409

    # Amazon must remain BLOCKED
    amz_res = client.post(
        "/api/v1/scraping/jobs",
        headers={"Authorization": f"Bearer {cfg.scraper_api_key}"},
        json={"source": "amazon", "max_pages": 1},
    )
    assert amz_res.status_code == 201
    assert amz_res.json()["status"] == "blocked_policy"
    assert amz_res.json()["monitor_status"] == "BLOCKED"


def test_partial_success_when_db_verification_writes_fail_and_failed_on_network_error(rt_env, monkeypatch):
    client, _, cfg = rt_env

    def fake_scrape_jumia(self, target_url=None, max_pages=1, progress_callback=None):
        return ScrapeResult(
            source="jumia",
            status="completed",
            products=[
                ScrapedProduct(
                    name="Souris Sans Fil",
                    brand="Logitech",
                    model_ref="JUM-M1",
                    category="Informatique",
                    price=249.0,
                    currency="MAD",
                    seller_name="Jumia Maroc",
                    platform="Jumia",
                    website_url="https://www.jumia.ma",
                    source_url="https://www.jumia.ma/m1.html",
                    availability="in_stock",
                )
            ],
            pages_visited=1,
            rejected_count=0,
        )

    monkeypatch.setattr(JumiaScraper, "scrape_catalog", fake_scrape_jumia)
    monkeypatch.setattr(
        "app.services.verification_service.record_observation",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("DB write confirmation failed")),
    )

    partial_res = client.post(
        "/api/v1/scraping/jobs",
        headers={"Authorization": f"Bearer {cfg.scraper_api_key}"},
        json={"source": "jumia", "max_pages": 1},
    )
    assert partial_res.status_code == 201
    body = partial_res.json()
    assert body["status"] == "partial_success"
    assert body["monitor_status"] == "PARTIAL_SUCCESS"

    # Network error must emit error event and result in source_unavailable (FAILED)
    monkeypatch.setattr(UltraPCScraper, "is_allowed_by_robots", lambda self, u: True)
    monkeypatch.setattr(BaseScraper, "_respect_rate_limit", lambda self: None)
    monkeypatch.setattr(
        BaseScraper,
        "_safe_get",
        lambda self, url, timeout=12.0, max_redirects=3: (_ for _ in ()).throw(
            requests.Timeout("Timed out")
        ),
    )

    fail_res = client.post(
        "/api/v1/scraping/jobs",
        headers={"Authorization": f"Bearer {cfg.scraper_api_key}"},
        json={"source": "ultrapc", "max_pages": 1},
    )
    assert fail_res.status_code == 201
    assert fail_res.json()["status"] == "source_unavailable"
    assert fail_res.json()["monitor_status"] == "FAILED"
