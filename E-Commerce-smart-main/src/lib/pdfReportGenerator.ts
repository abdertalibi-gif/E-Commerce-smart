import jsPDF from 'jspdf';
import autoTable from 'jspdf-autotable';
import type {
  CompetitorProfile,
  CustomerReview,
  LiveDataSourceItem,
  PriceComparisonEntry,
  Product,
  ScrapingJobRecord,
} from '../types';
import type { DashboardSummary } from '../services/intelligenceService';

export interface FullReportData {
  summary: DashboardSummary | null;
  products: Product[];
  competitors: CompetitorProfile[];
  comparisons: PriceComparisonEntry[];
  reviews: CustomerReview[];
  sources?: LiveDataSourceItem[];
  jobs?: ScrapingJobRecord[];
  generatedAt?: string;
}

export function generateComprehensivePdfReport(data: FullReportData): void {
  const doc = new jsPDF({
    orientation: 'portrait',
    unit: 'mm',
    format: 'a4',
  });

  const primaryColor: [number, number, number] = [79, 70, 229]; // #4F46E5 Indigo
  const secondaryColor: [number, number, number] = [13, 148, 136]; // #0D9488 Teal
  const darkTextColor: [number, number, number] = [15, 23, 42]; // Slate-900
  const mutedTextColor: [number, number, number] = [100, 116, 139]; // Slate-500
  const lightBgColor: [number, number, number] = [248, 250, 252]; // Slate-50

  const now = new Date();
  const dateFormatted = now.toLocaleDateString('fr-FR', {
    day: '2-digit',
    month: 'long',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });

  // --- HEADER DE GARDE / EN-TÊTE ---
  // Bandeau supérieur
  doc.setFillColor(...primaryColor);
  doc.rect(0, 0, 210, 32, 'F');

  // Accent bandeau
  doc.setFillColor(...secondaryColor);
  doc.rect(0, 32, 210, 2.5, 'F');

  // Titre principal
  doc.setTextColor(255, 255, 255);
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(16);
  doc.text('SMART E-COMMERCE INTELLIGENCE', 14, 13);

  // Sous-titre
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(9.5);
  doc.text('Rapport Exhaustif de Veille Marché, Prix & Corpus Avis Clients', 14, 20);
  doc.text('Master SDIA — Faculté des Sciences de Meknès · Université Moulay Ismaïl', 14, 26);

  // Métadonnées d'export (droite)
  const primaryCurr = data.summary?.primaryCurrency || 'Multi-devises';
  const dbSourceLabel = data.summary?.sourceLabel || 'Base de données non vérifiée';
  doc.setFontSize(8);
  doc.text(`Généré le : ${dateFormatted}`, 196, 13, { align: 'right' });
  doc.text(`Source : ${dbSourceLabel}`, 196, 19, { align: 'right' });
  doc.text(`Devise principale : ${primaryCurr}`, 196, 25, { align: 'right' });

  let currentY = 42;

  // --- 1. SYNTHÈSE GLOBALE & INDICATEURS CLÉS (KPIs) ---
  doc.setTextColor(...darkTextColor);
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(12);
  doc.text('1. Synthèse Globale & Indicateurs Clés du Marché', 14, currentY);
  currentY += 5;

  const totalProds = data.products.length;
  const totalComp = data.competitors.length;
  const totalReviews = data.reviews.length;
  const totalComparisons = data.comparisons.length;
  const pricedProducts = data.products.filter(
    (p) =>
      p.currentPrice !== null &&
      (!data.summary?.primaryCurrency || p.currency === data.summary.primaryCurrency)
  );
  const avgPrice =
    data.summary?.avgPriceMad ??
    (pricedProducts.length > 0
      ? pricedProducts.reduce((acc, p) => acc + (p.currentPrice as number), 0) /
        pricedProducts.length
      : null);

  const kpis = [
    ['Références Produits', `${totalProds}`],
    ['Concurrents Suivis', `${totalComp}`],
    ['Avis Clients Réels', `${totalReviews}`],
    ['Paires Comparatives', `${totalComparisons}`],
    [
      `Prix Moyen (${primaryCurr})`,
      avgPrice !== null ? `${avgPrice.toFixed(2)} ${primaryCurr}` : 'Données indisponibles',
    ],
    ['Statut Base de Données', dbSourceLabel],
  ];

  autoTable(doc, {
    startY: currentY,
    head: [['Métrique Clé', 'Valeur Observée (LIVE)']],
    body: kpis,
    theme: 'striped',
    headStyles: {
      fillColor: primaryColor,
      textColor: 255,
      fontStyle: 'bold',
      fontSize: 9,
    },
    styles: {
      fontSize: 8.5,
      cellPadding: 2.2,
      textColor: darkTextColor,
    },
    alternateRowStyles: {
      fillColor: lightBgColor,
    },
    margin: { left: 14, right: 14 },
  });

  currentY = (doc as unknown as { lastAutoTable: { finalY: number } }).lastAutoTable.finalY + 9;

  // --- 2. RÉPARTITION PAR PLATEFORME & VENDEURS ---
  if (currentY > 230) {
    doc.addPage();
    currentY = 20;
  }

  doc.setTextColor(...darkTextColor);
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(12);
  doc.text('2. Profils des Vendeurs & Benchmark Concurrentiel', 14, currentY);
  currentY += 5;

  const competitorRows = data.competitors.map((c) => [
    c.sellerName,
    c.platform,
    `${c.productsTracked}`,
    c.avgPriceMad !== null
      ? `${c.avgPriceMad.toFixed(2)} ${c.currency ?? ''}`.trim()
      : 'Données indisponibles',
    c.priceIndexVsMarket !== null ? `${c.priceIndexVsMarket}%` : 'Non disponible',
    c.avgRating ? `${c.avgRating.toFixed(1)} / 5` : 'Non disponible',
    c.positioning,
  ]);

  if (competitorRows.length > 0) {
    autoTable(doc, {
      startY: currentY,
      head: [['Vendeur', 'Plateforme', 'Produits', 'Prix Moyen', 'Indice Prix', 'Note Moy.', 'Positionnement']],
      body: competitorRows,
      theme: 'grid',
      headStyles: {
        fillColor: secondaryColor,
        textColor: 255,
        fontStyle: 'bold',
        fontSize: 8.5,
      },
      styles: {
        fontSize: 8,
        cellPadding: 2,
        textColor: darkTextColor,
      },
      margin: { left: 14, right: 14 },
    });
    currentY = (doc as unknown as { lastAutoTable: { finalY: number } }).lastAutoTable.finalY + 9;
  }

  // --- 3. MATRICE DE COMPARAISON DES PRIX ---
  if (data.comparisons.length > 0) {
    if (currentY > 220) {
      doc.addPage();
      currentY = 20;
    }

    doc.setTextColor(...darkTextColor);
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(12);
    doc.text('3. Matrice de Comparaison des Prix Inter-Plateformes', 14, currentY);
    currentY += 5;

    const compRows = data.comparisons.slice(0, 15).map((comp) => [
      comp.modelRef,
      comp.productName.length > 35 ? comp.productName.slice(0, 32) + '...' : comp.productName,
      comp.cheapestPlatform || 'N/A',
      comp.minPrice !== null
        ? `${comp.minPrice.toFixed(2)} ${comp.currency ?? ''}`.trim()
        : 'Données indisponibles',
      comp.maxPrice !== null
        ? `${comp.maxPrice.toFixed(2)} ${comp.currency ?? ''}`.trim()
        : 'Données indisponibles',
      comp.spreadAmount !== null && comp.spreadPct !== null
        ? `${comp.spreadAmount.toFixed(2)} ${comp.currency ?? ''} (${comp.spreadPct.toFixed(1)}%)`.trim()
        : 'Données indisponibles',
    ]);

    autoTable(doc, {
      startY: currentY,
      head: [['Modèle / SKU', 'Produit', 'Moins Cher', 'Prix Min', 'Prix Max', 'Écart Observé']],
      body: compRows,
      theme: 'grid',
      headStyles: {
        fillColor: primaryColor,
        textColor: 255,
        fontStyle: 'bold',
        fontSize: 8,
      },
      styles: {
        fontSize: 7.5,
        cellPadding: 1.8,
        textColor: darkTextColor,
      },
      margin: { left: 14, right: 14 },
    });
    currentY = (doc as unknown as { lastAutoTable: { finalY: number } }).lastAutoTable.finalY + 9;
  }

  // --- 4. CATALOGUE DES PRODUITS NORMALISÉ & VÉRIFIÉ (PAGINÉ) ---
  doc.addPage();
  currentY = 20;

  doc.setTextColor(...darkTextColor);
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(12);
  doc.text('4. Catalogue des Produits Collectés & Vérifiés (LIVE)', 14, currentY);
  currentY += 5;

  const productRows = data.products.map((p) => [
    p.sku || p.modelRef,
    p.name.length > 38 ? p.name.slice(0, 35) + '...' : p.name,
    p.brand || 'N/A',
    p.category || 'N/A',
    p.platform || 'N/A',
    p.seller || 'N/A',
    p.currentPrice !== null
      ? `${p.currentPrice.toFixed(2)} ${p.currency || 'Devise non précisée'}`
      : 'Données indisponibles',
    p.verificationStatus === 'verified' ? 'Vérifié' : 'Non vérifié',
    p.collectedAt ? p.collectedAt.slice(0, 10) : 'N/A',
  ]);

  autoTable(doc, {
    startY: currentY,
    head: [['SKU / Ref', 'Produit', 'Marque', 'Catégorie', 'Plateforme', 'Vendeur', 'Prix', 'Statut', 'Date']],
    body: productRows,
    theme: 'striped',
    headStyles: {
      fillColor: primaryColor,
      textColor: 255,
      fontStyle: 'bold',
      fontSize: 8,
    },
    styles: {
      fontSize: 7,
      cellPadding: 1.8,
      textColor: darkTextColor,
    },
    alternateRowStyles: {
      fillColor: lightBgColor,
    },
    margin: { left: 14, right: 14 },
  });

  currentY = (doc as unknown as { lastAutoTable: { finalY: number } }).lastAutoTable.finalY + 9;

  // --- 5. CORPUS DES AVIS CLIENTS & ANALYSE DU SENTIMENT ---
  if (data.reviews.length > 0) {
    if (currentY > 210) {
      doc.addPage();
      currentY = 20;
    }

    doc.setTextColor(...darkTextColor);
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(12);
    doc.text('5. Corpus des Avis Clients Vérifiés & Retours d\'Expérience', 14, currentY);
    currentY += 5;

    const reviewRows = data.reviews.slice(0, 25).map((r) => [
      r.productName.length > 28 ? r.productName.slice(0, 25) + '...' : r.productName,
      r.author || 'Client',
      `${r.rating} / 5`,
      r.text.length > 70 ? r.text.slice(0, 67) + '...' : r.text,
      r.platform,
      r.verificationStatus === 'verified' ? 'Achat vérifié' : 'Non vérifié',
      r.date ? r.date.slice(0, 10) : 'N/A',
    ]);

    autoTable(doc, {
      startY: currentY,
      head: [['Produit', 'Auteur', 'Note', 'Commentaire Client', 'Plateforme', 'Achat', 'Date']],
      body: reviewRows,
      theme: 'grid',
      headStyles: {
        fillColor: secondaryColor,
        textColor: 255,
        fontStyle: 'bold',
        fontSize: 8,
      },
      styles: {
        fontSize: 7.5,
        cellPadding: 2,
        textColor: darkTextColor,
      },
      margin: { left: 14, right: 14 },
    });
    currentY = (doc as unknown as { lastAutoTable: { finalY: number } }).lastAutoTable.finalY + 9;
  }

  // --- 6. ÉTAT DES SOURCES DE SCRAPING & AUDIT CONFORMITÉ ---
  if (data.sources && data.sources.length > 0) {
    if (currentY > 220) {
      doc.addPage();
      currentY = 20;
    }

    doc.setTextColor(...darkTextColor);
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(12);
    doc.text('6. État des Collecteurs & Conformité Robots.txt', 14, currentY);
    currentY += 5;

    const srcRows = data.sources.map((s) => [
      s.name,
      s.platform,
      s.scraperMode,
      s.connectionStatus === 'ready' || s.connectionStatus === 'configured'
        ? 'Opérationnel'
        : s.connectionStatus,
      `${s.productsScraped}`,
      s.automationPolicy.length > 60 ? s.automationPolicy.slice(0, 57) + '...' : s.automationPolicy,
    ]);

    autoTable(doc, {
      startY: currentY,
      head: [['Source', 'Plateforme', 'Mode Scraper', 'Statut', 'Collectés', 'Politique Robots.txt']],
      body: srcRows,
      theme: 'striped',
      headStyles: {
        fillColor: primaryColor,
        textColor: 255,
        fontStyle: 'bold',
        fontSize: 8,
      },
      styles: {
        fontSize: 7.5,
        cellPadding: 2,
        textColor: darkTextColor,
      },
      alternateRowStyles: {
        fillColor: lightBgColor,
      },
      margin: { left: 14, right: 14 },
    });
  }

  // --- FOOTER SUR TOUTES LES PAGES (PAGINATION) ---
  const totalPages = doc.getNumberOfPages();
  for (let i = 1; i <= totalPages; i++) {
    doc.setPage(i);
    doc.setDrawColor(226, 232, 240); // Slate-200
    doc.line(14, 287, 196, 287);

    doc.setFont('helvetica', 'normal');
    doc.setFontSize(8);
    doc.setTextColor(...mutedTextColor);
    doc.text(
      'Smart E-Commerce Intelligence · Plateforme Académique Master SDIA · Confidentiel',
      14,
      292
    );
    doc.text(`Page ${i} sur ${totalPages}`, 196, 292, { align: 'right' });
  }

  // Téléchargement du fichier PDF
  const filename = `Rapport_Complet_ECommerce_LIVE_${now.toISOString().slice(0, 10)}.pdf`;
  doc.save(filename);
}
