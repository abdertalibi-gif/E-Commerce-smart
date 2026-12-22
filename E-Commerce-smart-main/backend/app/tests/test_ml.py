from datetime import datetime, timedelta, timezone
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.database import Base, get_db
from app.main import app
from app.models.category import Category
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review
from app.models.seller import Seller
from app.ml.analysis.data_quality import assess_data_quality
from app.ml.analysis.eda import run_eda_analysis
from app.ml.anomaly.price_anomaly import detect_price_anomalies
from app.ml.clustering.product_clustering import train_product_clustering
from app.ml.forecasting.price_forecasting import forecast_product_price
from app.ml.preprocessing.data_cleaning import (
    clean_prices_dataframe,
    clean_products_dataframe,
    clean_reviews_dataframe,
)
from app.ml.preprocessing.feature_engineering import build_product_feature_matrix
from app.ml.preprocessing.text_preprocessing import clean_text, detect_language_simple
from app.ml.recommendations.price_recommendations import generate_price_recommendations
from app.ml.sentiment.sentiment_model import predict_sentiment
from app.ml.sentiment.sentiment_training import train_sentiment_model


@pytest.fixture()
def ml_env(tmp_path, monkeypatch):
    # Isoler les artefacts ML dans tmp_path pour ne jamais polluer backend/app/ml/artifacts/
    model_file = str(tmp_path / "sentiment_model.joblib")
    vec_file = str(tmp_path / "tfidf_vectorizer.joblib")
    km_file = str(tmp_path / "kmeans_model.joblib")
    sc_file = str(tmp_path / "kmeans_scaler.joblib")

    import app.ml.sentiment.sentiment_model as sm_mod
    import app.ml.sentiment.sentiment_training as st_mod
    import app.ml.clustering.product_clustering as cl_mod
    import app.api.routes.ml as ml_route

    monkeypatch.setattr(sm_mod, "MODEL_PATH", model_file)
    monkeypatch.setattr(sm_mod, "VECTORIZER_PATH", vec_file)
    monkeypatch.setattr(st_mod, "MODEL_PATH", model_file)
    monkeypatch.setattr(st_mod, "VECTORIZER_PATH", vec_file)
    monkeypatch.setattr(cl_mod, "CLUSTERING_MODEL_PATH", km_file)
    monkeypatch.setattr(cl_mod, "SCALER_PATH", sc_file)
    monkeypatch.setattr(ml_route, "SENTIMENT_MODEL_PATH", model_file)
    monkeypatch.setattr(ml_route, "SENTIMENT_VECTORIZER_PATH", vec_file)
    monkeypatch.setattr(ml_route, "CLUSTERING_MODEL_PATH", km_file)
    monkeypatch.setattr(ml_route, "SCALER_PATH", sc_file)
    monkeypatch.setattr(
        ml_route,
        "sentiment_artifacts_exist",
        lambda: sm_mod.artifacts_exist(model_path=model_file, vectorizer_path=vec_file),
    )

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
        scraper_api_key="test-ml-secret-key",
        scheduler_enabled=False,
    )
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    with TestClient(app) as client:
        yield client, TestingSessionLocal, tmp_path

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def _seed_sufficient_dataset(db):
    cat1 = Category(name="Informatique", slug="informatique")
    cat2 = Category(name="Audio", slug="audio")
    db.add_all([cat1, cat2])
    s1 = Seller(name="Amazon EU", platform="Amazon", website_url="https://amazon.fr")
    s2 = Seller(name="Jumia Store", platform="Jumia", website_url="https://jumia.ma")
    db.add_all([s1, s2])
    db.commit()

    products = [
        Product(name="Ultrabook Pro 14", brand="BrandX", model_ref="UB-14", category="Informatique"),
        Product(name="Laptop Bureau 15", brand="BrandX", model_ref="LB-15", category="Informatique"),
        Product(name="Station Travail 16", brand="BrandY", model_ref="ST-16", category="Informatique"),
        Product(name="PC Portable Étudiant", brand="BrandZ", model_ref="PE-13", category="Informatique"),
        Product(name="Écouteurs Sans Fil", brand="AudioCo", model_ref="AU-01", category="Audio"),
    ]
    db.add_all(products)
    db.commit()

    base_t = datetime(2026, 10, 1, tzinfo=timezone.utc)
    # 7 points chronologiques pour produit 1 (avec 1 pic anormal manifeste)
    p1_prices = [11000.0, 11100.0, 11200.0, 11300.0, 11400.0, 11500.0, 22000.0]
    for i, pr in enumerate(p1_prices):
        db.add(
            PriceHistory(
                product_id=products[0].id,
                seller_id=s1.id,
                price=pr,
                currency="MAD",
                availability="in_stock",
                collected_at=base_t + timedelta(days=i * 5),
            )
        )

    # Prix comparables pour produits Informatique (plusieurs vendeurs / mêmes catégorie & devise)
    db.add_all(
        [
            PriceHistory(product_id=products[1].id, seller_id=s1.id, price=6200.0, currency="MAD", availability="in_stock", collected_at=base_t),
            PriceHistory(product_id=products[1].id, seller_id=s2.id, price=6400.0, currency="MAD", availability="in_stock", collected_at=base_t + timedelta(days=1)),
            PriceHistory(product_id=products[2].id, seller_id=s1.id, price=14500.0, currency="MAD", availability="in_stock", collected_at=base_t),
            PriceHistory(product_id=products[3].id, seller_id=s2.id, price=3900.0, currency="MAD", availability="in_stock", collected_at=base_t),
            # Produit Audio à 250 MAD (ne doit PAS être jugé anormal simplement parce qu'il est moins cher que les PC)
            PriceHistory(product_id=products[4].id, seller_id=s2.id, price=250.0, currency="MAD", availability="in_stock", collected_at=base_t),
        ]
    )

    # 15 avis réels multi-classes (FR/EN) pour entraînement + évaluation stratifiée
    review_samples = [
        (5, "Excellent ordinateur portable rapide et silencieux, très satisfait."),
        (5, "Superbe qualité d'écran et autonomie impressionnante, je recommande."),
        (5, "Great laptop, fast shipping and very reliable performance."),
        (5, "Parfait pour le travail universitaire, livraison rapide."),
        (4, "Bon produit conforme à la description, bon rapport qualité prix."),
        (4, "Satisfait de mon achat, bonne finition générale."),
        (3, "Produit correct sans plus, autonomie moyenne."),
        (3, "Acceptable pour un usage basique mais ventilateur audible."),
        (3, "Average quality, packaging was okay and delivery standard."),
        (1, "Très déçu, batterie défectueuse après une semaine."),
        (1, "Mauvaise qualité, écran qui scintille et service client lent."),
        (2, "Panne au démarrage, produit inutilisable et retour compliqué."),
        (1, "Terrible experience, broken charger out of the box."),
        (2, "Trop cher pour la qualité réelle, plastique fragile."),
        (5, "Livraison impeccable et ordinateur très performant."),
    ]
    for idx, (rating, txt) in enumerate(review_samples):
        db.add(
            Review(
                product_id=products[idx % 4].id,
                seller_id=s1.id if idx % 2 == 0 else s2.id,
                rating=rating,
                review_text=txt,
                review_date=base_t + timedelta(days=idx),
            )
        )
    db.commit()
    return products


def test_data_cleaning_and_feature_engineering(ml_env):
    _, TestingSessionLocal, _ = ml_env
    df_prod = pd.DataFrame(
        [
            {"name": "A", "model_ref": "M1"},
            {"name": "", "model_ref": "M2"},
            {"name": "A dup", "model_ref": "M1"},
        ]
    )
    cleaned_p, p_stats = clean_products_dataframe(df_prod)
    assert len(cleaned_p) == 1
    assert p_stats["missing_names"] == 1
    assert p_stats["duplicate_model_refs"] == 1

    df_pr = pd.DataFrame(
        [
            {"price": 100.0, "currency": "mad"},
            {"price": -5.0, "currency": "MAD"},
            {"price": None, "currency": "EUR"},
        ]
    )
    cleaned_pr, pr_stats = clean_prices_dataframe(df_pr)
    assert len(cleaned_pr) == 1
    assert cleaned_pr.iloc[0]["currency"] == "MAD"
    assert pr_stats["invalid_prices"] == 2

    df_rev = pd.DataFrame(
        [
            {"product_id": 1, "rating": 5, "review_text": "Bon"},
            {"product_id": 1, "rating": 5, "review_text": "Bon"},
            {"product_id": 1, "rating": 7, "review_text": "Invalide"},
            {"product_id": 1, "rating": 4, "review_text": "   "},
        ]
    )
    cleaned_r, r_stats = clean_reviews_dataframe(df_rev)
    assert len(cleaned_r) == 1
    assert r_stats["duplicate_reviews"] == 1
    assert r_stats["invalid_ratings"] == 1
    assert r_stats["empty_texts"] == 1


def test_text_preprocessing_multilingual():
    assert clean_text("  <b>Hello</b>   https://example.com World! ") == "Hello World!"
    assert detect_language_simple("C'est un très bon produit avec livraison rapide.") == "fr"
    assert detect_language_simple("This product is great for the price.") == "en"
    assert detect_language_simple("منتج ممتاز وجودة رائعة") == "ar"
    assert detect_language_simple("had lproduit mzyan bzaf walakin ghali") == "darija"


def test_insufficient_data_guards_when_empty(ml_env):
    _, TestingSessionLocal, _ = ml_env
    db = TestingSessionLocal()
    assert train_sentiment_model(db)["status"] == "insufficient_data"
    assert train_product_clustering(db)["status"] == "insufficient_data"
    assert detect_price_anomalies(db)["status"] == "insufficient_data"
    assert generate_price_recommendations(db)["status"] == "insufficient_data"

    # Sans artefacts entraînés, predict_sentiment refuse de simuler une prédiction
    pred = predict_sentiment("Super produit !")
    assert pred["status"] == "model_not_trained"
    assert pred["sentiment"] is None
    db.close()


def test_eda_currency_isolation_and_charts(ml_env):
    _, TestingSessionLocal, tmp_path = ml_env
    db = TestingSessionLocal()
    _seed_sufficient_dataset(db)

    # Ajouter un prix en EUR pour vérifier l'isolation stricte des devises
    prod = db.query(Product).first()
    seller = db.query(Seller).first()
    db.add(PriceHistory(product_id=prod.id, seller_id=seller.id, price=1100.0, currency="EUR", availability="in_stock"))
    db.commit()

    eda = run_eda_analysis(db, generate_charts=True, charts_dir=str(tmp_path / "eda_charts"))
    assert "MAD" in eda["price_by_currency"]
    assert "EUR" in eda["price_by_currency"]
    assert eda["data_quality"]["multi_currency_detected"] is True
    assert len(eda["generated_charts"]) == 1

    df_feat, meta = build_product_feature_matrix(db, target_currency="MAD")
    assert len(df_feat) == 5
    assert meta["currency"] == "MAD"
    db.close()


def test_sentiment_training_evaluation_and_inference(ml_env):
    _, TestingSessionLocal, tmp_path = ml_env
    db = TestingSessionLocal()
    _seed_sufficient_dataset(db)

    m_path = str(tmp_path / "sentiment_model.joblib")
    v_path = str(tmp_path / "tfidf_vectorizer.joblib")

    res = train_sentiment_model(db, model_path=m_path, vectorizer_path=v_path)
    assert res["status"] == "success"
    metrics = res["metrics"]
    assert "accuracy" in metrics
    assert "precision_macro" in metrics
    assert "recall_macro" in metrics
    assert "f1_macro" in metrics
    assert "confusion_matrix" in metrics
    assert metrics["train_samples"] + metrics["test_samples"] == 15

    pred = predict_sentiment("Produit très performant et livraison rapide", model_path=m_path, vectorizer_path=v_path)
    assert pred["status"] == "success"
    assert pred["sentiment"] in {"positive", "neutral", "negative"}
    assert 0.0 <= pred["confidence"] <= 1.0
    db.close()


def test_clustering_silhouette_k_selection(ml_env):
    _, TestingSessionLocal, tmp_path = ml_env
    db = TestingSessionLocal()
    _seed_sufficient_dataset(db)

    res = train_product_clustering(
        db,
        model_path=str(tmp_path / "kmeans_model.joblib"),
        scaler_path=str(tmp_path / "kmeans_scaler.joblib"),
    )
    assert res["status"] == "success"
    m = res["metrics"]
    assert m["selection_method"] == "silhouette_score_search"
    assert m["n_clusters"] >= 2
    assert -1.0 <= m["silhouette_score"] <= 1.0
    assert m["usable_products"] == 5
    db.close()


def test_anomaly_detection_comparable_groups_only(ml_env):
    _, TestingSessionLocal, _ = ml_env
    db = TestingSessionLocal()
    products = _seed_sufficient_dataset(db)

    res = detect_price_anomalies(db)
    assert res["status"] == "success"
    assert res["anomalies_detected"] >= 1

    # Le produit Audio (250 MAD) ne doit PAS être signalé comme anomalie face aux PC
    from app.models.ml_models import PriceAnomalyRecord

    flagged_ids = {a.product_id for a in db.query(PriceAnomalyRecord).all()}
    assert products[4].id not in flagged_ids
    assert products[0].id in flagged_ids
    db.close()


def test_forecasting_temporal_split_and_insufficient_data(ml_env):
    _, TestingSessionLocal, _ = ml_env
    db = TestingSessionLocal()
    products = _seed_sufficient_dataset(db)

    # Produit 0 a 7 points -> prévision valide + comparaison baseline naïve
    ok_res = forecast_product_price(db, products[0].id)
    assert ok_res["status"] == "success"
    assert ok_res["train_size"] >= 4
    assert ok_res["test_size"] >= 2
    assert "mae" in ok_res["metrics"]
    assert "baseline_naive_mae" in ok_res["metrics"]
    assert len(ok_res["forecasts"]) == 3

    # Produit 1 n'a que 2 points -> DOIT retourner insufficient_data
    insuff_res = forecast_product_price(db, products[1].id)
    assert insuff_res["status"] == "insufficient_data"
    db.close()


def test_recommendations_comparable_peers_and_insufficient_guard(ml_env):
    _, TestingSessionLocal, _ = ml_env
    db = TestingSessionLocal()
    products = _seed_sufficient_dataset(db)

    res = generate_price_recommendations(db)
    assert res["status"] == "success"
    # Produit Audio n'a qu'1 seule offre dans sa catégorie -> doit être ignoré (skipped)
    assert res["skipped_insufficient_peers"] >= 1
    assert res["recommendations_generated"] == 4

    from app.models.ml_models import PriceRecommendationRecord

    rec_audio = db.query(PriceRecommendationRecord).filter(PriceRecommendationRecord.product_id == products[4].id).first()
    assert rec_audio is None
    db.close()


def test_ml_api_endpoints_auth_and_lifecycle(ml_env):
    client, TestingSessionLocal, _ = ml_env
    db = TestingSessionLocal()
    products = _seed_sufficient_dataset(db)
    product_ids = [p.id for p in products]
    db.close()

    # 1. Avant entraînement -> statut not_trained
    status_before = client.get("/api/v1/ml/status")
    assert status_before.status_code == 200
    assert status_before.json()["models"]["sentiment"]["state"] == "not_trained"

    # 2. Sécurité sur POST /ml/train (sans clé -> 401)
    unauth = client.post("/api/v1/ml/train")
    assert unauth.status_code == 401

    # 3. Entraînement authentifié
    train_resp = client.post(
        "/api/v1/ml/train",
        headers={"Authorization": "Bearer test-ml-secret-key"},
    )
    assert train_resp.status_code == 200
    assert train_resp.json()["status"] == "success"

    # 4. Vérifier tous les endpoints GET/POST après entraînement
    assert client.get("/api/v1/ml/data-quality").status_code == 200
    assert client.get("/api/v1/ml/overview").status_code == 200

    sent_ov = client.get("/api/v1/ml/sentiment/overview")
    assert sent_ov.status_code == 200
    assert sent_ov.json()["model_status"] == "ready"
    assert sent_ov.json()["evaluation_metrics"]["accuracy"] is not None

    sent_prod = client.get(f"/api/v1/ml/sentiment/product/{product_ids[0]}")
    assert sent_prod.status_code == 200

    pred_resp = client.post("/api/v1/ml/sentiment/predict", json={"text": "Excellent ordinateur rapide"})
    assert pred_resp.status_code == 200
    assert pred_resp.json()["status"] == "success"

    clust = client.get("/api/v1/ml/clustering")
    assert clust.status_code == 200
    assert clust.json()["model_status"] == "ready"

    anom = client.get("/api/v1/ml/anomalies")
    assert anom.status_code == 200
    assert anom.json()["model_status"] == "ready"
    assert anom.json()["total_anomalies"] >= 1

    fc_ok = client.get(f"/api/v1/ml/forecast/{product_ids[0]}")
    assert fc_ok.status_code == 200
    assert fc_ok.json()["status"] == "success"

    fc_short = client.get(f"/api/v1/ml/forecast/{product_ids[1]}")
    assert fc_short.status_code == 200
    assert fc_short.json()["status"] == "insufficient_data"

    rec_ok = client.get(f"/api/v1/ml/recommendations/{product_ids[0]}")
    assert rec_ok.status_code == 200
    assert rec_ok.json()["status"] == "ready"

    rec_audio = client.get(f"/api/v1/ml/recommendations/{product_ids[4]}")
    assert rec_audio.status_code == 200
    assert rec_audio.json()["status"] == "insufficient_data"


def test_unverified_records_excluded_from_ml_pipelines(ml_env):
    _, TestingSessionLocal, _ = ml_env
    db = TestingSessionLocal()
    cat = Category(name="Tests", slug="tests")
    seller = Seller(name="Source Test", platform="Jumia", website_url="https://jumia.ma")
    db.add_all([cat, seller])
    db.commit()

    prod = Product(name="Produit Test ML", brand="Test", model_ref="UNVERIF-1", category="Tests")
    db.add(prod)
    db.commit()

    base_t = datetime(2026, 10, 1, tzinfo=timezone.utc)
    # 7 prix non vérifiés + 14 avis non vérifiés ne doivent PAS déclencher readiness/forecasting/sentiment
    for i in range(7):
        db.add(
            PriceHistory(
                product_id=prod.id,
                seller_id=seller.id,
                price=500.0 + i * 10,
                currency="MAD",
                verification_status="unverified",
                collected_at=base_t + timedelta(days=i),
            )
        )
    for i in range(14):
        db.add(
            Review(
                product_id=prod.id,
                seller_id=seller.id,
                rating=5 if i % 2 == 0 else 1,
                review_text=f"Avis non vérifié numéro {i}",
                verification_status="unverified",
                review_date=base_t + timedelta(days=i),
            )
        )
    db.commit()

    dq = assess_data_quality(db)
    assert dq["counts"]["price_records"] == 0
    assert dq["counts"]["reviews"] == 0
    assert dq["counts"]["unverified_prices"] == 7
    assert dq["counts"]["unverified_reviews"] == 14
    assert dq["readiness"]["forecasting"] is False
    assert dq["readiness"]["sentiment_training"] is False

    assert forecast_product_price(db, prod.id)["status"] == "insufficient_data"
    assert train_sentiment_model(db)["status"] == "insufficient_data"
    db.close()

