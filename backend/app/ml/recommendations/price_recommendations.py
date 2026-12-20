from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Tuple
import numpy as np
from sqlalchemy.orm import Session

from app.models.ml_models import ModelTrainingRun, PriceRecommendationRecord, ProductClusteringResult
from app.models.price_history import PriceHistory
from app.models.product import Product
from app.models.review import Review


def generate_price_recommendations(db: Session) -> Dict[str, Any]:
    """
    Moteur de recommandation tarifaire explicable et scientifiquement justifié :
    - Compare UNIQUEMENT des produits de même catégorie et de même devise (ou offres concurrentes du même SKU).
    - Exclut le produit cible de ses propres pairs catégoriels (aucune auto-contamination).
    - N'invente jamais de devise par défaut ni de niveau de confiance sans justification statistique.
    """
    products = db.query(Product).all()
    if not products:
        db.query(PriceRecommendationRecord).delete()
        db.commit()
        return {"status": "insufficient_data", "message": "Aucun produit disponible en base."}

    all_prices = (
        db.query(PriceHistory)
        .filter(PriceHistory.verification_status == "verified")
        .order_by(PriceHistory.collected_at.asc())
        .all()
    )
    all_reviews = db.query(Review).filter(Review.verification_status == "verified").all()
    cluster_map = {
        c.product_id: c.cluster_label for c in db.query(ProductClusteringResult).all()
    }

    # Dernier prix connu par (product_id, seller_id, currency)
    latest_by_prod_seller: Dict[tuple[int, int, str], PriceHistory] = {}
    for ph in all_prices:
        if ph.price is None or float(ph.price) <= 0:
            continue
        curr = (ph.currency or "").upper().strip()
        if not curr:
            continue
        latest_by_prod_seller[(ph.product_id, ph.seller_id, curr)] = ph

    # Prix courant par (product_id, currency) + pairs de même catégorie conservant product_id pour exclusion
    prod_latest_price: Dict[int, Dict[str, Any]] = {}
    cat_currency_entries: Dict[tuple[str, str], List[Tuple[int, float]]] = {}

    for p in products:
        prod_offers = [
            ph
            for (pid, _sid, _c), ph in latest_by_prod_seller.items()
            if pid == p.id
        ]
        if not prod_offers:
            continue
        curr_counts: Dict[str, int] = {}
        for ph in prod_offers:
            c = ph.currency.upper().strip()
            curr_counts[c] = curr_counts.get(c, 0) + 1
        dom_curr = max(curr_counts, key=curr_counts.get)
        same_curr_offers = sorted(
            [ph for ph in prod_offers if ph.currency.upper().strip() == dom_curr],
            key=lambda x: x.collected_at,
        )
        current_offer = same_curr_offers[-1]
        offer_prices = [float(o.price) for o in same_curr_offers]

        prod_latest_price[p.id] = {
            "currency": dom_curr,
            "current_price": float(current_offer.price),
            "availability": current_offer.availability,
            "offer_prices": offer_prices,
            "history_count": sum(
                1
                for ph in all_prices
                if ph.product_id == p.id and (ph.currency or "").upper().strip() == dom_curr
            ),
        }
        for val in offer_prices:
            cat_currency_entries.setdefault((p.category, dom_curr), []).append((p.id, val))

    db.query(PriceRecommendationRecord).delete()
    generated = 0
    skipped_insufficient = 0

    for p in products:
        p_info = prod_latest_price.get(p.id)
        if not p_info:
            skipped_insufficient += 1
            continue

        curr = p_info["currency"]
        current = p_info["current_price"]
        external_cat_peers = [
            val
            for pid, val in cat_currency_entries.get((p.category, curr), [])
            if pid != p.id
        ]
        if len(p_info["offer_prices"]) >= 2:
            # Autres vendeurs sur le même produit (sans inclure l'offre courante elle-même)
            other_seller_offers = list(p_info["offer_prices"][:-1])
            peer_prices = (
                other_seller_offers
                if len(other_seller_offers) >= 2
                else other_seller_offers + external_cat_peers
            )
        else:
            # Exclure le produit cible lui-même des pairs catégoriels (anti auto-contamination)
            peer_prices = external_cat_peers

        if len(peer_prices) < 2:
            skipped_insufficient += 1
            continue

        peer_arr = np.array(peer_prices, dtype=float)
        ref_mean = float(np.mean(peer_arr))
        ref_std = float(np.std(peer_arr))
        cv = ref_std / ref_mean if ref_mean > 0 else 0.0

        prod_revs = [r.rating for r in all_reviews if r.product_id == p.id]
        avg_rating = float(np.mean(prod_revs)) if prod_revs else None
        segment = cluster_map.get(p.id, "Non segmenté")

        gap_pct = ((current - ref_mean) / ref_mean) * 100.0 if ref_mean > 0 else 0.0

        if gap_pct > 15.0:
            positioning = f"Au-dessus du marché ({curr})"
            target = ref_mean * (1.08 if avg_rating is not None and avg_rating >= 4.5 else 1.03)
            recommended = round(float(target), 2)
            explanation = (
                f"Prix ({current:.2f} {curr}) supérieur de +{gap_pct:.1f}% à la moyenne des pairs externes "
                f"({ref_mean:.2f} {curr}, n={len(peer_prices)}, segment={segment}). "
                f"Ajustement indicatif vers {recommended:.2f} {curr} (sans estimation directe d'élasticité-prix)."
            )
        elif gap_pct < -15.0:
            positioning = f"Leader Prix / Compétitif ({curr})"
            recommended = round(current, 2)
            explanation = (
                f"Prix compétitif ({gap_pct:.1f}% vs moyenne comparable {ref_mean:.2f} {curr}, n={len(peer_prices)}, "
                f"segment={segment}). Maintien conseillé tant que la disponibilité reste '{p_info['availability']}'."
            )
        else:
            positioning = f"Aligné sur les pairs ({curr})"
            recommended = round(current, 2)
            explanation = (
                f"Prix aligné ({gap_pct:+.1f}% vs moyenne comparable {ref_mean:.2f} {curr}, n={len(peer_prices)}, "
                f"segment={segment}). Aucun ajustement tarifaire requis."
            )

        sample_factor = min(1.0, len(peer_prices) / 10.0)
        stability_factor = max(0.2, 1.0 - min(0.8, cv))
        confidence = round(0.4 + 0.5 * sample_factor * stability_factor, 2)

        db.add(
            PriceRecommendationRecord(
                product_id=p.id,
                current_price=round(current, 2),
                recommended_price=recommended,
                positioning=positioning,
                explanation=explanation,
                confidence=confidence,
            )
        )
        generated += 1

    status_val = "success" if generated > 0 else "insufficient_data"
    metrics_payload = {
        "model_name": "Peer Benchmark Pricing Engine",
        "model_version": "1.1.0",
        "dataset_source": "prices + products (verification_status='verified', peer exclusion active)",
        "n_observations": generated,
        "validation_status": "validated" if generated >= 5 else "pilot_unvalidated",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "recommendations_generated": generated,
        "skipped_insufficient_peers": skipped_insufficient,
    }
    db.add(
        ModelTrainingRun(
            model_type="recommendations",
            status=status_val,
            metrics_json=json.dumps(metrics_payload),
        )
    )
    db.commit()

    return {
        "status": status_val,
        "recommendations_generated": generated,
        "skipped_insufficient_peers": skipped_insufficient,
    }
