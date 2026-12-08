from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import pytest
from playwright.sync_api import sync_playwright
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Permet l'import du package backend `app` depuis la racine du projet
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.database import Base  # noqa: E402
from app.models.category import Category  # noqa: E402
from app.models.price_history import PriceHistory  # noqa: E402
from app.models.product import Product  # noqa: E402
from app.models.review import Review  # noqa: E402
from app.models.seller import Seller  # noqa: E402

CHROME_EXEC = "/ms-playwright/chromium_headless_shell-1247/chrome-headless-shell-linux64/chrome-headless-shell"
E2E_BACKEND_PORT = 18001
E2E_FRONTEND_PORT = 13001
E2E_API_KEY = "e2e-test-secret-sdia-2026"


def _wait_http_ok(url: str, timeout_sec: float = 25.0) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status < 500:
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError(f"Service did not become ready at {url}")


def _seed_e2e_db(db_path: str) -> None:
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    cat_info = Category(name="Informatique", slug="informatique")
    cat_smart = Category(name="Smartphones", slug="smartphones")
    db.add_all([cat_info, cat_smart])

    s_amz = Seller(name="Amazon EU", platform="Amazon", website_url="https://amazon.fr")
    s_jum = Seller(name="Jumia Store", platform="Jumia", website_url="https://jumia.ma")
    db.add_all([s_amz, s_jum])
    db.commit()

    catalog = [
        ("Ultrabook Pro 14", "BrandA", "UB-PRO-14", "Informatique", cat_info.id),
        ("Laptop Air 13", "BrandB", "LA-AIR-13", "Informatique", cat_info.id),
        ("Workstation X1", "BrandC", "WS-X1", "Informatique", cat_info.id),
        ("Phone Flagship S", "BrandD", "PF-S24", "Smartphones", cat_smart.id),
        ("Phone Budget A", "BrandE", "PB-A15", "Smartphones", cat_smart.id),
    ]
    products = []
    for name, brand, ref, cat_name, cid in catalog:
        p = Product(
            name=name,
            brand=brand,
            model_ref=ref,
            category=cat_name,
            category_id=cid,
            source="jumia",
            source_url=f"https://www.jumia.ma/catalog/{ref.lower()}.html",
        )
        db.add(p)
        db.commit()
        db.refresh(p)
        products.append(p)

    now = datetime.now(timezone.utc)
    # 7 relevés sur Ultrabook Pro 14 (éligible prévision >= 6 points + anomalie pic tarifaire)
    series = [11500, 11700, 11850, 11900, 12000, 12100, 24900]
    for i, price in enumerate(series):
        db.add(
            PriceHistory(
                product_id=products[0].id,
                seller_id=s_amz.id,
                price=price,
                currency="MAD",
                availability="in_stock",
                source="jumia",
                source_url="https://www.jumia.ma/catalog/ub-pro-14.html",
                verification_status="verified",
                collected_at=now - timedelta(days=(len(series) - i) * 3),
            )
        )
    # Offre Jumia sur le même produit pour comparaison cross-plateforme
    db.add(
        PriceHistory(
            product_id=products[0].id,
            seller_id=s_jum.id,
            price=12400,
            currency="MAD",
            availability="in_stock",
            source="jumia",
            source_url="https://www.jumia.ma/catalog/ub-pro-14.html",
            verification_status="verified",
            collected_at=now - timedelta(days=1),
        )
    )
    for idx, price in enumerate([8900, 16500, 9800, 2300], start=1):
        db.add(
            PriceHistory(
                product_id=products[idx].id,
                seller_id=s_jum.id if idx % 2 else s_amz.id,
                price=price,
                currency="MAD",
                availability="in_stock",
                source="jumia",
                source_url=f"https://www.jumia.ma/catalog/{products[idx].model_ref.lower()}.html",
                verification_status="verified",
                collected_at=now - timedelta(days=idx),
            )
        )

    reviews = [
        (5, "Excellent ordinateur très rapide et silencieux", s_amz.id),
        (5, "Super autonomie et écran magnifique", s_amz.id),
        (5, "Livraison rapide et produit conforme", s_jum.id),
        (4, "Bon ordinateur portable fiable au quotidien", s_amz.id),
        (4, "Très bon rapport qualité prix", s_jum.id),
        (4, "Satisfait des performances générales", s_amz.id),
        (3, "Produit correct mais un peu cher", s_jum.id),
        (3, "Moyen sur la chauffe en charge", s_amz.id),
        (3, "Correct sans plus pour le tarif", s_jum.id),
        (2, "Déçu par la qualité du clavier", s_jum.id),
        (2, "Batterie faible après quelques jours", s_amz.id),
        (1, "Mauvais produit reçu endommagé", s_jum.id),
        (1, "Service client lent et décevant", s_jum.id),
        (5, "Great laptop fast and reliable", s_amz.id),
        (1, "Terrible quality broken on arrival", s_jum.id),
    ]
    for i, (rating, text, sid) in enumerate(reviews):
        prod = products[i % len(products)]
        db.add(
            Review(
                product_id=prod.id,
                seller_id=sid,
                rating=rating,
                review_text=text,
                source="jumia",
                source_url=f"https://www.jumia.ma/catalog/reviews/{prod.model_ref.lower()}/",
                verification_status="verified",
                review_date=now - timedelta(days=i),
            )
        )
    db.commit()
    db.close()
    engine.dispose()


@pytest.fixture(scope="module")
def live_e2e_servers(tmp_path_factory):
    if not os.path.exists(CHROME_EXEC):
        pytest.skip("Chromium headless shell introuvable pour exécuter les tests Playwright.")

    tmp_dir = tmp_path_factory.mktemp("e2e_env")
    db_path = str(tmp_dir / "e2e_test.db")
    _seed_e2e_db(db_path)

    artifacts_dir = tmp_dir / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    backend_env = os.environ.copy()
    backend_env.update(
        {
            "APP_ENV": "development",
            "DATABASE_URL": f"sqlite:///{db_path}",
            "SCRAPER_API_KEY": E2E_API_KEY,
            "SCHEDULER_ENABLED": "false",
            "ML_ARTIFACTS_DIR": str(artifacts_dir),
            "ALLOWED_ORIGINS": f"http://127.0.0.1:{E2E_FRONTEND_PORT},http://localhost:{E2E_FRONTEND_PORT}",
            "PYTHONPATH": BACKEND_DIR,
        }
    )

    uvicorn_bin = os.path.join(BACKEND_DIR, ".venv", "bin", "uvicorn")
    backend_proc = subprocess.Popen(
        [uvicorn_bin, "app.main:app", "--host", "127.0.0.1", "--port", str(E2E_BACKEND_PORT)],
        cwd=BACKEND_DIR,
        env=backend_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )

    frontend_env = os.environ.copy()
    frontend_env.update(
        {
            "VITE_API_PROXY_TARGET": f"http://127.0.0.1:{E2E_BACKEND_PORT}",
            "DISABLE_HMR": "true",
        }
    )
    vite_bin = os.path.join(ROOT_DIR, "node_modules", ".bin", "vite")
    frontend_proc = subprocess.Popen(
        [vite_bin, "--port", str(E2E_FRONTEND_PORT), "--host", "127.0.0.1", "--bypass-lock"],
        cwd=ROOT_DIR,
        env=frontend_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )

    try:
        _wait_http_ok(f"http://127.0.0.1:{E2E_BACKEND_PORT}/api/v1/health", timeout_sec=25.0)
        _wait_http_ok(f"http://127.0.0.1:{E2E_FRONTEND_PORT}/", timeout_sec=25.0)

        # Entraîner les modèles ML via l'API authentifiée pour les scénarios LIVE
        req = urllib.request.Request(
            f"http://127.0.0.1:{E2E_BACKEND_PORT}/api/v1/ml/train",
            method="POST",
            headers={"Authorization": f"Bearer {E2E_API_KEY}"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            assert resp.status == 200

        yield f"http://127.0.0.1:{E2E_FRONTEND_PORT}", f"http://127.0.0.1:{E2E_BACKEND_PORT}", backend_proc
    finally:
        for proc in (frontend_proc, backend_proc):
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()


def test_full_end_to_end_user_journeys(live_e2e_servers, tmp_path):
    frontend_url, _, backend_proc = live_e2e_servers
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME_EXEC, headless=True)
        context = browser.new_context(accept_downloads=True, viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        # 1. Ouverture de l'application (Mode LIVE uniquement, aucun mode DEMO)
        page.goto(frontend_url, wait_until="networkidle")
        assert page.locator("h2", has_text="Vue d’ensemble").is_visible()
        assert page.get_by_text("LIVE").first.is_visible()
        assert page.get_by_role("button", name="DEMO", exact=True).count() == 0

        # 2. Navigation entre les 12 pages
        nav_labels = [
            ("Overview", "Vue d’ensemble"),
            ("Products", "Product Intelligence"),
            ("Price Comparison", "Comparaison des Prix"),
            ("Competitors", "Analyse Concurrentielle"),
            ("Market Intelligence", "Tendances du Marché"),
            ("Customer Reviews", "Avis Clients"),
            ("Sentiment Analysis", "Analyse des Sentiments"),
            ("AI Insights", "AI Insights & Modèles ML"),
            ("Price Monitoring", "Suivi & Alertes Prix"),
            ("Data Sources", "Sources de Données"),
            ("Reports", "Rapports & Export"),
            ("Settings", "Paramètres Plateforme"),
        ]
        for nav_btn, expected_title in nav_labels:
            page.locator("aside nav button", has_text=nav_btn).first.click()
            page.locator("main h2", has_text=expected_title).wait_for(state="visible", timeout=5000)

        # 3 & 4. Connexion au backend et statut API dans Paramètres
        page.get_by_role("button", name="Tester connexion (/health)").click()
        page.get_by_text("OK · DB: sqlite").wait_for(state="visible", timeout=5000)

        # 5. Paramètres : changement thème (Sombre -> Clair) et langue (Français -> English -> Français)
        page.get_by_role("button", name="Clair").click()
        assert "dark" not in (page.locator("html").get_attribute("class") or "")
        page.get_by_role("button", name="Sombre").click()
        assert "dark" in (page.locator("html").get_attribute("class") or "")

        page.get_by_role("tab", name="English").click()
        page.locator("main h2", has_text="Platform Settings").wait_for(state="visible", timeout=5000)
        page.get_by_role("tab", name="Français").click()
        page.locator("main h2", has_text="Paramètres Plateforme").wait_for(state="visible", timeout=5000)

        # 6. Export CSV / JSON LIVE
        page.locator("aside nav button", has_text="Reports").first.click()
        page.get_by_role("button", name="CSV").first.wait_for(state="visible", timeout=5000)
        with page.expect_download() as dl_csv:
            page.get_by_role("button", name="CSV").first.click()
        assert dl_csv.value.suggested_filename == "catalogue_produits_live.csv"

        with page.expect_download() as dl_json:
            page.get_by_role("button", name="JSON").first.click()
        assert dl_json.value.suggested_filename == "catalogue_produits_live.json"

        # 7. Chargement des produits LIVE
        page.locator("aside nav button", has_text="Products").first.click()
        page.get_by_text("Ultrabook Pro 14").first.wait_for(state="visible", timeout=8000)

        # 8. Comparaison des prix LIVE
        page.locator("aside nav button", has_text="Price Comparison").first.click()
        page.get_by_text("UB-PRO-14").first.wait_for(state="visible", timeout=8000)

        # 9. Avis clients et Analyse des sentiments LIVE
        page.locator("aside nav button", has_text="Customer Reviews").first.click()
        page.get_by_text("Excellent ordinateur très rapide").first.wait_for(state="visible", timeout=8000)

        page.locator("aside nav button", has_text="Sentiment Analysis").first.click()
        page.get_by_text("Modèle prêt · TF-IDF + Logistic Regression").wait_for(state="visible", timeout=8000)
        page.get_by_text("Accuracy").wait_for(state="visible", timeout=5000)

        # 10. Accès à AI Insights LIVE
        page.locator("aside nav button", has_text="AI Insights").first.click()
        page.get_by_text("Segmentation Produits (K-Means)").wait_for(state="visible", timeout=8000)
        page.get_by_text("Modèle prêt").first.wait_for(state="visible", timeout=8000)

        assert console_errors == []
        assert page_errors == []

        # 11. Affichage explicite d'erreur lorsque l'API est indisponible (aucun fallback DEMO)
        backend_proc.send_signal(signal.SIGTERM)
        backend_proc.wait(timeout=5)
        page.locator("aside nav button", has_text="Products").first.click()
        page.get_by_text("Erreur de chargement").wait_for(state="visible", timeout=12000)

        assert page_errors == []
        browser.close()
