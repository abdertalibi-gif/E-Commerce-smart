from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import requests
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.database import Base, get_db
from app.main import app
from app.models.scraping_job import ScrapingJob
from app.scheduler.jobs import ScrapingSchedulerManager
from app.scrapers.base_scraper import BaseScraper, RateLimitedError, ScrapedProduct, ScrapeResult
from app.scrapers.jumia_scraper import JumiaScraper
from app.scrapers.ultrapc_scraper import UltraPCScraper
from app.services import price_service, product_service, scraping_service
from app.services.monitoring_state import get_product_verification, reset_monitoring_state


@pytest.fixture
def isolated_env(monkeypatch):
    reset_monitoring_state(clear_disk=False)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    test_settings = Settings(
        app_env="test",
        database_url="sqlite://",
        scraper_api_key="realtime-test-secret-1234",
        scheduler_enabled=False,
        scrape_enabled=False,
        scrape_interval_seconds=300,
        scrape_timezone="UTC",
        stale_observation_hours=24,
        rate_limit_enabled=False,
    )

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    monkeypatch.setattr("app.scheduler.jobs.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.scraping_service.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.api.routes.scraping.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.monitoring_state.get_settings", lambda: test_settings)

    with TestClient(app) as client:
        yield client, TestingSessionLocal, test_settings

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    reset_monitoring_state(clear_disk=False)


def test_scheduler_startup_300s_and_per_source_config(isolated_env, monkeypatch):
    _, TestingSession, _ = isolated_env
    cfg = Settings(
        app_env="test",
        database_url="sqlite://",
        scheduler_enabled=True,
        scrape_enabled=True,
        scrape_interval_seconds=300,
        scrape_timezone="UTC",
        jumia_scrape_enabled=True,
        ultrapc_scrape_enabled=False,
        authorized_catalog_scrape_enabled=True,
        authorized_catalog_scrape_interval_seconds=900,
    )
    monkeypatch.setattr("app.scheduler.jobs.get_settings", lambda: cfg)
    monkeypatch.setattr("app.scheduler.jobs.SessionLocal", TestingSession)

    mgr = ScrapingSchedulerManager()
    started = mgr.start(use_process_lock=False, initial_delay_sec=None)
    try:
        assert started is True
        assert mgr.is_running is True

        jobs = {j.id: j for j in mgr._scheduler.get_jobs()}
        assert "auto_scrape_jumia" in jobs
        assert jobs["auto_scrape_jumia"].trigger.interval == timedelta(seconds=300)
        assert "auto_scrape_ultrapc" not in jobs  # respect de la désactivation par source
        assert "auto_scrape_authorized_catalog" in jobs
        assert jobs["auto_scrape_authorized_catalog"].trigger.interval == timedelta(seconds=900)
        assert "auto_scrape_amazon" not in jobs  # Amazon toujours bloqué
    finally:
        mgr.shutdown()
        assert mgr.is_running is False


def test_scheduler_process_lock_prevents_double_instance(isolated_env, monkeypatch, tmp_path):
    _, TestingSession, _ = isolated_env
    lock_file = tmp_path / "test_scheduler.lock"
    cfg = Settings(
        app_env="test",
        database_url="sqlite://",
        scrape_enabled=True,
        scrape_interval_seconds=300,
    )
    monkeypatch.setattr("app.scheduler.jobs._LOCK_FILE_PATH", lock_file)
    monkeypatch.setattr("app.scheduler.jobs.get_settings", lambda: cfg)
    monkeypatch.setattr("app.scheduler.jobs.SessionLocal", TestingSession)

    mgr1 = ScrapingSchedulerManager()
    mgr2 = ScrapingSchedulerManager()
    try:
        assert mgr1.start(use_process_lock=True, initial_delay_sec=None) is True
        # Une seconde instance (--reload / second worker) ne doit pas démarrer en double
        assert mgr2.start(use_process_lock=True, initial_delay_sec=None) is False
        assert mgr2.is_running is False
    finally:
        mgr2.shutdown()
        mgr1.shutdown()


def test_concurrent_source_lock_blocks_parallel_jobs(isolated_env):
    client, TestingSession, cfg = isolated_env
    lock = scraping_service.get_source_lock("jumia")
    assert lock.acquire(blocking=False) is True
    db = TestingSession()
    try:
        with pytest.raises(RuntimeError):
            scraping_service.run_scraping_job(db, "jumia")

        r = client.post(
            "/api/v1/scraping/jobs",
            headers={"Authorization": f"Bearer {cfg.scraper_api_key}"},
            json={"source": "jumia", "max_pages": 1},
        )
        assert r.status_code == 409
    finally:
        db.close()
        lock.release()


def test_price_change_detection_preserves_history_and_updates_last_checked(isolated_env):
    client, TestingSession, _ = isolated_env
    db = TestingSession()
    try:
        prod = product_service.upsert_product(
            db,
            name="Ecran Test 27p",
            brand="TestBrand",
            model_ref="MON-27-REAL",
            category="Informatique",
            source="jumia",
            source_url="https://www.jumia.ma/ecran-27.html",
        )
        seller = price_service.get_or_create_seller(db, "Jumia Maroc", "Jumia", "https://www.jumia.ma")

        t0 = datetime.now(timezone.utc) - timedelta(minutes=20)
        t1 = t0 + timedelta(minutes=5)
        t2 = t0 + timedelta(minutes=10)
        t3 = t0 + timedelta(minutes=15)

        # 1. Première observation : 1500 MAD
        _, c0 = price_service.record_price_snapshot(
            db, prod.id, seller.id, 1500.0, currency="MAD", collected_at=t0, source="jumia"
        )
        db.commit()
        assert c0 is True

        # 2. Après 5 min : toujours 1500 MAD -> AUCUN faux changement, last_checked_at mis à jour
        _, c1 = price_service.record_price_snapshot(
            db, prod.id, seller.id, 1500.0, currency="MAD", collected_at=t1, source="jumia"
        )
        db.commit()
        assert c1 is False
        verif1 = get_product_verification(prod.id, seller.id)
        assert datetime.fromisoformat(verif1["last_checked_at"]) == t1

        # 3. Après 10 min : baisse réelle à 1450 MAD -> ancienne valeur conservée + nouvelle observation
        _, c2 = price_service.record_price_snapshot(
            db, prod.id, seller.id, 1450.0, currency="MAD", collected_at=t2, source="jumia"
        )
        db.commit()
        assert c2 is True

        # 4. Après 15 min : toujours 1450 MAD -> aucun changement, last_checked_at = t3
        _, c3 = price_service.record_price_snapshot(
            db, prod.id, seller.id, 1450.0, currency="MAD", collected_at=t3, source="jumia"
        )
        db.commit()
        assert c3 is False

        hist_res = client.get(f"/api/v1/products/{prod.id}/price-history")
        assert hist_res.status_code == 200
        hist = hist_res.json()
        assert hist["total_points"] == 2
        assert [p["price"] for p in hist["history"]] == [1500.0, 1450.0]
        assert hist["history"][1]["variation_amount"] == -50.0
        assert hist["history"][1]["variation_pct"] == -3.33
        assert datetime.fromisoformat(hist["last_checked_at"].replace("Z", "+00:00")) == t3
        assert datetime.fromisoformat(hist["last_changed_at"].replace("Z", "+00:00")) == t2

        latest_res = client.get(f"/api/v1/products/{prod.id}/latest-price")
        assert latest_res.status_code == 200
        latest = latest_res.json()
        assert latest["current_price"] == 1450.0
        assert latest["previous_price"] == 1500.0
        assert latest["variation_amount"] == -50.0
        assert latest["currency"] == "MAD"
        assert latest["observations_count"] == 2
    finally:
        db.close()


@pytest.mark.parametrize(
    "status_code,expected_scrape_status,expected_monitor",
    [
        (403, "blocked_policy", "BLOCKED"),
        (429, "rate_limited", "RATE_LIMITED"),
        (503, "source_unavailable", "ERROR"),
    ],
)
def test_http_403_429_503_and_preserve_data(
    isolated_env, monkeypatch, status_code, expected_scrape_status, expected_monitor
):
    client, TestingSession, _ = isolated_env
    db = TestingSession()
    try:
        # Donnée existante qui doit être préservée malgré la panne de source
        prod = product_service.upsert_product(
            db,
            name="PC Existant",
            brand="Dell",
            model_ref="UPC-EX1",
            category="Informatique",
            source="ultrapc",
            source_url="https://www.ultrapc.ma/1-pc.html",
        )
        sel = price_service.get_or_create_seller(db, "UltraPC Maroc", "UltraPC", "https://www.ultrapc.ma")
        price_service.record_price_snapshot(db, prod.id, sel.id, 9990.0, currency="MAD", source="ultrapc")
        db.commit()

        monkeypatch.setattr(UltraPCScraper, "is_allowed_by_robots", lambda self, u: True)

        def fake_safe_get(self, url, timeout=12.0, max_redirects=3):
            return SimpleNamespace(
                status_code=status_code,
                is_redirect=False,
                headers={},
                text="blocked or unavailable",
                raise_for_status=lambda: (_ for _ in ()).throw(
                    requests.HTTPError(f"HTTP {status_code}")
                ),
            )

        monkeypatch.setattr(BaseScraper, "_safe_get", fake_safe_get)
        monkeypatch.setattr(BaseScraper, "_respect_rate_limit", lambda self: None)

        job = scraping_service.run_scraping_job(db, "ultrapc", max_pages=1)
        assert job.status == expected_scrape_status
        assert job.products_collected == 0

        # Les données valides existantes restent intactes
        latest = client.get(f"/api/v1/products/{prod.id}/latest-price").json()
        assert latest["current_price"] == 9990.0

        sources = {s["id"]: s for s in client.get("/api/v1/scraping/sources").json()}
        assert sources["ultrapc"]["monitor_status"] == expected_monitor
    finally:
        db.close()


def test_timeout_handling_marks_error_not_success(isolated_env, monkeypatch):
    client, TestingSession, _ = isolated_env
    db = TestingSession()
    try:
        monkeypatch.setattr(JumiaScraper, "is_allowed_by_robots", lambda self, u: True)
        monkeypatch.setattr(BaseScraper, "_respect_rate_limit", lambda self: None)

        def raise_timeout(self, url, timeout=12.0, max_redirects=3):
            raise requests.Timeout("Read timed out")

        monkeypatch.setattr(BaseScraper, "_safe_get", raise_timeout)
        job = scraping_service.run_scraping_job(db, "jumia", max_pages=1, incremental=True)
        assert job.status == "source_unavailable"
        assert job.products_collected == 0

        sources = {s["id"]: s for s in client.get("/api/v1/scraping/sources").json()}
        assert sources["jumia"]["monitor_status"] == "ERROR"
    finally:
        db.close()


def test_currency_validation_and_recovery_and_api_endpoints(isolated_env):
    client, TestingSession, cfg = isolated_env
    db = TestingSession()
    try:
        prod = product_service.upsert_product(
            db,
            name="Routeur Test",
            brand="TP-Link",
            model_ref="JUM-TP1",
            category="Informatique",
            source="jumia",
            source_url="https://www.jumia.ma/tp1.html",
        )
        sel = price_service.get_or_create_seller(db, "Jumia Maroc", "Jumia", "https://www.jumia.ma")
        with pytest.raises(ValueError):
            price_service.record_price_snapshot(db, prod.id, sel.id, 100.0, currency="EURO")
        with pytest.raises(ValueError):
            price_service.record_price_snapshot(db, prod.id, sel.id, float("nan"), currency="MAD")

        price_service.record_price_snapshot(db, prod.id, sel.id, 350.0, currency="MAD", source="jumia")
        # Job orphelin bloqué en 'running' doit être récupéré
        stale_job = ScrapingJob(
            source="ultrapc",
            status="running",
            started_at=datetime.now(timezone.utc) - timedelta(hours=1),
            products_collected=0,
        )
        db.add(stale_job)
        db.commit()

        recovered = scraping_service.recover_stale_running_jobs(db)
        assert recovered == 1
        db.refresh(stale_job)
        assert stale_job.status == "interrupted"

        # Vérification des nouveaux endpoints et de la protection auth
        assert client.post("/api/v1/scraping/jobs", json={"source": "jumia"}).status_code == 401
        assert client.get("/api/v1/scraping/status").status_code == 200
        assert client.get("/api/v1/scraping/next-runs").status_code == 200
        refresh = client.get("/api/v1/dashboard/refresh-status")
        assert refresh.status_code == 200
        payload = refresh.json()
        assert payload["scrape_interval_seconds"] == 300
        assert payload["products_verified_count"] == 1
        assert payload["blocked_sources_count"] >= 1
    finally:
        db.close()
