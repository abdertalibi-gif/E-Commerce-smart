from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.categories import normalize_category
from app.core.database import SessionLocal
from app.core.urls import sanitize_public_url
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review
from app.models.scraping_job import ScrapingJob
from app.models.seller import Seller
from app.services.monitoring_state import get_product_verification

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = _PROJECT_ROOT / "data"


def _to_utc_iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    dt_utc = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return dt_utc.isoformat()


def _market_scope(source: str, currency: Optional[str]) -> str:
    curr = (currency or "").strip().upper()
    if source == "authorized_catalog" or curr == "GBP":
        return "educational_sandbox_gbp"
    if curr == "MAD":
        return "moroccan_market_mad"
    return f"other_{(curr or 'unknown').lower()}"


def run_scientific_dataset_pipeline(
    db: Session,
    data_dir: Optional[Path] = None,
    write_files: bool = True,
) -> Dict[str, Any]:
    """
    Pipeline scientifique en 6 étapes reproductibles à partir des données SQL réelles :
    1. Raw data (`data/raw/`)
    2. Data validation (`data/interim/validation_audit.json`)
    3. Data cleaning (`data/interim/cleaned_*.csv`)
    4. Data transformation (`data/interim/transformed_price_dynamics.csv`)
    5. Data integration
    6. Final dataset (`data/processed/final_*.csv` & `.parquet`)
    """
    out_root = data_dir or DEFAULT_DATA_DIR
    raw_dir = out_root / "raw"
    interim_dir = out_root / "interim"
    processed_dir = out_root / "processed"
    if write_files:
        for d in (raw_dir, interim_dir, processed_dir):
            d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # ÉTAPE 1 — RAW DATA
    # ------------------------------------------------------------------
    products = db.execute(select(Product).order_by(Product.id.asc())).scalars().all()
    sellers_map = {s.id: s for s in db.execute(select(Seller)).scalars().all()}
    prices = db.execute(select(PriceHistory).order_by(PriceHistory.id.asc())).scalars().all()
    reviews = db.execute(select(Review).order_by(Review.id.asc())).scalars().all()
    jobs = db.execute(select(ScrapingJob).order_by(ScrapingJob.id.asc())).scalars().all()

    raw_products_df = pd.DataFrame(
        [
            {
                "product_id": p.id,
                "name": p.name,
                "brand": p.brand,
                "model_ref": p.model_ref,
                "category_raw": p.category,
                "source": p.source,
                "source_url_raw": p.source_url,
                "description": p.description,
                "image_url": p.image_url,
                "created_at": _to_utc_iso(p.created_at),
            }
            for p in products
        ]
    )

    raw_prices_df = pd.DataFrame(
        [
            {
                "price_id": pr.id,
                "product_id": pr.product_id,
                "seller_id": pr.seller_id,
                "seller_name": sellers_map[pr.seller_id].name if pr.seller_id in sellers_map else None,
                "platform": sellers_map[pr.seller_id].platform if pr.seller_id in sellers_map else None,
                "price": float(pr.price) if pr.price is not None else None,
                "currency": pr.currency,
                "availability": pr.availability,
                "source": pr.source,
                "source_url_raw": pr.source_url,
                "verification_status": pr.verification_status,
                "collected_at": _to_utc_iso(pr.collected_at),
            }
            for pr in prices
        ]
    )

    raw_reviews_df = pd.DataFrame(
        [
            {
                "review_id": r.id,
                "product_id": r.product_id,
                "seller_id": r.seller_id,
                "rating": r.rating,
                "review_text": r.review_text,
                "author": r.author,
                "source": r.source,
                "source_url_raw": r.source_url,
                "verification_status": r.verification_status,
                "review_date": _to_utc_iso(r.review_date),
                "collected_at": _to_utc_iso(r.collected_at),
            }
            for r in reviews
        ]
    )

    raw_jobs_df = pd.DataFrame(
        [
            {
                "job_id": j.id,
                "source": j.source,
                "status": j.status,
                "started_at": _to_utc_iso(j.started_at),
                "finished_at": _to_utc_iso(j.finished_at),
                "products_collected": j.products_collected,
                "errors": j.errors,
            }
            for j in jobs
        ]
    )

    if write_files:
        raw_products_df.to_csv(raw_dir / "raw_products.csv", index=False, encoding="utf-8")
        raw_prices_df.to_csv(raw_dir / "raw_prices.csv", index=False, encoding="utf-8")
        raw_reviews_df.to_csv(raw_dir / "raw_reviews.csv", index=False, encoding="utf-8")
        raw_jobs_df.to_csv(raw_dir / "raw_scraping_jobs.csv", index=False, encoding="utf-8")

    # ------------------------------------------------------------------
    # ÉTAPE 2 & 3 — DATA VALIDATION & CLEANING
    # ------------------------------------------------------------------
    norm_names = [
        " ".join((p.name or "").split()).lower()
        for p in products
    ]
    name_counts: Dict[str, int] = {}
    for n in norm_names:
        name_counts[n] = name_counts.get(n, 0) + 1

    cleaned_products_rows = []
    invalid_product_urls = 0
    category_normalizations = 0
    duplicate_name_rows = 0

    for p in products:
        clean_name = " ".join((p.name or "").split())
        clean_cat = normalize_category(p.category)
        if clean_cat != p.category:
            category_normalizations += 1
        public_url = sanitize_public_url(p.source_url)
        if p.source_url and public_url is None:
            invalid_product_urls += 1
        url_ok = bool(public_url)
        is_dup = name_counts.get(clean_name.lower(), 0) > 1
        if is_dup:
            duplicate_name_rows += 1
        cleaned_products_rows.append(
            {
                "product_id": p.id,
                "name": clean_name,
                "brand": " ".join((p.brand or "").split()) or "Non spécifiée",
                "model_ref": p.model_ref.strip(),
                "category": clean_cat,
                "source": p.source,
                "source_url": public_url,
                "url_is_valid": url_ok,
                "is_duplicate_name": is_dup,
                "description": p.description,
                "created_at": _to_utc_iso(p.created_at),
            }
        )
    cleaned_products_df = pd.DataFrame(cleaned_products_rows)

    cleaned_price_rows = []
    rejected_prices = 0
    invalid_price_urls = 0
    for pr in prices:
        val = float(pr.price) if pr.price is not None else math.nan
        curr = (pr.currency or "").strip().upper()
        verif = (pr.verification_status or "").strip().lower()
        if not math.isfinite(val) or val <= 0 or not re.fullmatch(r"[A-Z]{3}", curr) or verif != "verified":
            rejected_prices += 1
            continue
        public_url = sanitize_public_url(pr.source_url)
        if pr.source_url and public_url is None:
            invalid_price_urls += 1
        sel = sellers_map.get(pr.seller_id)
        cleaned_price_rows.append(
            {
                "price_id": pr.id,
                "product_id": pr.product_id,
                "seller_id": pr.seller_id,
                "seller_name": sel.name if sel else None,
                "platform": sel.platform if sel else None,
                "price": round(val, 2),
                "currency": curr,
                "availability": pr.availability,
                "source": pr.source,
                "source_url": public_url,
                "verification_status": verif,
                "collected_at": _to_utc_iso(pr.collected_at),
                "market_scope": _market_scope(pr.source, curr),
            }
        )
    cleaned_prices_df = pd.DataFrame(cleaned_price_rows)

    cleaned_review_rows = []
    seen_review_keys = set()
    duplicate_reviews = 0
    rejected_reviews = 0
    for r in reviews:
        txt = " ".join((r.review_text or "").split())
        if not txt or r.rating is None or not (1 <= int(r.rating) <= 5):
            rejected_reviews += 1
            continue
        dedup_k = (r.product_id, txt.lower())
        if dedup_k in seen_review_keys:
            duplicate_reviews += 1
            continue
        seen_review_keys.add(dedup_k)
        sel = sellers_map.get(r.seller_id)
        cleaned_review_rows.append(
            {
                "review_id": r.id,
                "product_id": r.product_id,
                "seller_id": r.seller_id,
                "seller_name": sel.name if sel else None,
                "platform": sel.platform if sel else None,
                "rating": int(r.rating),
                "review_text": txt,
                "author": r.author,
                "source": r.source,
                "source_url": sanitize_public_url(r.source_url),
                "verification_status": r.verification_status,
                "review_date": _to_utc_iso(r.review_date),
                "collected_at": _to_utc_iso(r.collected_at),
            }
        )
    final_reviews_df = pd.DataFrame(cleaned_review_rows)

    validation_audit = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "raw_counts": {
            "products": len(raw_products_df),
            "prices": len(raw_prices_df),
            "reviews": len(raw_reviews_df),
            "scraping_jobs": len(raw_jobs_df),
        },
        "validation_findings": {
            "category_normalizations": category_normalizations,
            "invalid_or_login_product_urls_masked": invalid_product_urls,
            "invalid_or_login_price_urls_masked": invalid_price_urls,
            "duplicate_product_name_rows": duplicate_name_rows,
            "rejected_prices": rejected_prices,
            "rejected_reviews": rejected_reviews,
            "duplicate_reviews_filtered": duplicate_reviews,
        },
        "missing_values_cleaned_products": (
            {k: int(v) for k, v in cleaned_products_df.isna().sum().to_dict().items()}
            if not cleaned_products_df.empty
            else {}
        ),
    }

    # ------------------------------------------------------------------
    # ÉTAPE 4 — DATA TRANSFORMATION (Dynamique temporelle par produit)
    # ------------------------------------------------------------------
    dynamics_rows = []
    if not cleaned_prices_df.empty:
        prices_sorted = cleaned_prices_df.sort_values(["product_id", "collected_at", "price_id"])
        for pid, grp in prices_sorted.groupby("product_id", sort=False):
            latest_row = grp.iloc[-1]
            same_pair = grp[
                (grp["seller_id"] == latest_row["seller_id"])
                & (grp["currency"] == latest_row["currency"])
            ]
            initial_p = float(same_pair.iloc[0]["price"])
            current_p = float(same_pair.iloc[-1]["price"])
            min_p = float(same_pair["price"].min())
            max_p = float(same_pair["price"].max())
            n_obs = int(len(same_pair))
            first_ts = pd.to_datetime(same_pair.iloc[0]["collected_at"], utc=True)
            last_ts = pd.to_datetime(same_pair.iloc[-1]["collected_at"], utc=True)
            duration_h = round(max(0.0, (last_ts - first_ts).total_seconds() / 3600.0), 3)
            var_abs = round(current_p - initial_p, 2) if n_obs >= 2 else None
            var_pct = round(((current_p - initial_p) / initial_p) * 100.0, 2) if (n_obs >= 2 and initial_p > 0) else None
            verif_meta = get_product_verification(int(pid), seller_id=int(latest_row["seller_id"]))
            last_checked = verif_meta.get("last_checked_at") or latest_row["collected_at"]
            dynamics_rows.append(
                {
                    "product_id": int(pid),
                    "seller_id": int(latest_row["seller_id"]),
                    "seller_name": latest_row["seller_name"],
                    "platform": latest_row["platform"],
                    "currency": latest_row["currency"],
                    "market_scope": latest_row["market_scope"],
                    "initial_price": initial_p,
                    "current_price": current_p,
                    "min_price": min_p,
                    "max_price": max_p,
                    "price_variation_abs": var_abs,
                    "price_variation_pct": var_pct,
                    "observations_count": n_obs,
                    "tracking_duration_hours": duration_h,
                    "first_observed_at": same_pair.iloc[0]["collected_at"],
                    "last_observed_at": latest_row["collected_at"],
                    "last_checked_at": last_checked,
                    "availability": latest_row["availability"],
                    "verification_status": latest_row["verification_status"],
                    "price_url": latest_row["source_url"],
                }
            )
    transformed_df = pd.DataFrame(dynamics_rows)

    # ------------------------------------------------------------------
    # ÉTAPE 5 & 6 — DATA INTEGRATION & FINAL DATASET
    # ------------------------------------------------------------------
    if not final_reviews_df.empty:
        rev_agg = (
            final_reviews_df.groupby("product_id", as_index=False)
            .agg(review_count=("review_id", "count"), avg_rating=("rating", "mean"))
        )
        rev_agg["avg_rating"] = rev_agg["avg_rating"].round(2)
    else:
        rev_agg = pd.DataFrame(columns=["product_id", "review_count", "avg_rating"])

    final_df = cleaned_products_df.merge(transformed_df, on="product_id", how="left", suffixes=("", "_price"))
    if not final_df.empty:
        final_df["source_url"] = final_df["source_url"].fillna(final_df.get("price_url"))
        if "price_url" in final_df.columns:
            final_df = final_df.drop(columns=["price_url"])
        final_df["url_is_valid"] = final_df["source_url"].notna() & (final_df["source_url"] != "")
        final_df["market_scope"] = final_df.apply(
            lambda r: r["market_scope"] if pd.notna(r.get("market_scope")) else _market_scope(str(r["source"]), r.get("currency")),
            axis=1,
        )
        final_df = final_df.merge(rev_agg, on="product_id", how="left")
        final_df["review_count"] = final_df["review_count"].fillna(0).astype(int)
        final_df["observations_count"] = final_df["observations_count"].fillna(0).astype(int)

    if write_files:
        (interim_dir / "validation_audit.json").write_text(
            json.dumps(validation_audit, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        cleaned_products_df.to_csv(interim_dir / "cleaned_products.csv", index=False, encoding="utf-8")
        cleaned_prices_df.to_csv(interim_dir / "cleaned_prices.csv", index=False, encoding="utf-8")
        transformed_df.to_csv(interim_dir / "transformed_price_dynamics.csv", index=False, encoding="utf-8")

        final_df.to_csv(processed_dir / "final_ecommerce_dataset.csv", index=False, encoding="utf-8")
        cleaned_prices_df.to_csv(processed_dir / "final_price_history.csv", index=False, encoding="utf-8")
        final_reviews_df.to_csv(processed_dir / "final_reviews.csv", index=False, encoding="utf-8")

        try:
            final_df.to_parquet(processed_dir / "final_ecommerce_dataset.parquet", index=False)
            cleaned_prices_df.to_parquet(processed_dir / "final_price_history.parquet", index=False)
            final_reviews_df.to_parquet(processed_dir / "final_reviews.parquet", index=False)
            validation_audit["parquet_exported"] = True
        except ImportError:
            validation_audit["parquet_exported"] = False

    return {
        "audit": validation_audit,
        "final_df": final_df,
        "price_history_df": cleaned_prices_df,
        "reviews_df": final_reviews_df,
    }


def main() -> None:
    db = SessionLocal()
    try:
        res = run_scientific_dataset_pipeline(db, write_files=True)
        print(json.dumps(res["audit"], ensure_ascii=False, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
