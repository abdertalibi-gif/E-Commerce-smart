"""Tests isolés (SQLite) pour la fiabilité du runtime : timeout, watchdog,
récupération sûre, persistance des vérifications et identité stable."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import schema_extra
from app.core.clock import as_utc, clock_drift_seconds, utc_now
from app.core.config import Settings, get_settings
from app.core.database import Base, get_db
from app.core.identity import source_identity_key
from app.main import app
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.scraping_job import ScrapingJob
from app.scrapers import CancelledByWatchdog, ScrapeResult, ScrapedProduct
from app.scrapers.authorized_source_scraper import AuthorizedSourceScraper
from app.scrapers.jumia_scraper import JumiaScraper
from app.scrapers.ultrapc_scraper import UltraPCScraper
from app.services import job_runtime, price_service, scraping_service, verification_service
from app.services.product_service import upsert_product


@pytest.fixture
def runtime_env(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    # Tables additives : présentes uniquement dans la base de test.
    schema_extra.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)

    settings = Settings(
        app_env="test",
        database_url="sqlite://",
        scraper_api_key="reliability-test-secret-1234",
        scheduler_enabled=False,
        scrape_enabled=False,
        rate_limit_enabled=False,
        scraper_job_timeout_sec=600.0,
        scraper_watchdog_interval_sec=0.05,
        scraper_heartbeat_stale_sec=120.0,
    )

    def override_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: settings
    import app.api.routes.scraping as scraping_routes
    import app.scheduler.jobs as scheduler_jobs
    import app.services.monitoring_state as monitoring_state

    for module in (
        scheduler_jobs,
        scraping_service,
        scraping_routes,
        monitoring_state,
    ):
        monkeypatch.setattr(module, "get_settings", lambda: settings, raising=False)
    monkeypatch.setattr(job_runtime, "_settings", lambda: settings)

    with TestClient(app) as client:
        yield client, Session, settings

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _product(model_ref="T-1", url="https://www.jumia.ma/test-one.html"):
    return ScrapedProduct(
        name="Produit Test",
        brand="Test",
        model_ref=model_ref,
        category="Électronique",
        price=100.0,
        currency="MAD",
        seller_name="Jumia Maroc",
        platform="Jumia",
        website_url="https://www.jumia.ma",
        source_url=url,
        availability="in_stock",
    )


class StaticScraper:
    """Scraper déterministe acceptant tous les kwargs du runtime."""

    def __init__(self, products=None, **_kwargs):
        self.products = products if products is not None else [_product()]

    def scrape(self, **_kwargs):
        return ScrapeResult(
            source="jumia", status="completed", products=list(self.products), pages_visited=1
        )


def test_global_timeout_requests_cooperative_cancellation(runtime_env, monkeypatch):
    _, Session, _ = runtime_env

    class BlockingScraper(StaticScraper):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.cancel_event = kwargs.get("cancel_event")

        def scrape(self, **_kwargs):
            if self.cancel_event:
                self.cancel_event.wait(5)
                self.cancel_event.set()
                raise CancelledByWatchdog("Timeout global")
            time.sleep(5)
            return ScrapeResult(source="jumia", status="completed")

    monkeypatch.setattr(scraping_service, "JumiaScraper", BlockingScraper)
    job_runtime.start_watchdog(lambda: Session())
    try:
        db = Session()
        try:
            job = scraping_service.run_scraping_job(
                db=db, source="jumia", deadline_sec=0.2
            )
            assert job.status == "interrupted"
            assert job.finished_at is not None
            assert job_runtime.get_job_runtime(job.id) is None
            assert not scraping_service.get_source_lock("jumia").locked()
        finally:
            db.close()
    finally:
        job_runtime.stop_watchdog()


def test_watchdog_does_not_interrupt_a_live_job(runtime_env):
    _, Session, _ = runtime_env
    db = Session()
    try:
        job = ScrapingJob(source="ultrapc", status="running", started_at=utc_now())
        db.add(job)
        db.commit()
        deadline = utc_now() + timedelta(minutes=10)
        job_runtime.register_job(job.id, "ultrapc", deadline)
        try:
            assert job_runtime.check_timeouts(lambda: Session()) == 0
            assert not job_runtime.cancel_requested(job.id)
            assert job_runtime.job_is_live_here(job.id)
            state = job_runtime.source_runtime_state("ultrapc")
            assert state["state"] == "RUNNING"
        finally:
            job_runtime.unregister_job(job.id)
    finally:
        db.close()


def test_recovery_distinguishes_live_thread_from_dead_process(runtime_env):
    _, Session, _ = runtime_env
    db = Session()
    try:
        live = ScrapingJob(source="jumia", status="running", started_at=utc_now())
        dead = ScrapingJob(
            source="ultrapc",
            status="running",
            started_at=utc_now() - timedelta(hours=2),
        )
        db.add_all([live, dead])
        db.commit()
        job_runtime.register_job(live.id, "jumia", utc_now() + timedelta(minutes=10))
        job_runtime._MEMORY[live.id]["thread_ident"] = threading.get_ident()
        job_runtime._write_registry(
            {
                str(live.id): dict(job_runtime.get_job_runtime(live.id)),
                str(dead.id): {
                    "job_id": dead.id,
                    "source": "ultrapc",
                    "owner_pid": 99999999,
                    "thread_ident": 0,
                    "started_at": (utc_now() - timedelta(hours=2)).isoformat(),
                    "heartbeat_at": (utc_now() - timedelta(hours=2)).isoformat(),
                    "deadline_at": (utc_now() - timedelta(hours=1)).isoformat(),
                    "cancel_requested_at": None,
                },
            }
        )
        try:
            assert job_runtime.recover_stale_running_jobs(
                db, is_source_locked=lambda _s: False
            ) == 1
            db.refresh(live)
            db.refresh(dead)
            assert live.status == "running"  # jamais INTERRUPTED pour un job vivant
            assert dead.status == "interrupted"  # processus mort : récupération sûre
        finally:
            job_runtime.unregister_job(live.id)
            job_runtime.unregister_job(dead.id)
    finally:
        db.close()


def test_unchanged_price_creates_persistent_verification_trace(runtime_env, monkeypatch):
    _, Session, _ = runtime_env
    monkeypatch.setattr(scraping_service, "JumiaScraper", StaticScraper)
    db = Session()
    try:
        first = scraping_service.run_scraping_job(db=db, source="jumia")
        second = scraping_service.run_scraping_job(db=db, source="jumia")
        assert first.status == "completed"
        assert second.status == "completed"
        traces = db.execute(
            select(
                schema_extra.verification_observations.c.comparison_result,
                schema_extra.verification_observations.c.price,
            ).order_by(schema_extra.verification_observations.c.id)
        ).all()
        assert [r[0] for r in traces] == ["changed", "unchanged"]
        assert all(float(r[1]) == 100.0 for r in traces)
        assert db.execute(select(func.count(PriceHistory.id))).scalar_one() == 1
        assert verification_service.latest_checked_at(db, "jumia") is not None
    finally:
        db.close()


def test_stable_identity_prevents_new_duplicate(runtime_env):
    _, Session, _ = runtime_env
    db = Session()
    try:
        first = upsert_product(
            db,
            name="Livre",
            brand="Éditeur",
            model_ref="AUTH-OLD-ID",
            category="Livres",
            source="authorized_catalog",
            source_url="https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
        )
        second = upsert_product(
            db,
            name="Livre",
            brand="Éditeur",
            model_ref="AUTH-BK-1000",
            category="Livres",
            source="authorized_catalog",
            source_url="https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
        )
        assert first.id == second.id
        assert db.execute(select(func.count(Product.id))).scalar_one() == 1
        assert source_identity_key(
            "authorized_catalog",
            "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
        )
    finally:
        db.close()


def test_concurrent_collection_refused(runtime_env, monkeypatch):
    _, Session, _ = runtime_env
    monkeypatch.setattr(scraping_service, "JumiaScraper", StaticScraper)
    lock = scraping_service.get_source_lock("jumia")
    assert lock.acquire(blocking=False)
    try:
        db = Session()
        try:
            with pytest.raises(RuntimeError, match="déjà en cours"):
                scraping_service.run_scraping_job(db=db, source="jumia")
        finally:
            db.close()
    finally:
        lock.release()


def test_page_rotation_urls_respect_each_source_pattern():
    jumia = JumiaScraper()
    ultrapc = UltraPCScraper()
    books = AuthorizedSourceScraper()
    assert "page=3" in jumia.page_url("https://www.jumia.ma/electronique/", 3)
    assert "page=2" in ultrapc.page_url("https://www.ultrapc.ma/12-pc-pro", 2)
    assert books.page_url("https://books.toscrape.com/catalogue/page-1.html", 4).endswith(
        "page-4.html"
    )


def test_dashboard_reports_observation_and_product_staleness(runtime_env):
    client, Session, _ = runtime_env
    db = Session()
    try:
        product = upsert_product(
            db,
            name="Ancien",
            brand="B",
            model_ref="OLD-1",
            category="C",
            source="jumia",
            source_url="https://www.jumia.ma/old.html",
        )
        seller = price_service.get_or_create_seller(
            db, "Jumia Maroc", "Jumia", "https://www.jumia.ma"
        )
        old = utc_now() - timedelta(days=3)
        db.add(
            PriceHistory(
                product_id=product.id,
                seller_id=seller.id,
                price=10,
                currency="MAD",
                verification_status="verified",
                collected_at=old,
                source="jumia",
            )
        )
        job = ScrapingJob(
            source="jumia",
            status="interrupted",
            started_at=old,
            finished_at=utc_now(),
            products_collected=0,
        )
        db.add(job)
        db.commit()
    finally:
        db.close()

    payload = client.get("/api/v1/dashboard/refresh-status").json()
    assert payload["stale_observations_count"] == 1
    assert payload["stale_products_count"] == 1
    assert payload["last_collection_at"] is not None
    assert payload["last_successful_collection_at"] is None
    assert payload["verification_persistence_enabled"] is True


def test_clock_helpers_are_timezone_aware():
    now = utc_now()
    assert now.tzinfo is not None
    naive = datetime(2026, 12, 14, 12, 0, 0)
    assert as_utc(naive).tzinfo == timezone.utc
    assert clock_drift_seconds(now, now + timedelta(seconds=42)) == 42.0
