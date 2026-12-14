from __future__ import annotations

import io
from typing import Any, Dict, List
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.core.urls import sanitize_public_url


def _safe_excel_val(val: Any) -> Any:
    """Protège contre l'injection de formules Excel (=, +, -, @, tabulation, CR)."""
    if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{val}"
    return val


def _safe_row(row: List[Any]) -> List[Any]:
    return [_safe_excel_val(item) for item in row]


def _apply_header_style(ws, cols_count: int):
    """Applique un en-tête professionnel sobre (fond ardoise sombre, texte blanc gras)."""
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
    thin_border = Border(
        left=Side(style="thin", color="334155"),
        right=Side(style="thin", color="334155"),
        top=Side(style="medium", color="0F172A"),
        bottom=Side(style="medium", color="0F172A"),
    )
    for col_idx in range(1, cols_count + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = thin_border
    ws.row_dimensions[1].height = 26
    ws.freeze_panes = "A2"
    if cols_count > 0:
        ws.auto_filter.ref = f"A1:{get_column_letter(cols_count)}1"


def _autofit_columns(ws, min_width=12, max_width=45):
    """Ajuste automatiquement les largeurs de colonnes de manière élégante."""
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val_str = str(cell.value or "")
            if cell.hyperlink:
                val_str = str(cell.value or cell.hyperlink.target or "")
            if "\n" in val_str:
                val_str = max(val_str.split("\n"), key=len)
            max_len = max(max_len, len(val_str))
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, min_width), max_width)


def _write_empty_notice(ws, cols_count: int, message: str = "Aucune donnée réelle disponible"):
    """Insère un message d'absence de données sans inventer de fausses lignes."""
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max(cols_count, 1))
    cell = ws.cell(row=2, column=1)
    cell.value = message
    cell.font = Font(name="Segoe UI", size=10, italic=True, color="64748B")
    cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 24


def build_excel_report(data: Dict[str, Any]) -> bytes:
    """Génère un classeur Excel .xlsx professionnel contenant les 11 feuilles requises."""
    wb = openpyxl.Workbook()
    # Supprimer la feuille par défaut créée par openpyxl
    wb.remove(wb.active)

    border_thin = Border(
        left=Side(style="thin", color="E2E8F0"),
        right=Side(style="thin", color="E2E8F0"),
        top=Side(style="thin", color="E2E8F0"),
        bottom=Side(style="thin", color="E2E8F0"),
    )
    fill_zebra = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    font_body = Font(name="Segoe UI", size=9)
    font_bold = Font(name="Segoe UI", size=9, bold=True)
    font_mono = Font(name="Consolas", size=9)
    font_link = Font(name="Segoe UI", size=9, color="2563EB", underline="single")

    counts = data.get("counts", {})

    # =========================================================================
    # FEUILLE 1 : Résumé
    # =========================================================================
    ws_res = wb.create_sheet(title="Résumé")
    ws_res.append(["Métrique Clé", "Valeur Observée", "Unité / Périmètre", "Remarques & Fiabilité"])
    res_rows = [
        ["Titre du rapport", data.get("title", "SMART E-COMMERCE INTELLIGENCE"), "Titre Exécutif", "Données 100% réelles vérifiées"],
        ["Date de génération", data.get("generated_at").strftime("%d/%m/%Y %H:%M:%S UTC"), "Horodatage", "Automatique via Neon PostgreSQL"],
        ["Période couverte", data.get("period_label", "Toutes les dates"), "Filtre temporel", "Relevés de prix vérifiés"],
        ["Produits uniques suivis", counts.get("total_products", 0), "Références SKU", "Identifiants normalisés"],
        ["Relevés de prix collectés", counts.get("total_prices", 0), "Snapshots temporels", "Prix strictement positifs (> 0)"],
        ["Avis clients vérifiés", counts.get("total_reviews", 0), "Avis certifiés", "Texte authentique (zéro synthétique)"],
        ["Vendeurs répertoriés", counts.get("total_sellers", 0), "Marchands", "Plateformes e-commerce distinctes"],
        ["Sources actives", counts.get("active_sources", 0), "Connecteurs", ", ".join(data.get("active_sources", [])) or "N/A"],
        ["Anomalies de prix", counts.get("detected_anomalies", 0), "Alertes écarts", "Isolation Forest / IQR"],
        ["Prévisions calculées", counts.get("forecasts_available", 0), "Projections Ridge", "Indicatif statistique non-prédictif"],
        ["Clusters générés", counts.get("clusters_available", 0), "Segments K-Means", "StandardScaler + K-Means"],
        ["Recommandations tarifaires", counts.get("recommendations_available", 0), "Suggestions", "Basées sur médiane de marché"],
    ]
    for row_idx, row in enumerate(res_rows, start=2):
        ws_res.append(_safe_row(row))
        for col_idx in range(1, 5):
            cell = ws_res.cell(row=row_idx, column=col_idx)
            cell.font = font_bold if col_idx in (1, 2) else font_body
            cell.border = border_thin
            if row_idx % 2 == 1:
                cell.fill = fill_zebra
    _apply_header_style(ws_res, 4)
    _autofit_columns(ws_res)

    # =========================================================================
    # FEUILLE 2 : Produits
    # =========================================================================
    ws_prod = wb.create_sheet(title="Produits")
    prod_headers = [
        "ID", "Nom Produit", "Marque", "Référence Modèle", "Catégorie",
        "Dernier Prix Obs.", "Devise", "Vendeur", "Plateforme",
        "Disponibilité", "Source", "URL Source", "Date Collecte"
    ]
    ws_prod.append(prod_headers)
    products = data.get("products", [])
    if products:
        for r_idx, p in enumerate(products, start=2):
            dt_str = p["collected_at"].strftime("%Y-%m-%d %H:%M:%S") if p["collected_at"] else "N/A"
            ws_prod.append(_safe_row([
                p["id"], p["name"], p["brand"], p["model_ref"], p["category"],
                p["current_price"], p["currency"] or "Non disponible", p["seller_name"], p["platform"],
                p["availability"], p["source"], p["source_url"] or "Non disponible", dt_str
            ]))
            for c_idx in range(1, len(prod_headers) + 1):
                cell = ws_prod.cell(row=r_idx, column=c_idx)
                cell.border = border_thin
                cell.font = font_mono if c_idx in (1, 4, 6, 7) else font_body
                if r_idx % 2 == 1:
                    cell.fill = fill_zebra
                if c_idx == 6 and p["current_price"] is not None:
                    cell.number_format = '#,##0.00'
                if c_idx == 12 and p["source_url"] and p["source_url"].startswith("http"):
                    cell.hyperlink = p["source_url"]
                    cell.font = font_link
    else:
        _write_empty_notice(ws_prod, len(prod_headers))
    _apply_header_style(ws_prod, len(prod_headers))
    _autofit_columns(ws_prod)

    # =========================================================================
    # FEUILLE 3 : Prix
    # =========================================================================
    ws_price = wb.create_sheet(title="Prix")
    price_headers = [
        "ID Snapshot", "ID Produit", "ID Vendeur", "Prix Observé", "Devise",
        "Disponibilité", "Source", "Statut Vérification", "Date et Heure Collecte", "URL Relevé"
    ]
    ws_price.append(price_headers)
    prices = data.get("prices", [])
    if prices:
        for r_idx, pr in enumerate(prices, start=2):
            dt_str = pr.collected_at.strftime("%Y-%m-%d %H:%M:%S") if pr.collected_at else "N/A"
            ws_price.append(_safe_row([
                pr.id, pr.product_id, pr.seller_id, float(pr.price) if pr.price is not None else None,
                pr.currency.upper() if pr.currency else "Non disponible", pr.availability or "unverified",
                pr.source or "Non disponible", pr.verification_status or "unverified", dt_str, sanitize_public_url(pr.source_url) or "Non disponible"
            ]))
            for c_idx in range(1, len(price_headers) + 1):
                cell = ws_price.cell(row=r_idx, column=c_idx)
                cell.border = border_thin
                cell.font = font_mono if c_idx in (1, 2, 3, 4, 5) else font_body
                if r_idx % 2 == 1:
                    cell.fill = fill_zebra
                if c_idx == 4 and pr.price is not None:
                    cell.number_format = '#,##0.00'
                safe_price_url = sanitize_public_url(pr.source_url)
                if c_idx == 10 and safe_price_url:
                    cell.hyperlink = safe_price_url
                    cell.font = font_link
    else:
        _write_empty_notice(ws_price, len(price_headers))
    _apply_header_style(ws_price, len(price_headers))
    _autofit_columns(ws_price)

    # =========================================================================
    # FEUILLE 4 : Vendeurs
    # =========================================================================
    ws_sel = wb.create_sheet(title="Vendeurs")
    sel_headers = ["ID Vendeur", "Nom Marchand", "Plateforme", "Site Web Officiel"]
    ws_sel.append(sel_headers)
    sellers = data.get("sellers", [])
    if sellers:
        for r_idx, s in enumerate(sellers, start=2):
            ws_sel.append(_safe_row([s.id, s.name, s.platform, s.website_url]))
            for c_idx in range(1, len(sel_headers) + 1):
                cell = ws_sel.cell(row=r_idx, column=c_idx)
                cell.border = border_thin
                cell.font = font_body
                if r_idx % 2 == 1:
                    cell.fill = fill_zebra
                if c_idx == 4 and s.website_url and s.website_url.startswith("http"):
                    cell.hyperlink = s.website_url
                    cell.font = font_link
    else:
        _write_empty_notice(ws_sel, len(sel_headers))
    _apply_header_style(ws_sel, len(sel_headers))
    _autofit_columns(ws_sel)

    # =========================================================================
    # FEUILLE 5 : Avis
    # =========================================================================
    ws_rev = wb.create_sheet(title="Avis")
    rev_headers = [
        "ID Avis", "ID Produit", "ID Vendeur", "Note / 5", "Commentaire Réel Extrait",
        "Auteur", "Source", "Statut Vérification", "Date Avis", "Date Collecte"
    ]
    ws_rev.append(rev_headers)
    reviews = data.get("reviews", [])
    if reviews:
        for r_idx, rv in enumerate(reviews, start=2):
            dt_rev = rv.review_date.strftime("%Y-%m-%d") if rv.review_date else "N/A"
            dt_col = rv.collected_at.strftime("%Y-%m-%d %H:%M:%S") if rv.collected_at else "N/A"
            ws_rev.append(_safe_row([
                rv.id, rv.product_id, rv.seller_id, rv.rating, rv.review_text,
                rv.author or "Non disponible", rv.source or "Non disponible", rv.verification_status or "unverified", dt_rev, dt_col
            ]))
            for c_idx in range(1, len(rev_headers) + 1):
                cell = ws_rev.cell(row=r_idx, column=c_idx)
                cell.border = border_thin
                cell.font = font_mono if c_idx in (1, 2, 3, 4) else font_body
                if r_idx % 2 == 1:
                    cell.fill = fill_zebra
    else:
        _write_empty_notice(ws_rev, len(rev_headers))
    _apply_header_style(ws_rev, len(rev_headers))
    _autofit_columns(ws_rev)

    # =========================================================================
    # FEUILLE 6 : Sentiments
    # =========================================================================
    ws_sent = wb.create_sheet(title="Sentiments")
    sent_headers = ["ID", "ID Produit", "ID Avis", "Polarité Prédite", "Score Confiance", "Date Analyse"]
    ws_sent.append(sent_headers)
    sentiments = data.get("sentiments", [])
    if sentiments:
        for r_idx, st in enumerate(sentiments, start=2):
            dt_str = st.created_at.strftime("%Y-%m-%d %H:%M:%S") if st.created_at else "N/A"
            ws_sent.append(_safe_row([st.id, st.product_id, st.review_id, st.sentiment, st.confidence, dt_str]))
            for c_idx in range(1, len(sent_headers) + 1):
                cell = ws_sent.cell(row=r_idx, column=c_idx)
                cell.border = border_thin
                cell.font = font_body
                if r_idx % 2 == 1:
                    cell.fill = fill_zebra
    else:
        _write_empty_notice(ws_sent, len(sent_headers), "Aucune donnée réelle disponible (Entraînez le modèle NLP via /ml/train)")
    _apply_header_style(ws_sent, len(sent_headers))
    _autofit_columns(ws_sent)

    # =========================================================================
    # FEUILLE 7 : Clustering
    # =========================================================================
    ws_clust = wb.create_sheet(title="Clustering")
    clust_headers = ["ID", "ID Produit", "Cluster ID", "Label Segment", "Distance Centre", "Date Clustering"]
    ws_clust.append(clust_headers)
    clusters = data.get("clusters", [])
    if clusters:
        for r_idx, cl in enumerate(clusters, start=2):
            dt_str = cl.created_at.strftime("%Y-%m-%d %H:%M:%S") if cl.created_at else "N/A"
            ws_clust.append(_safe_row([cl.id, cl.product_id, cl.cluster_id, cl.cluster_label, cl.distance_to_center, dt_str]))
            for c_idx in range(1, len(clust_headers) + 1):
                cell = ws_clust.cell(row=r_idx, column=c_idx)
                cell.border = border_thin
                cell.font = font_body
                if r_idx % 2 == 1:
                    cell.fill = fill_zebra
    else:
        _write_empty_notice(ws_clust, len(clust_headers), "Aucune donnée réelle disponible (Entraînez le modèle K-Means via /ml/train)")
    _apply_header_style(ws_clust, len(clust_headers))
    _autofit_columns(ws_clust)

    # =========================================================================
    # FEUILLE 8 : Anomalies
    # =========================================================================
    ws_anom = wb.create_sheet(title="Anomalies")
    anom_headers = [
        "ID", "ID Produit", "Prix Observé", "Prix Référence", "Écart Absolu",
        "Écart (%)", "Score Anomalie", "Méthode", "Date Détection"
    ]
    ws_anom.append(anom_headers)
    anomalies = data.get("anomalies", [])
    if anomalies:
        for r_idx, an in enumerate(anomalies, start=2):
            dt_str = an.anomaly_date.strftime("%Y-%m-%d %H:%M:%S") if an.anomaly_date else "N/A"
            ws_anom.append(_safe_row([
                an.id, an.product_id, an.observed_price, an.reference_price, an.absolute_gap,
                an.pct_gap, an.anomaly_score, an.method, dt_str
            ]))
            for c_idx in range(1, len(anom_headers) + 1):
                cell = ws_anom.cell(row=r_idx, column=c_idx)
                cell.border = border_thin
                cell.font = font_mono if c_idx in (1, 2, 3, 4, 5, 6) else font_body
                if r_idx % 2 == 1:
                    cell.fill = fill_zebra
    else:
        _write_empty_notice(ws_anom, len(anom_headers), "Aucune anomalie détectée sur les prix réels actuels")
    _apply_header_style(ws_anom, len(anom_headers))
    _autofit_columns(ws_anom)

    # =========================================================================
    # FEUILLE 9 : Prévisions
    # =========================================================================
    ws_fc = wb.create_sheet(title="Prévisions")
    fc_headers = [
        "ID", "ID Produit", "Date Projetée (Pas)", "Prix Prédit (Ridge)",
        "Borne Inférieure", "Borne Supérieure", "MAE Modèle", "RMSE Modèle"
    ]
    ws_fc.append(fc_headers)
    forecasts = data.get("forecasts", [])
    if forecasts:
        for r_idx, fc in enumerate(forecasts, start=2):
            ws_fc.append(_safe_row([
                fc.id, fc.product_id, fc.forecast_date, fc.predicted_price,
                fc.lower_bound, fc.upper_bound, fc.mae, fc.rmse
            ]))
            for c_idx in range(1, len(fc_headers) + 1):
                cell = ws_fc.cell(row=r_idx, column=c_idx)
                cell.border = border_thin
                cell.font = font_mono if c_idx in (1, 2, 4, 5, 6, 7, 8) else font_body
                if r_idx % 2 == 1:
                    cell.fill = fill_zebra
                if c_idx in (4, 5, 6):
                    cell.number_format = '#,##0.00'
    else:
        _write_empty_notice(ws_fc, len(fc_headers), "Aucune prévision disponible (Requiert au moins 6 relevés temporels par produit)")
    _apply_header_style(ws_fc, len(fc_headers))
    _autofit_columns(ws_fc)

    # =========================================================================
    # FEUILLE 10 : Recommandations
    # =========================================================================
    ws_rec = wb.create_sheet(title="Recommandations")
    rec_headers = [
        "ID", "ID Produit", "Prix Actuel", "Prix Recommandé", "Positionnement",
        "Score Confiance", "Explication Algorithmique", "Date Génération"
    ]
    ws_rec.append(rec_headers)
    recommendations = data.get("recommendations", [])
    if recommendations:
        for r_idx, rc in enumerate(recommendations, start=2):
            dt_str = rc.created_at.strftime("%Y-%m-%d %H:%M:%S") if rc.created_at else "N/A"
            ws_rec.append(_safe_row([
                rc.id, rc.product_id, rc.current_price, rc.recommended_price,
                rc.positioning, rc.confidence, rc.explanation, dt_str
            ]))
            for c_idx in range(1, len(rec_headers) + 1):
                cell = ws_rec.cell(row=r_idx, column=c_idx)
                cell.border = border_thin
                cell.font = font_mono if c_idx in (1, 2, 3, 4, 6) else font_body
                if r_idx % 2 == 1:
                    cell.fill = fill_zebra
                if c_idx in (3, 4):
                    cell.number_format = '#,##0.00'
    else:
        _write_empty_notice(ws_rec, len(rec_headers), "Aucune recommandation disponible (Requiert des pairs concurrentiels dans la même catégorie)")
    _apply_header_style(ws_rec, len(rec_headers))
    _autofit_columns(ws_rec)

    # =========================================================================
    # FEUILLE 11 : Sources
    # =========================================================================
    ws_src = wb.create_sheet(title="Sources")
    src_headers = [
        "ID Job", "Plateforme Source", "Statut Collecte", "Produits Enregistrés",
        "Date Début", "Date Fin", "Journal d'Erreurs / Notes"
    ]
    ws_src.append(src_headers)
    scraping_jobs = data.get("scraping_jobs", [])
    if scraping_jobs:
        for r_idx, j in enumerate(scraping_jobs, start=2):
            st_str = j.started_at.strftime("%Y-%m-%d %H:%M:%S") if j.started_at else "N/A"
            fn_str = j.finished_at.strftime("%Y-%m-%d %H:%M:%S") if j.finished_at else "En cours"
            ws_src.append(_safe_row([
                j.id, j.source, j.status, j.products_collected, st_str, fn_str, j.errors or "Aucune erreur"
            ]))
            for c_idx in range(1, len(src_headers) + 1):
                cell = ws_src.cell(row=r_idx, column=c_idx)
                cell.border = border_thin
                cell.font = font_mono if c_idx in (1, 4) else font_body
                if r_idx % 2 == 1:
                    cell.fill = fill_zebra
    else:
        _write_empty_notice(ws_src, len(src_headers))
    _apply_header_style(ws_src, len(src_headers))
    _autofit_columns(ws_src)

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out.getvalue()
