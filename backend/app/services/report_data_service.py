from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ml_models import (
    ModelTrainingRun,
    PriceAnomalyRecord,
    PriceForecastRecord,
    PriceRecommendationRecord,
    ProductClusteringResult,
    SentimentAnalysisResult,
)
from app.core.categories import normalize_category
from app.core.urls import sanitize_public_url
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review
from app.models.scraping_job import ScrapingJob
from app.models.seller import Seller
from app.schemas.schemas import ReportFilterRequest, ReportPreviewOut


def _normalize_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def resolve_date_bounds(
    period: Optional[str],
    custom_start: Optional[datetime],
    custom_end: Optional[datetime],
) -> tuple[Optional[datetime], Optional[datetime], str]:
    now = datetime.now(timezone.utc)
    if custom_start or custom_end:
        start = _normalize_utc(custom_start) if custom_start else (now - timedelta(days=365))
        end = _normalize_utc(custom_end) if custom_end else now
        return start, end, f"{start.strftime('%d/%m/%Y')} au {end.strftime('%d/%m/%Y')}"
    p = (period or "all").lower().strip()
    if p == "7d":
        return now - timedelta(days=7), now, "7 derniers jours"
    if p == "30d":
        return now - timedelta(days=30), now, "30 derniers jours"
    if p == "90d":
        return now - timedelta(days=90), now, "90 derniers jours"
    if p == "12m":
        return now - timedelta(days=365), now, "12 derniers mois"
    return None, None, "Toute la période disponible (Historique complet)"


def fetch_report_data(db: Session, filters: ReportFilterRequest) -> Dict[str, Any]:
    start_dt, end_dt, period_label = resolve_date_bounds(
        filters.period, filters.start_date, filters.end_date
    )

    # 1. Requête Produits
    p_query = select(Product)
    if filters.category and filters.category != "all":
        p_query = p_query.where(Product.category == filters.category)
    if filters.source and filters.source != "all":
        pattern = f"%{filters.source.strip()}%"
        p_query = p_query.where(Product.source.ilike(pattern) | Product.source_url.ilike(pattern))
    products = db.execute(p_query.order_by(Product.id.asc())).scalars().all()
    product_ids = [p.id for p in products]

    # 2. Vendeurs
    sellers = db.execute(select(Seller).order_by(Seller.id.asc())).scalars().all()
    seller_map = {s.id: s for s in sellers}

    # 3. Relevés de Prix
    pr_query = (
        select(PriceHistory)
        .where(PriceHistory.verification_status == "verified")
        .order_by(PriceHistory.collected_at.desc(), PriceHistory.id.desc())
    )
    if product_ids:
        pr_query = pr_query.where(PriceHistory.product_id.in_(product_ids))
    if start_dt:
        pr_query = pr_query.where(PriceHistory.collected_at >= start_dt)
    if end_dt:
        pr_query = pr_query.where(PriceHistory.collected_at <= end_dt)
    if filters.source and filters.source != "all":
        pattern = f"%{filters.source.strip()}%"
        pr_query = pr_query.where(PriceHistory.source.ilike(pattern) | PriceHistory.source_url.ilike(pattern))

    prices = db.execute(pr_query).scalars().all() if product_ids else []

    # Mapper le prix le plus récent par produit ET par (produit, vendeur, devise) pour les statistiques
    latest_price_by_product: Dict[int, PriceHistory] = {}
    latest_offer_by_pair: Dict[tuple[int, int, str], PriceHistory] = {}
    for pr in prices:
        if pr.product_id not in latest_price_by_product:
            latest_price_by_product[pr.product_id] = pr
        curr_code = (pr.currency or "").strip().upper()
        if curr_code:
            pair_key = (pr.product_id, pr.seller_id, curr_code)
            if pair_key not in latest_offer_by_pair:
                latest_offer_by_pair[pair_key] = pr

    # 4. Avis Clients Authentiques
    rev_query = (
        select(Review)
        .where(Review.verification_status == "verified")
        .order_by(Review.collected_at.desc(), Review.id.desc())
    )
    if product_ids:
        rev_query = rev_query.where(Review.product_id.in_(product_ids))
    if start_dt:
        rev_query = rev_query.where(Review.collected_at >= start_dt)
    if end_dt:
        rev_query = rev_query.where(Review.collected_at <= end_dt)
    if filters.source and filters.source != "all":
        pattern = f"%{filters.source.strip()}%"
        rev_query = rev_query.where(Review.source.ilike(pattern) | Review.source_url.ilike(pattern))
    reviews = db.execute(rev_query).scalars().all() if product_ids else []

    # 5. ML Results
    anomalies = (
        db.query(PriceAnomalyRecord)
        .filter(PriceAnomalyRecord.product_id.in_(product_ids))
        .all()
        if product_ids
        else []
    )
    clusters = (
        db.query(ProductClusteringResult)
        .filter(ProductClusteringResult.product_id.in_(product_ids))
        .all()
        if product_ids
        else []
    )
    recommendations = (
        db.query(PriceRecommendationRecord)
        .filter(PriceRecommendationRecord.product_id.in_(product_ids))
        .all()
        if product_ids
        else []
    )
    forecasts = (
        db.query(PriceForecastRecord)
        .filter(PriceForecastRecord.product_id.in_(product_ids))
        .order_by(PriceForecastRecord.forecast_date.asc())
        .all()
        if product_ids
        else []
    )
    sentiments = (
        db.query(SentimentAnalysisResult)
        .filter(SentimentAnalysisResult.product_id.in_(product_ids))
        .all()
        if product_ids
        else []
    )
    training_runs = db.query(ModelTrainingRun).order_by(ModelTrainingRun.trained_at.desc()).limit(10).all()

    # 6. Scraping Jobs / Sources
    jobs = db.query(ScrapingJob).order_by(ScrapingJob.started_at.desc()).limit(20).all()

    # Statistiques et agrégats calculés STRICTEMENT sur les derniers relevés par offre (sans surpondérer l'historique ni mélanger les devises)
    currencies_map: Dict[str, List[float]] = {}
    for pr in latest_offer_by_pair.values():
        curr = (pr.currency or "").strip().upper()
        if curr and pr.price is not None and float(pr.price) > 0:
            currencies_map.setdefault(curr, []).append(float(pr.price))

    price_stats_by_currency = [
        {
            "currency": curr,
            "count": len(vals),
            "min": round(float(np.min(vals)), 2) if vals else 0.0,
            "max": round(float(np.max(vals)), 2) if vals else 0.0,
            "avg": round(float(np.mean(vals)), 2) if vals else 0.0,
            "std": round(float(np.std(vals, ddof=1)), 2) if len(vals) > 1 else 0.0,
        }
        for curr, vals in sorted(currencies_map.items())
    ]
    primary_currency = (
        max(price_stats_by_currency, key=lambda s: s["count"])["currency"]
        if price_stats_by_currency
        else None
    )

    # Répartition des avis
    rating_counts = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    for r in reviews:
        if r.rating in rating_counts:
            rating_counts[r.rating] += 1
    avg_rating = round(float(np.mean([r.rating for r in reviews])), 2) if reviews else None

    # Répartition des sentiments
    sentiment_counts = {"positive": 0, "neutral": 0, "negative": 0}
    for s in sentiments:
        if s.sentiment in sentiment_counts:
            sentiment_counts[s.sentiment] += 1

    # Données enrichies pour le tableau produit
    enriched_products = []
    for p in products:
        latest_pr = latest_price_by_product.get(p.id)
        seller_obj = seller_map.get(latest_pr.seller_id) if (latest_pr and latest_pr.seller_id) else None
        enriched_products.append(
            {
                "id": p.id,
                "name": p.name,
                "brand": p.brand or "Non spécifiée",
                "model_ref": p.model_ref,
                "category": normalize_category(p.category),
                "current_price": float(latest_pr.price) if (latest_pr and latest_pr.price is not None) else None,
                "currency": latest_pr.currency.upper() if (latest_pr and latest_pr.currency) else None,
                "seller_name": seller_obj.name if seller_obj else (p.source or "Non disponible"),
                "platform": seller_obj.platform if seller_obj else "Non disponible",
                "availability": latest_pr.availability if latest_pr else "unverified",
                "source_url": sanitize_public_url(
                    p.source_url or (latest_pr.source_url if latest_pr else None)
                ),
                "source": p.source or "Non disponible",
                "collected_at": latest_pr.collected_at if latest_pr else p.created_at,
            }
        )

    # Répartition des vendeurs strictement isolée par (seller_id, currency) sur toutes les offres récentes
    seller_curr_buckets: Dict[tuple[int, str], Dict[str, Any]] = {}
    for (_pid, sid, curr), pr in latest_offer_by_pair.items():
        s_obj = seller_map.get(sid)
        if not s_obj:
            continue
        bkey = (sid, curr)
        if bkey not in seller_curr_buckets:
            seller_curr_buckets[bkey] = {
                "name": s_obj.name,
                "platform": s_obj.platform,
                "count": 0,
                "prices": [],
                "currency": curr,
            }
        seller_curr_buckets[bkey]["count"] += 1
        if pr.price is not None and float(pr.price) > 0:
            seller_curr_buckets[bkey]["prices"].append(float(pr.price))

    competitors_summary = [
        {
            "seller_name": s["name"],
            "platform": s["platform"],
            "products_tracked": s["count"],
            "avg_price": round(float(np.mean(s["prices"])), 2) if s["prices"] else None,
            "currency": s["currency"],
        }
        for s in seller_curr_buckets.values()
    ]

    active_sources = sorted(list({p.source for p in products if p.source}))
    categories_covered = sorted(list({p.category for p in products if p.category}))

    return {
        "title": filters.title or "SMART E-COMMERCE INTELLIGENCE",
        "generated_at": datetime.now(timezone.utc),
        "period_label": period_label,
        "primary_currency": primary_currency,
        "source_filter": filters.source or "all",
        "category_filter": filters.category or "all",
        "sections": filters.sections or [],
        "counts": {
            "total_products": len(products),
            "total_prices": len(prices),
            "total_sellers": len(sellers),
            "total_reviews": len(reviews),
            "active_sources": len(active_sources),
            "detected_anomalies": len(anomalies),
            "forecasts_available": len(forecasts),
            "clusters_available": len(clusters),
            "recommendations_available": len(recommendations),
            "sentiments_available": len(sentiments),
        },
        "products": enriched_products,
        "prices": prices,
        "sellers": sellers,
        "seller_map": seller_map,
        "reviews": reviews,
        "rating_counts": rating_counts,
        "avg_rating": avg_rating,
        "sentiment_counts": sentiment_counts,
        "price_stats_by_currency": price_stats_by_currency,
        "competitors_summary": competitors_summary,
        "anomalies": anomalies,
        "clusters": clusters,
        "recommendations": recommendations,
        "forecasts": forecasts,
        "sentiments": sentiments,
        "training_runs": training_runs,
        "scraping_jobs": jobs,
        "active_sources": active_sources,
        "categories_covered": categories_covered,
    }


def get_report_preview(db: Session, filters: ReportFilterRequest) -> ReportPreviewOut:
    data = fetch_report_data(db, filters)
    counts = data["counts"]
    sample_prods = [
        {
            "id": p["id"],
            "name": p["name"][:55] + "..." if len(p["name"]) > 55 else p["name"],
            "brand": p["brand"],
            "category": p["category"],
            "price": p["current_price"],
            "currency": p["currency"],
            "seller": p["seller_name"],
            "source": p["source"],
            "collected_at": p["collected_at"].strftime("%d/%m/%Y %H:%M") if p["collected_at"] else "N/A",
        }
        for p in data["products"][:6]
    ]

    return ReportPreviewOut(
        title=data["title"],
        generated_at=data["generated_at"],
        period_label=data["period_label"],
        source_filter=data["source_filter"],
        category_filter=data["category_filter"],
        total_products=counts["total_products"],
        total_prices=counts["total_prices"],
        total_sellers=counts["total_sellers"],
        total_reviews=counts["total_reviews"],
        active_sources=counts["active_sources"],
        detected_anomalies=counts["detected_anomalies"],
        forecasts_available=counts["forecasts_available"],
        clusters_available=counts["clusters_available"],
        recommendations_available=counts["recommendations_available"],
        categories_covered=data["categories_covered"],
        sections_selected=data["sections"],
        sample_products=sample_prods,
    )
