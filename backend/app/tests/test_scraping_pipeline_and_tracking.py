from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from app.cleaning.clean_data import CANONICAL_PRODUCT_FIELDS, clean_scraped_products
from app.core.config import Settings
from app.core.security import is_scraper_auth_required, require_scraper_auth
from app.scrapers import (
    AmazonScraper,
    AuthorizedSourceScraper,
    BaseScraper,
    JumiaScraper,
    UltraPCScraper,
)
from app.services.scraping_service import export_scraped_results_to_json
from app.storage.csv_storage import (
    PRICE_HISTORY_FIELDS,
    load_price_history_csv,
    save_processed_csv,
    save_products_csv,
)
from app.storage.json_storage import (
    load_products_json,
    save_processed_json,
    save_products_json,
    save_raw_json,
)
from app.tracking.price_tracker import PriceTracker
from app.utils.validators import validate_price

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _read_fixture(filename: str) -> str:
    return (FIXTURES_DIR / filename).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Extraction des informations HTML (Fixtures clairement identifiées)
# ---------------------------------------------------------------------------


def test_html_extraction_from_jumia_fixture():
    html = _read_fixture("jumia_fixture.html")
    scraper = JumiaScraper()
    products, next_url, rev_counts = scraper.parse_catalog_html(html)

    # Le produit à prix négatif (-150 Dhs) et le lien de connexion /login/ sont rejetés
    assert len(products) == 2
    assert next_url == "/electronique/?page=2"
    assert rev_counts.get("JUM99001") == 42

    p1 = products[0]
    assert p1.platform == "Jumia"
    assert p1.model_ref == "JUM-JUM99001"
    assert p1.external_id == "JUM99001"
    assert p1.name == "Samsung Galaxy A55 5G 256Go"
    assert p1.brand == "Samsung"
    assert p1.price == 3890.00
    assert p1.old_price == 4290.00
    assert p1.discount == "-9%"
    assert p1.rating == 4.6
    assert p1.reviews_count == 42
    assert p1.currency == "MAD"
    assert p1.availability == "in_stock"
    assert p1.source_url == "https://www.jumia.ma/samsung-galaxy-a55-5g-fixture.html"
    assert "customer/account/login" not in (p1.source_url or "")

    p2 = products[1]
    assert p2.availability == "out_of_stock"
    assert p2.old_price is None
    assert p2.rating is None


def test_html_extraction_from_ultrapc_fixture():
    html = _read_fixture("ultrapc_fixture.html")
    scraper = UltraPCScraper()
    products, next_url = scraper.parse_catalog_html(html)

    assert len(products) == 2
    assert next_url == "https://www.ultrapc.ma/12-pc-pro?page=2"

    p1 = products[0]
    assert p1.platform == "UltraPC"
    assert p1.model_ref == "UPC-4512"
    assert p1.brand == "ASUS"
    assert p1.price == 8490.00
    assert p1.old_price == 9190.00
    assert p1.discount == "-700,00 MAD"
    assert p1.availability == "in_stock"
    assert p1.rating is None  # Jamais inventé

    p2 = products[1]
    assert p2.brand == "MSI"
    assert p2.price == 3690.00
    assert p2.availability == "out_of_stock"


def test_html_extraction_from_books_fixture():
    html = _read_fixture("books_fixture.html")
    scraper = AuthorizedSourceScraper()
    products, next_url = scraper.parse_books_html(html)

    assert len(products) == 2
    assert next_url == "https://books.toscrape.com/catalogue/page-2.html"

    assert products[0].name == "A Light in the Attic"
    assert products[0].price == 51.77
    assert products[0].currency == "GBP"
    assert products[0].rating == 3.0
    assert products[0].availability == "in_stock"
    assert products[0].old_price is None

    assert products[1].availability == "out_of_stock"
    assert products[1].rating == 1.0


def test_html_extraction_from_amazon_fixture_without_fake_fields():
    html = _read_fixture("amazon_fixture.html")
    scraper = AmazonScraper()
    products = scraper.parse_html(html)

    assert len(products) == 2
    p1 = products[0]
    assert p1.model_ref == "ASIN-B0CL5KNB9M"
    assert p1.external_id == "B0CL5KNB9M"
    assert p1.price == 99.99
    assert p1.old_price == 129.99
    assert p1.discount == "-23%"
    assert p1.rating == 4.7
    assert p1.reviews_count == 1245
    assert p1.currency == "EUR"

    p2 = products[1]
    assert p2.old_price is None
    assert p2.discount is None
    assert p2.rating == 4.8
    assert p2.reviews_count == 890


def test_empty_html_detection():
    assert BaseScraper.is_empty_html("") is True
    assert BaseScraper.is_empty_html("   <html><body></body></html>  ") is True
    assert BaseScraper.is_empty_html(_read_fixture("jumia_fixture.html")) is False


# ---------------------------------------------------------------------------
# 2. Extraction et validation des prix + nettoyage sans champs inventés
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw_val", "expected"),
    [
        ("3 890,00 Dhs", 3890.0),
        ("2,149.00 Dhs", 2149.0),
        ("1.299,99 €", 1299.99),
        ("£51.77", 51.77),
        ("1.299", 1299.0),
        (8490, 8490.0),
        ("-50.00 Dhs", None),
        ("0.00 MAD", None),
        (None, None),
        (True, None),
        (float("nan"), None),
        (float("inf"), None),
        ("Prix indisponible", None),
    ],
)
def test_price_extraction_and_validation(raw_val, expected):
    if isinstance(raw_val, str):
        assert BaseScraper.parse_price(raw_val) == expected
    assert validate_price(raw_val) == expected


def test_cleaning_preserves_nulls_and_deduplicates():
    jumia_items, _, _ = JumiaScraper().parse_catalog_html(_read_fixture("jumia_fixture.html"))
    # Ajouter un doublon volontaire et un dictionnaire invalide
    raw_inputs = [
        jumia_items[0],
        jumia_items[0],
        {"platform": "Jumia", "title": "Sans Prix", "current_price": None, "currency": "MAD"},
    ]
    cleaned_res = clean_scraped_products(raw_inputs)
    cleaned = cleaned_res["cleaned_products"]

    assert len(cleaned) == 1
    assert cleaned_res["quality_summary"]["duplicates_removed"] == 1
    assert cleaned_res["quality_summary"]["rejected_count"] == 1
    assert cleaned_res["quality_summary"]["quality_ok"] is True

    rec = cleaned[0]
    for field in CANONICAL_PRODUCT_FIELDS:
        assert field in rec
    # Champs absents du DOM Jumia doivent rester à None (null JSON), jamais inventés
    assert rec["description"] is None
    assert rec["asin"] == "JUM99001"


# ---------------------------------------------------------------------------
# 3. Sauvegarde JSON & Export CSV UTF-8 + Per-job JSON (sans fuite de secrets)
# ---------------------------------------------------------------------------


def test_json_and_csv_storage_utf8_and_non_overwriting(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SCRAPER_API_KEY", "super-secret-token-never-export")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret_pass@host/db")

    books_items, _ = AuthorizedSourceScraper().parse_books_html(_read_fixture("books_fixture.html"))
    cleaned_out = clean_scraped_products(books_items)
    cleaned = cleaned_out["cleaned_products"]

    fixed_dt = datetime(2026, 12, 19, 14, 30, 0, tzinfo=timezone.utc)
    raw_1 = save_raw_json("books", [p.to_export_dict() for p in books_items], raw_dir=tmp_path / "raw", scraped_at=fixed_dt)
    raw_2 = save_raw_json("books", [p.to_export_dict() for p in books_items], raw_dir=tmp_path / "raw", scraped_at=fixed_dt)
    assert raw_1 != raw_2
    assert raw_1.exists() and raw_2.exists()

    proc_json = save_processed_json(
        "books",
        cleaned,
        quality_summary=cleaned_out["quality_summary"],
        processed_dir=tmp_path / "processed",
        scraped_at=fixed_dt,
    )
    proc_csv = save_processed_csv(
        "books",
        cleaned,
        processed_dir=tmp_path / "processed",
        scraped_at=fixed_dt,
    )
    products_json = save_products_json(cleaned, tmp_path / "products.json")
    products_csv = save_products_csv(cleaned, tmp_path / "products.csv")

    loaded_json = load_products_json(products_json)
    assert len(loaded_json) == 2
    assert loaded_json[0]["currency"] == "GBP"
    assert loaded_json[0]["old_price"] is None

    with open(products_csv, "r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    assert set(CANONICAL_PRODUCT_FIELDS).issubset(rows[0].keys())
    assert proc_json.exists() and proc_csv.exists()

    # Vérifier aussi l'export par job data/scraped/{site}_{date}_{job_id}.json
    job_file_1 = export_scraped_results_to_json(
        job_id=123,
        source="Jumia",
        status="completed",
        products=books_items,
        errors=[],
        scraped_at=fixed_dt,
        output_dir=tmp_path / "scraped",
    )
    job_file_2 = export_scraped_results_to_json(
        job_id=123,
        source="Jumia",
        status="partial_success",
        products=books_items,
        errors=["Avertissement test"],
        scraped_at=fixed_dt,
        output_dir=tmp_path / "scraped",
    )
    assert job_file_1.name == "jumia_2026-12-19_job123.json"
    assert job_file_2.name == "jumia_2026-12-19_job123_1.json"
    raw_text = job_file_1.read_text(encoding="utf-8")
    assert "super-secret-token" not in raw_text
    assert "secret_pass" not in raw_text
    parsed_job = json.loads(raw_text)
    assert parsed_job["site"] == "jumia"
    assert parsed_job["products_count"] == 2
    assert parsed_job["products"][0]["name"] == "A Light in the Attic"


# ---------------------------------------------------------------------------
# 4. Mise à jour produit existant, détection changements & conservation historique
# ---------------------------------------------------------------------------


def test_price_tracker_updates_detects_changes_and_preserves_history(tmp_path: Path):
    tracker = PriceTracker(
        products_json_path=tmp_path / "products.json",
        products_csv_path=tmp_path / "products.csv",
        price_history_csv_path=tmp_path / "price_history.csv",
        log_file=tmp_path / "scraping_logs.log",
    )

    t1 = [
        {
            "platform": "Jumia",
            "product_id": "JUM-JUM99001",
            "asin": "JUM99001",
            "title": "Samsung Galaxy A55 5G 256Go",
            "brand": "Samsung",
            "category": "Smartphones",
            "description": None,
            "current_price": 3890.0,
            "old_price": 4290.0,
            "discount": "-9%",
            "currency": "MAD",
            "rating": 4.5,
            "reviews_count": 40,
            "seller": "Jumia Maroc",
            "availability": "in_stock",
            "image_url": "https://ma.jumia.is/01.jpg",
            "product_url": "https://www.jumia.ma/samsung-galaxy-a55-5g-fixture.html",
            "scraped_at": "2026-12-19T10:00:00+00:00",
        }
    ]

    res1 = tracker.track_and_update(t1, source_succeeded=True)
    assert res1["new_products"] == 1
    assert res1["catalog_total"] == 1
    assert res1["history_rows_appended"] == 1

    # Deuxième exécution : baisse de prix, changement de disponibilité et de note
    t2 = [
        {
            **t1[0],
            "current_price": 3590.0,
            "availability": "low_stock",
            "rating": 4.7,
            "scraped_at": "2026-12-20T10:00:00+00:00",
        }
    ]
    res2 = tracker.track_and_update(t2, source_succeeded=True)
    assert res2["new_products"] == 0
    assert res2["updated_products"] == 1
    assert res2["price_changes"] == 1
    assert res2["availability_changes"] == 1
    assert res2["rating_changes"] == 1
    assert res2["catalog_total"] == 1  # Aucun doublon dans le catalogue courant

    catalog_after = load_products_json(tmp_path / "products.json")
    assert len(catalog_after) == 1
    assert catalog_after[0]["current_price"] == 3590.0
    assert catalog_after[0]["availability"] == "low_stock"
    assert catalog_after[0]["rating"] == 4.7

    history_rows = load_price_history_csv(tmp_path / "price_history.csv")
    assert len(history_rows) == 2
    assert set(PRICE_HISTORY_FIELDS).issubset(history_rows[1].keys())
    assert float(history_rows[0]["price"]) == 3890.0
    assert float(history_rows[1]["price"]) == 3590.0
    assert float(history_rows[1]["price_delta"]) == -300.0
    assert "price_changed" in history_rows[1]["change_type"]

    # Troisième exécution en échec : les données antérieures doivent rester intactes
    res3 = tracker.track_and_update([], source_succeeded=False)
    assert res3["preserved_on_failure"] is True
    assert res3["catalog_total"] == 1
    assert len(load_products_json(tmp_path / "products.json")) == 1
    assert len(load_price_history_csv(tmp_path / "price_history.csv")) == 2


# ---------------------------------------------------------------------------
# 5. Gestion d'une page inaccessible, absence de fausses données & auth locale
# ---------------------------------------------------------------------------


def test_unreachable_and_blocked_pages_return_no_fake_data(monkeypatch):
    scraper = JumiaScraper(min_delay_sec=0.0, max_retries=0)
    monkeypatch.setattr(scraper, "is_allowed_by_robots", lambda _u: True)

    # HTTP 403 -> blocked_policy sans données inventées
    monkeypatch.setattr(
        scraper,
        "fetch_html",
        lambda _u: (_ for _ in ()).throw(PermissionError("Accès bloqué par la source (403)")),
    )
    scraper._last_http_status = 403
    res_403 = scraper.scrape(fetch_reviews=False)
    assert res_403.status == "blocked_policy"
    assert res_403.products == []

    # Timeout / RequestException -> source_unavailable sans données inventées
    monkeypatch.setattr(
        scraper,
        "fetch_html",
        lambda _u: (_ for _ in ()).throw(requests.Timeout("Timed out")),
    )
    scraper._last_http_status = None
    res_timeout = scraper.scrape(fetch_reviews=False)
    assert res_timeout.status == "source_unavailable"
    assert res_timeout.products == []

    # Amazon sans clés PA-API officielles -> blocked_policy et 0 produit fictif
    monkeypatch.delenv("AMAZON_PAAPI_ACCESS_KEY", raising=False)
    monkeypatch.delenv("AMAZON_PAAPI_SECRET_KEY", raising=False)
    res_amazon = AmazonScraper().scrape()
    assert res_amazon.status == "blocked_policy"
    assert res_amazon.products == []
    assert len(res_amazon.errors) >= 1


def test_local_development_mode_does_not_require_scraper_api_key():
    dummy_pg = "postgresql://user:pass@ep-test.neon.tech/neondb?sslmode=require"
    dev_settings = Settings(app_env="development", database_url=dummy_pg, scraper_api_key="")
    assert is_scraper_auth_required(dev_settings) is False
    assert require_scraper_auth(bearer=None, x_api_key=None, settings=dev_settings) == "local_development"

    test_settings = Settings(app_env="test", database_url="sqlite://", scraper_api_key="")
    assert is_scraper_auth_required(test_settings) is True
    with pytest.raises(Exception) as exc_info:
        require_scraper_auth(bearer=None, x_api_key=None, settings=test_settings)
    assert getattr(exc_info.value, "status_code", None) == 503

    keyed_settings = Settings(app_env="development", database_url=dummy_pg, scraper_api_key="my-key")
    assert is_scraper_auth_required(keyed_settings) is True
    assert (
        require_scraper_auth(
            bearer=SimpleNamespace(credentials="my-key"),
            x_api_key=None,
            settings=keyed_settings,
        )
        == "authorized"
    )
