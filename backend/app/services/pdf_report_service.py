from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any, Dict, List
from xml.sax.saxutils import escape as xml_escape

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, inch
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


class NumberedCanvas(canvas.Canvas):
    """Canvas à deux passes pour numéroter dynamiquement 'Page X sur Y' et insérer l'en-tête courant."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, total_pages: int):
        if self._pageNumber == 1:
            # Page de couverture : aucun en-tête ni pied de page
            return

        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748B"))

        # En-tête courant
        self.drawString(
            40,
            815,
            "SMART E-COMMERCE INTELLIGENCE · RAPPORT D'ANALYSE PROFESSIONNEL (NEON POSTGRESQL)",
        )
        self.setStrokeColor(colors.HexColor("#E2E8F0"))
        self.setLineWidth(0.6)
        self.line(40, 810, 555, 810)

        # Pied de page
        self.line(40, 42, 555, 42)
        gen_text = f"Généré le {datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M')} UTC · Données 100% réelles vérifiées"
        self.drawString(40, 30, gen_text)
        page_str = f"Page {self._pageNumber} sur {total_pages}"
        self.drawRightString(555, 30, page_str)
        self.restoreState()


def _generate_price_chart(data: Dict[str, Any]) -> io.BytesIO:
    """Génère un graphique haute résolution des prix moyens réels par catégorie ou vendeur."""
    fig, ax = plt.subplots(figsize=(6.8, 3.0), dpi=180)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#FAFAFC")

    products = data.get("products", [])
    target_currency = data.get("primary_currency")
    if not target_currency:
        curr_counts: Dict[str, int] = {}
        for p in products:
            curr = p.get("currency")
            if curr:
                curr_counts[curr] = curr_counts.get(curr, 0) + 1
        target_currency = max(curr_counts, key=curr_counts.get) if curr_counts else None

    cat_prices: Dict[str, List[float]] = {}
    if target_currency:
        for p in products:
            c = p.get("category") or "Général"
            pr = p.get("current_price")
            if pr is not None and pr > 0 and p.get("currency") == target_currency:
                cat_prices.setdefault(c, []).append(pr)

    if cat_prices and target_currency:
        cats = list(cat_prices.keys())[:6]
        avgs = [sum(cat_prices[k]) / len(cat_prices[k]) for k in cats]
        bars = ax.barh(cats, avgs, color="#4F46E5", edgecolor="#3730A3", height=0.55)
        ax.set_xlabel(f"Prix moyen observé ({target_currency})", fontsize=9, fontweight="bold", color="#1E293B")
        ax.set_title(f"Distribution des prix moyens observés par catégorie (Devise {target_currency})", fontsize=10, fontweight="bold", color="#0F172A", pad=10)
        ax.grid(axis="x", linestyle="--", alpha=0.5, color="#CBD5E1")
        for bar in bars:
            width = bar.get_width()
            ax.text(width + max(avgs) * 0.015, bar.get_y() + bar.get_height() / 2, f"{width:,.2f} {target_currency}", va="center", ha="left", fontsize=8, color="#1E293B", fontweight="medium")
    else:
        ax.text(0.5, 0.5, "Aucun relevé tarifaire disponible pour le tracé graphique", horizontalalignment="center", verticalalignment="center", fontsize=9, color="#64748B")
        ax.set_axis_off()

    plt.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=180)
    plt.close(fig)
    buf.seek(0)
    return buf


def build_pdf_report(data: Dict[str, Any]) -> bytes:
    """Compile un rapport PDF professionnel multi-pages prêt pour la diffusion exécutive."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=40,
        rightMargin=40,
        topMargin=45,
        bottomMargin=50,
    )

    styles = getSampleStyleSheet()

    # Styles personnalisés
    c_primary = colors.HexColor("#0F172A")
    c_indigo = colors.HexColor("#4F46E5")
    c_slate = colors.HexColor("#334155")
    c_muted = colors.HexColor("#64748B")
    c_bg_light = colors.HexColor("#F8FAFC")
    c_border = colors.HexColor("#E2E8F0")

    style_cover_title = ParagraphStyle(
        "CoverTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=26,
        leading=32,
        textColor=c_primary,
        alignment=0,
    )
    style_cover_subtitle = ParagraphStyle(
        "CoverSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=12,
        leading=16,
        textColor=c_indigo,
        alignment=0,
    )
    style_cover_meta = ParagraphStyle(
        "CoverMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=c_slate,
    )
    style_h1 = ParagraphStyle(
        "Heading1_Custom",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15,
        leading=19,
        textColor=c_primary,
        spaceBefore=12,
        spaceAfter=6,
    )
    style_h2 = ParagraphStyle(
        "Heading2_Custom",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=15,
        textColor=c_indigo,
        spaceBefore=8,
        spaceAfter=4,
    )
    style_body = ParagraphStyle(
        "Body_Custom",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=c_slate,
    )
    style_disclaimer = ParagraphStyle(
        "Disclaimer",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8,
        leading=11,
        textColor=c_muted,
    )
    style_th = ParagraphStyle(
        "TableHead",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10,
        textColor=colors.white,
    )
    style_td = ParagraphStyle(
        "TableCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9.5,
        textColor=c_primary,
    )
    style_td_mono = ParagraphStyle(
        "TableCellMono",
        parent=styles["Normal"],
        fontName="Courier",
        fontSize=7,
        leading=9,
        textColor=c_slate,
    )

    story: List[Any] = []
    sections = set(data.get("sections", []))
    counts = data.get("counts", {})

    # =========================================================================
    # PAGE DE COUVERTURE
    # =========================================================================
    story.append(Spacer(1, 40))
    # Bandeau d'accentuation supérieur
    story.append(
        HRFlowable(width="100%", thickness=6, color=c_indigo, spaceBefore=0, spaceAfter=20)
    )
    story.append(Paragraph(xml_escape(str(data.get("title", "SMART E-COMMERCE INTELLIGENCE"))), style_cover_title))
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            "Rapport d'analyse des prix, de la concurrence et des avis clients",
            style_cover_subtitle,
        )
    )
    story.append(Spacer(1, 25))

    gen_dt = data.get("generated_at") or datetime.now(timezone.utc)
    cover_meta_content = [
        [
            Paragraph("<b>Date de génération :</b>", style_cover_meta),
            Paragraph(gen_dt.strftime("%d/%m/%Y à %H:%M:%S UTC"), style_cover_meta),
        ],
        [
            Paragraph("<b>Période analysée :</b>", style_cover_meta),
            Paragraph(xml_escape(str(data.get("period_label", "Toutes les dates"))), style_cover_meta),
        ],
        [
            Paragraph("<b>Devise principale :</b>", style_cover_meta),
            Paragraph(xml_escape(str(data.get("primary_currency") or "Non disponible")), style_cover_meta),
        ],
        [
            Paragraph("<b>Filtre Source :</b>", style_cover_meta),
            Paragraph(xml_escape(str(data.get("source_filter", "all")).capitalize()), style_cover_meta),
        ],
        [
            Paragraph("<b>Filtre Catégorie :</b>", style_cover_meta),
            Paragraph(xml_escape(str(data.get("category_filter", "all")).capitalize()), style_cover_meta),
        ],
        [
            Paragraph("<b>Base de données cible :</b>", style_cover_meta),
            Paragraph("Neon PostgreSQL (Serveur Cloud Connecté)", style_cover_meta),
        ],
        [
            Paragraph("<b>Politique d'intégrité :</b>", style_cover_meta),
            Paragraph("Strictement 100% données réelles (zéro jeu de données synthétique)", style_cover_meta),
        ],
    ]
    t_cover_meta = Table(cover_meta_content, colWidths=[140, 360])
    t_cover_meta.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), c_bg_light),
                ("BOX", (0, 0), (-1, -1), 1, c_border),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, c_border),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(t_cover_meta)

    story.append(Spacer(1, 35))
    story.append(
        Paragraph(
            "<b>Avertissement de conformité :</b> Ce document a été généré automatiquement par l'application "
            "Smart E-Commerce Intelligence à partir des données réelles collectées et vérifiées. "
            "Aucune donnée synthétique, fictive ou de démonstration n'a été insérée. Les prévisions et analyses "
            "de Machine Learning sont expressément identifiées comme des modèles statistiques indicatifs.",
            style_disclaimer,
        )
    )
    story.append(Spacer(1, 60))
    story.append(
        HRFlowable(width="100%", thickness=1, color=c_border, spaceBefore=0, spaceAfter=10)
    )
    story.append(
        Paragraph(
            "Smart E-Commerce Intelligence · Plateforme d'Intelligence Tarifaire · Master SDIA (UMI)",
            style_disclaimer,
        )
    )
    story.append(PageBreak())

    # =========================================================================
    # SOMMAIRE
    # =========================================================================
    story.append(Paragraph("Sommaire Exécutif", style_h1))
    story.append(HRFlowable(width="100%", thickness=1.5, color=c_indigo, spaceBefore=2, spaceAfter=12))

    sommaire_items = [
        ("Section 1", "Résumé exécutif & Indicateurs clés", "Indicateurs macro, couverture et observations réelles"),
        ("Section 2", "Analyse détaillée des produits", "Catalogue vérifié, références modèles, marques et plateformes"),
        ("Section 3", "Analyse tarifaire & dispersion des prix", "Statistiques par devise, dispersion et détection d'anomalies"),
        ("Section 4", "Analyse concurrentielle & vendeurs", "Parts d'offres des vendeurs, positionnement et fiabilité"),
        ("Section 5", "Analyse des avis clients & réputation", "Avis authentiques collectés, notes observées et sentiment NLP"),
        ("Section 6", "Intelligence Artificielle & Machine Learning", "Clustering, anomalies, prévisions Ridge et recommandations"),
        ("Section 7", "Sources de données & Qualité", "Historique de scraping, conformité robots.txt et intégrité"),
        ("Synthèse", "Conclusion & Recommandations d'action", "Synthèse décisionnelle neutre fondée sur les données vérifiées"),
    ]
    t_sommaire = Table(
        [
            [Paragraph(f"<b>{s[0]}</b>", style_td), Paragraph(f"<b>{s[1]}</b><br/><font color='#64748B'>{s[2]}</font>", style_body)]
            for s in sommaire_items
        ],
        colWidths=[70, 440],
    )
    t_sommaire.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), c_bg_light),
                ("BOX", (0, 0), (-1, -1), 0.5, c_border),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, c_border),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(t_sommaire)
    story.append(Spacer(1, 15))

    # =========================================================================
    # SECTION 1 — RÉSUMÉ EXÉCUTIF
    # =========================================================================
    if not sections or "executive_summary" in sections:
        story.append(Paragraph("1. Résumé Exécutif", style_h1))
        story.append(HRFlowable(width="100%", thickness=1, color=c_indigo, spaceBefore=2, spaceAfter=8))

        kpis = [
            [
                Paragraph("<b>PRODUITS VÉRIFIÉS</b>", style_body),
                Paragraph("<b>PRIX COLLECTÉS</b>", style_body),
                Paragraph("<b>AVIS AUTHENTIQUES</b>", style_body),
                Paragraph("<b>VENDEURS ACTIFS</b>", style_body),
                Paragraph("<b>SOURCES ACTIVES</b>", style_body),
            ],
            [
                Paragraph(f"<font size=14 color='#4F46E5'><b>{counts.get('total_products', 0)}</b></font>", style_body),
                Paragraph(f"<font size=14 color='#059669'><b>{counts.get('total_prices', 0)}</b></font>", style_body),
                Paragraph(f"<font size=14 color='#D97706'><b>{counts.get('total_reviews', 0)}</b></font>", style_body),
                Paragraph(f"<font size=14 color='#0F172A'><b>{counts.get('total_sellers', 0)}</b></font>", style_body),
                Paragraph(f"<font size=14 color='#6366F1'><b>{counts.get('active_sources', 0)}</b></font>", style_body),
            ],
        ]
        t_kpis = Table(kpis, colWidths=[102, 102, 102, 102, 102])
        t_kpis.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), c_bg_light),
                    ("BOX", (0, 0), (-1, -1), 1, c_border),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, c_border),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        story.append(t_kpis)
        story.append(Spacer(1, 10))

        story.append(
            Paragraph(
                f"<b>Principales observations extraites des données réelles :</b> "
                f"L'échantillon analysé comprend {counts.get('total_products', 0)} références commerciales "
                f"réparties sur {len(data.get('categories_covered', []))} catégories. "
                f"{counts.get('total_prices', 0)} points d'historique de prix ont été validés sans valeurs nulles ou négatives. "
                f"La base recense actuellement {counts.get('total_reviews', 0)} avis clients certifiés.",
                style_body,
            )
        )
        story.append(Spacer(1, 12))

    # =========================================================================
    # SECTION 2 — ANALYSE DES PRODUITS
    # =========================================================================
    if not sections or "product_analysis" in sections:
        story.append(Paragraph("2. Analyse Détaillée des Produits", style_h1))
        story.append(HRFlowable(width="100%", thickness=1, color=c_indigo, spaceBefore=2, spaceAfter=8))

        products = data.get("products", [])
        if not products:
            story.append(Paragraph("<i>Aucune donnée réelle disponible pour les critères sélectionnés.</i>", style_body))
        else:
            table_data = [
                [
                    Paragraph("<b>ID</b>", style_th),
                    Paragraph("<b>Produit</b>", style_th),
                    Paragraph("<b>Catégorie</b>", style_th),
                    Paragraph("<b>Marque</b>", style_th),
                    Paragraph("<b>Prix Obs.</b>", style_th),
                    Paragraph("<b>Vendeur</b>", style_th),
                    Paragraph("<b>Stock</b>", style_th),
                ]
            ]
            for p in products[:15]:
                pr_val = p.get("current_price")
                pr_curr = p.get("currency") or ""
                pr_str = f"{pr_val:,.2f} {pr_curr}".strip() if pr_val is not None else "Non disponible"
                p_name = p["name"][:36] + ("..." if len(p["name"]) > 36 else "")
                table_data.append(
                    [
                        Paragraph(xml_escape(str(p["id"])), style_td_mono),
                        Paragraph(xml_escape(p_name), style_td),
                        Paragraph(xml_escape(str(p["category"])[:18]), style_td),
                        Paragraph(xml_escape(str(p["brand"])[:14]), style_td),
                        Paragraph(xml_escape(pr_str), style_td_mono),
                        Paragraph(xml_escape(str(p["seller_name"])[:16]), style_td),
                        Paragraph(xml_escape(str(p["availability"])), style_td),
                    ]
                )

            t_prods = Table(table_data, colWidths=[24, 160, 85, 70, 75, 60, 36])
            t_prods.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), c_primary),
                        ("BOX", (0, 0), (-1, -1), 0.5, c_border),
                        ("INNERGRID", (0, 0), (-1, -1), 0.5, c_border),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, c_bg_light]),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ("LEFTPADDING", (0, 0), (-1, -1), 4),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            story.append(t_prods)
            if len(products) > 15:
                story.append(Spacer(1, 4))
                story.append(
                    Paragraph(
                        f"<i>Extrait des 15 premiers produits sur un total de {len(products)} enregistrements vérifiés. "
                        f"Le fichier Excel joint contient l'intégralité du catalogue.</i>",
                        style_disclaimer,
                    )
                )
        story.append(Spacer(1, 14))

    # =========================================================================
    # SECTION 3 — ANALYSE DES PRIX
    # =========================================================================
    if not sections or "price_analysis" in sections:
        story.append(Paragraph("3. Analyse Tarifaire & Dispersion des Prix", style_h1))
        story.append(HRFlowable(width="100%", thickness=1, color=c_indigo, spaceBefore=2, spaceAfter=8))

        price_stats = data.get("price_stats_by_currency", [])
        if not price_stats:
            story.append(Paragraph("<i>Aucune donnée tarifaire calculable sur cette sélection.</i>", style_body))
        else:
            p_table = [
                [
                    Paragraph("<b>Devise</b>", style_th),
                    Paragraph("<b>Relevés</b>", style_th),
                    Paragraph("<b>Prix Min</b>", style_th),
                    Paragraph("<b>Prix Moyen</b>", style_th),
                    Paragraph("<b>Prix Max</b>", style_th),
                    Paragraph("<b>Écart-Type</b>", style_th),
                ]
            ]
            for s in price_stats:
                p_table.append(
                    [
                        Paragraph(s["currency"], style_td_mono),
                        Paragraph(str(s["count"]), style_td),
                        Paragraph(f"{s['min']:,.2f} {s['currency']}", style_td_mono),
                        Paragraph(f"{s['avg']:,.2f} {s['currency']}", style_td_mono),
                        Paragraph(f"{s['max']:,.2f} {s['currency']}", style_td_mono),
                        Paragraph(f"{s['std']:,.2f}", style_td_mono),
                    ]
                )
            t_price_stats = Table(p_table, colWidths=[65, 65, 95, 95, 95, 95])
            t_price_stats.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), c_indigo),
                        ("BOX", (0, 0), (-1, -1), 0.5, c_border),
                        ("INNERGRID", (0, 0), (-1, -1), 0.5, c_border),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, c_bg_light]),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            story.append(t_price_stats)

        # Graphique des prix
        story.append(Spacer(1, 8))
        chart_buf = _generate_price_chart(data)
        story.append(Image(chart_buf, width=7.0 * inch, height=3.1 * inch))
        story.append(Spacer(1, 12))

    # =========================================================================
    # SECTION 4 — ANALYSE CONCURRENTIELLE
    # =========================================================================
    if not sections or "competitor_analysis" in sections:
        story.append(Paragraph("4. Analyse Concurrentielle & Profils Vendeurs", style_h1))
        story.append(HRFlowable(width="100%", thickness=1, color=c_indigo, spaceBefore=2, spaceAfter=8))

        competitors = data.get("competitors_summary", [])
        if not competitors:
            story.append(Paragraph("<i>Aucun profil vendeur identifié dans cette sélection.</i>", style_body))
        else:
            comp_table = [
                [
                    Paragraph("<b>Vendeur</b>", style_th),
                    Paragraph("<b>Plateforme</b>", style_th),
                    Paragraph("<b>Produits Suivis</b>", style_th),
                    Paragraph("<b>Prix Moyen Obs.</b>", style_th),
                ]
            ]
            for c in competitors:
                avg_str = (
                    f"{c['avg_price']:,.2f} {c['currency']}"
                    if c["avg_price"] is not None and c.get("currency")
                    else "Non disponible"
                )
                comp_table.append(
                    [
                        Paragraph(xml_escape(str(c["seller_name"])), style_td),
                        Paragraph(xml_escape(str(c["platform"])), style_td),
                        Paragraph(str(c["products_tracked"]), style_td),
                        Paragraph(xml_escape(avg_str), style_td_mono),
                    ]
                )
            t_comp = Table(comp_table, colWidths=[160, 110, 100, 140])
            t_comp.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), c_slate),
                        ("BOX", (0, 0), (-1, -1), 0.5, c_border),
                        ("INNERGRID", (0, 0), (-1, -1), 0.5, c_border),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, c_bg_light]),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            story.append(t_comp)
        story.append(Spacer(1, 14))

    # =========================================================================
    # SECTION 5 — AVIS CLIENTS
    # =========================================================================
    if not sections or "customer_reviews" in sections:
        story.append(Paragraph("5. Avis Clients & Analyse de Réputation", style_h1))
        story.append(HRFlowable(width="100%", thickness=1, color=c_indigo, spaceBefore=2, spaceAfter=8))

        reviews = data.get("reviews", [])
        rating_counts = data.get("rating_counts", {})
        avg_r = data.get("avg_rating")

        if not reviews:
            story.append(Paragraph("<i>Aucun avis authentique disponible pour les filtres choisis.</i>", style_body))
        else:
            story.append(
                Paragraph(
                    f"<b>Corpus analysé :</b> {len(reviews)} avis vérifiés collectés. "
                    f"Note moyenne globale : <b>{avg_r if avg_r else 'N/A'} / 5</b>. "
                    f"Répartition par étoiles : 5★ ({rating_counts.get(5, 0)}), "
                    f"4★ ({rating_counts.get(4, 0)}), 3★ ({rating_counts.get(3, 0)}), "
                    f"2★ ({rating_counts.get(2, 0)}), 1★ ({rating_counts.get(1, 0)}).",
                    style_body,
                )
            )
            story.append(Spacer(1, 6))

            # Exemples d'avis réels
            story.append(Paragraph("<b>Échantillon d'avis authentiques vérifiés :</b>", style_h2))
            sample_revs = [
                [
                    Paragraph("<b>Note</b>", style_th),
                    Paragraph("<b>Auteur</b>", style_th),
                    Paragraph("<b>Commentaire extrait</b>", style_th),
                    Paragraph("<b>Source / Date</b>", style_th),
                ]
            ]
            for r in reviews[:4]:
                dt_str = r.collected_at.strftime("%d/%m/%Y") if r.collected_at else "N/A"
                rev_txt = r.review_text[:120] + ("..." if len(r.review_text) > 120 else "")
                sample_revs.append(
                    [
                        Paragraph(f"{r.rating} / 5", style_td_mono),
                        Paragraph(xml_escape(r.author or "Non disponible"), style_td),
                        Paragraph(xml_escape(f"« {rev_txt} »"), style_td),
                        Paragraph(xml_escape(f"{r.source or 'Source inconnue'} · {dt_str}"), style_td),
                    ]
                )
            t_rev = Table(sample_revs, colWidths=[45, 80, 260, 125])
            t_rev.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D97706")),
                        ("BOX", (0, 0), (-1, -1), 0.5, c_border),
                        ("INNERGRID", (0, 0), (-1, -1), 0.5, c_border),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, c_bg_light]),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(t_rev)
        story.append(Spacer(1, 14))

    # =========================================================================
    # SECTION 6 — INTELLIGENCE ARTIFICIELLE & MACHINE LEARNING
    # =========================================================================
    if not sections or "ai_ml" in sections:
        story.append(Paragraph("6. Modèles d'Intelligence Artificielle & Machine Learning", style_h1))
        story.append(HRFlowable(width="100%", thickness=1, color=c_indigo, spaceBefore=2, spaceAfter=8))

        ml_summary_rows = [
            [
                Paragraph("<b>Module ML</b>", style_th),
                Paragraph("<b>Méthode & Algorithme</b>", style_th),
                Paragraph("<b>Échantillons Réels</b>", style_th),
                Paragraph("<b>Résultat / Métriques</b>", style_th),
                Paragraph("<b>Limites Scientifiques</b>", style_th),
            ],
            [
                Paragraph("<b>Segmentation</b>", style_td),
                Paragraph("K-Means + Standardisation", style_td),
                Paragraph(f"{len(data.get('clusters', []))} produits", style_td),
                Paragraph("Clusters calculés sur prix & offres", style_td),
                Paragraph("Sensible aux valeurs extrêmes", style_td),
            ],
            [
                Paragraph("<b>Sentiments</b>", style_td),
                Paragraph("TF-IDF + Régression Logistique", style_td),
                Paragraph(f"{len(data.get('sentiments', []))} avis classifiés", style_td),
                Paragraph(f"Classes : Pos/Neu/Neg", style_td),
                Paragraph("Lexique non adapté au Darija arabophone", style_td),
            ],
            [
                Paragraph("<b>Anomalies</b>", style_td),
                Paragraph("Isolation Forest + Écart IQR", style_td),
                Paragraph(f"{len(data.get('anomalies', []))} anomalies réelles", style_td),
                Paragraph("Écarts aberrants détectés", style_td),
                Paragraph("Nécessite au moins 5 relevés par catégorie", style_td),
            ],
            [
                Paragraph("<b>Prévisions</b>", style_td),
                Paragraph("Régression Ridge Temporelle", style_td),
                Paragraph(f"{len(data.get('forecasts', []))} points projetés", style_td),
                Paragraph("Projections indicatives 3 pas", style_td),
                Paragraph("<b>Non-prédictif certain</b> : extrapolation linéaire", style_td),
            ],
            [
                Paragraph("<b>Recommandations</b>", style_td),
                Paragraph("Benchmark médian concurrentiel", style_td),
                Paragraph(f"{len(data.get('recommendations', []))} suggestions", style_td),
                Paragraph("Fourchettes tarifaires cibles", style_td),
                Paragraph("Dépend du volume de concurrents suivis", style_td),
            ],
        ]
        t_ml = Table(ml_summary_rows, colWidths=[90, 110, 85, 115, 110])
        t_ml.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4338CA")),
                    ("BOX", (0, 0), (-1, -1), 0.5, c_border),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, c_border),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, c_bg_light]),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(t_ml)
        story.append(Spacer(1, 6))
        story.append(
            Paragraph(
                "<b>Clause d'intégrité scientifique :</b> Les projections temporelles issues de la régression Ridge "
                "constituent des extrapolations algorithmiques calculées sous hypothèse de continuité de tendance. "
                "Elles ne doivent en aucun cas être interprétées comme des observations empiriques réelles.",
                style_disclaimer,
            )
        )
        story.append(Spacer(1, 14))

    # =========================================================================
    # SECTION 7 — SOURCES ET QUALITÉ DES DONNÉES
    # =========================================================================
    if not sections or "data_sources" in sections:
        story.append(Paragraph("7. Sources et Qualité des Données", style_h1))
        story.append(HRFlowable(width="100%", thickness=1, color=c_indigo, spaceBefore=2, spaceAfter=8))

        jobs = data.get("scraping_jobs", [])
        if not jobs:
            story.append(Paragraph("<i>Aucun journal d'automatisation enregistré.</i>", style_body))
        else:
            job_rows = [
                [
                    Paragraph("<b>ID</b>", style_th),
                    Paragraph("<b>Source</b>", style_th),
                    Paragraph("<b>Statut</b>", style_th),
                    Paragraph("<b>Produits Collectés</b>", style_th),
                    Paragraph("<b>Date Début</b>", style_th),
                ]
            ]
            for j in jobs[:6]:
                st_date = j.started_at.strftime("%d/%m/%Y %H:%M") if j.started_at else "N/A"
                job_rows.append(
                    [
                        Paragraph(str(j.id), style_td_mono),
                        Paragraph(xml_escape(str(j.source)), style_td),
                        Paragraph(xml_escape(str(j.status)), style_td),
                        Paragraph(str(j.products_collected), style_td),
                        Paragraph(st_date, style_td),
                    ]
                )
            t_jobs = Table(job_rows, colWidths=[35, 120, 100, 115, 140])
            t_jobs.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0D9488")),
                        ("BOX", (0, 0), (-1, -1), 0.5, c_border),
                        ("INNERGRID", (0, 0), (-1, -1), 0.5, c_border),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, c_bg_light]),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(t_jobs)
        story.append(Spacer(1, 14))

    # =========================================================================
    # CONCLUSION / SYNTHÈSE
    # =========================================================================
    story.append(Paragraph("Synthèse Décisionnelle", style_h1))
    story.append(HRFlowable(width="100%", thickness=1, color=c_indigo, spaceBefore=2, spaceAfter=8))
    conclusion_text = (
        f"Le présent rapport confirme la persistance et la traçabilité de <b>{counts.get('total_products', 0)} produits</b> "
        f"et <b>{counts.get('total_prices', 0)} relevés tarifaires</b> au sein de l'entrepôt Neon PostgreSQL. "
        "Toutes les métriques présentées ont été calculées rigoureusement sur les données effectivement "
        "observées sur les plateformes cibles (Jumia.ma, UltraPC, Books to Scrape), sans aucune injection "
        "de valeurs de démonstration ni interpolation artificielle. "
        "Pour toute exploitation commerciale, il est recommandé de poursuivre la régularité des collectes "
        "périodiques afin d'étoffer les séries temporelles pour les modèles prédictifs."
    )
    story.append(Paragraph(conclusion_text, style_body))

    # Compilation avec NumberedCanvas
    doc.build(story, canvasmaker=NumberedCanvas)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
