import type { Language, PageId } from '../types';

export const PAGE_META: Record<
  PageId,
  {
    fr: { title: string; subtitle: string; navLabel: string };
    en: { title: string; subtitle: string; navLabel: string };
  }
> = {
  overview: {
    fr: {
      title: 'Vue d’ensemble',
      subtitle: 'Synthèse exécutive des prix, vendeurs et avis réels stockés dans Neon PostgreSQL',
      navLabel: 'Overview',
    },
    en: {
      title: 'Dashboard Overview',
      subtitle: 'Executive summary of verified prices, sellers, and reviews stored in Neon PostgreSQL',
      navLabel: 'Overview',
    },
  },
  products: {
    fr: {
      title: 'Product Intelligence',
      subtitle: 'Catalogue normalisé des références collectées sur Amazon, Jumia et partenaires',
      navLabel: 'Products',
    },
    en: {
      title: 'Product Intelligence',
      subtitle: 'Normalized catalog of tracked SKUs across Amazon, Jumia, and authorized sources',
      navLabel: 'Products',
    },
  },
  comparison: {
    fr: {
      title: 'Comparaison des Prix',
      subtitle: 'Comparaison stricte à référence et caractéristiques techniques équivalentes',
      navLabel: 'Price Comparison',
    },
    en: {
      title: 'Price Comparison',
      subtitle: 'Strict SKU-matched cross-platform price comparison on equivalent specs',
      navLabel: 'Price Comparison',
    },
  },
  competitors: {
    fr: {
      title: 'Analyse Concurrentielle',
      subtitle: 'Positionnement prix, notes moyennes et couverture catégorielle des vendeurs',
      navLabel: 'Competitors',
    },
    en: {
      title: 'Competitor Analysis',
      subtitle: 'Seller price indexing, customer rating benchmarks, and category coverage',
      navLabel: 'Competitors',
    },
  },
  trends: {
    fr: {
      title: 'Tendances du Marché',
      subtitle: 'Dynamique temporelle des prix, intérêt produit et volatilité par catégorie',
      navLabel: 'Market Intelligence',
    },
    en: {
      title: 'Market Trends',
      subtitle: 'Temporal price movements, product demand signals, and category volatility',
      navLabel: 'Market Intelligence',
    },
  },
  reviews: {
    fr: {
      title: 'Avis Clients',
      subtitle: 'Exploration multi-plateforme des retours vérifiés et filtrage par note',
      navLabel: 'Customer Reviews',
    },
    en: {
      title: 'Customer Reviews',
      subtitle: 'Cross-platform customer review explorer with rating and product filters',
      navLabel: 'Customer Reviews',
    },
  },
  sentiment: {
    fr: {
      title: 'Analyse des Sentiments',
      subtitle: 'Distribution de polarité NLP (TF-IDF + Logistic Regression) sur les avis réels',
      navLabel: 'Sentiment Analysis',
    },
    en: {
      title: 'Sentiment Analysis',
      subtitle: 'NLP polarity distribution (TF-IDF + Logistic Regression) on verified customer reviews',
      navLabel: 'Sentiment Analysis',
    },
  },
  'ai-insights': {
    fr: {
      title: 'AI Insights & Modèles ML',
      subtitle: 'Prévisions, anomalies, clustering et recommandations exécutés sur données SQL vérifiées',
      navLabel: 'AI Insights',
    },
    en: {
      title: 'AI Insights & ML Models',
      subtitle: 'Forecasting, anomaly detection, clustering, and recommendations on verified SQL data',
      navLabel: 'AI Insights',
    },
  },
  monitoring: {
    fr: {
      title: 'Suivi & Alertes Prix',
      subtitle: 'Règles de surveillance tarifaire, seuils de variation et historique des alertes',
      navLabel: 'Price Monitoring',
    },
    en: {
      title: 'Price Monitoring',
      subtitle: 'Price tracking rules, threshold alerts, and historical change log',
      navLabel: 'Price Monitoring',
    },
  },
  sources: {
    fr: {
      title: 'Sources de Données',
      subtitle: 'État des connecteurs Amazon, Jumia et plateformes autorisées (Partie 2)',
      navLabel: 'Data Sources',
    },
    en: {
      title: 'Data Sources',
      subtitle: 'Connector readiness for Amazon, Jumia, and authorized sources (Part 2)',
      navLabel: 'Data Sources',
    },
  },
  quality: {
    fr: {
      title: 'Qualité & Provenance des Données',
      subtitle: 'Score d’intégrité, fraîcheur par source, doublons, devises et statut de vérification',
      navLabel: 'Qualité Données',
    },
    en: {
      title: 'Data Quality & Provenance',
      subtitle: 'Integrity score, freshness rules, duplicate checks, currencies, and verification status',
      navLabel: 'Data Quality',
    },
  },
  reports: {
    fr: {
      title: 'Rapports & Export',
      subtitle: 'Génération de synthèses analytiques et exportation structurée CSV / JSON',
      navLabel: 'Reports',
    },
    en: {
      title: 'Reports & Export',
      subtitle: 'Analytical summary generation and structured CSV / JSON dataset export',
      navLabel: 'Reports',
    },
  },
  settings: {
    fr: {
      title: 'Paramètres Plateforme',
      subtitle: 'Configuration de l’interface, devise d’affichage et endpoint backend Python',
      navLabel: 'Settings',
    },
    en: {
      title: 'Platform Settings',
      subtitle: 'Interface preferences, display currency, and Python backend endpoint',
      navLabel: 'Settings',
    },
  },
};

export function getUiCopy(lang: Language) {
  return lang === 'fr'
    ? {
        liveBadge: 'LIVE · Données réelles vérifiées (Neon PostgreSQL)',
        searchPlaceholder: 'Rechercher un produit, SKU ou vendeur…',
        notifications: 'Notifications',
        markAllRead: 'Tout marquer lu',
        noNotifications: 'Aucune alerte réelle disponible',
        periodLabel: 'Période',
        periodMap: { '7d': '7 jours', '30d': '30 jours', '90d': '90 jours', '12m': '12 mois' },
        themeDark: 'Mode sombre',
        themeLight: 'Mode clair',
        academicTag: 'Master SDIA · FS Meknès · UMI',
        exportCsv: 'Exporter CSV',
        resetFilters: 'Réinitialiser',
        loading: 'Chargement des données réelles…',
        emptyTitle: 'Aucune donnée réelle disponible',
        emptyDesc: 'Essayez d’élargir vos critères de recherche ou lancez une collecte depuis Sources de Données.',
        errorTitle: 'Erreur de chargement des données',
        retry: 'Réessayer',
        generateProReport: 'Générer un rapport professionnel',
        generateProReportSubtitle: 'Génération de rapports complets PDF (ReportLab) et Excel (openpyxl) à partir des données réelles Neon PostgreSQL.',
        generatePdf: 'Générer PDF',
        generateExcel: 'Générer Excel',
        generateBoth: 'Générer les deux formats',
        reportTitleLabel: 'Titre personnalisé du rapport',
        sectionsToInclude: 'Sections à inclure dans le rapport',
        previewBeforeGen: 'Aperçu du contenu avant génération',
        generatingReport: 'Génération du rapport en cours...',
        reportSuccess: 'Rapport généré et téléchargé avec succès.',
        reportError: 'Erreur lors de la génération du rapport.',
        secExecSummary: '1. Résumé exécutif',
        secProducts: '2. Analyse des produits',
        secPrices: '3. Analyse des prix',
        secCompetitors: '4. Analyse concurrentielle',
        secReviews: '5. Avis clients',
        secAiMl: '6. Intelligence Artificielle & ML',
        secSources: '7. Sources & qualité des données',
        filterAllSources: 'Toutes les sources actives',
        filterAllCategories: 'Toutes les catégories',
      }
    : {
        liveBadge: 'LIVE · Verified real data (Neon PostgreSQL)',
        searchPlaceholder: 'Search product, SKU, or seller…',
        notifications: 'Notifications',
        markAllRead: 'Mark all read',
        noNotifications: 'No live alerts available',
        periodLabel: 'Period',
        periodMap: { '7d': '7 days', '30d': '30 days', '90d': '90 days', '12m': '12 months' },
        themeDark: 'Dark mode',
        themeLight: 'Light mode',
        academicTag: 'Master SDIA · FS Meknès · UMI',
        exportCsv: 'Export CSV',
        resetFilters: 'Reset filters',
        loading: 'Loading real data…',
        emptyTitle: 'No real data available',
        emptyDesc: 'Try broadening your search criteria or run an authorized collection in Data Sources.',
        errorTitle: 'Data loading error',
        retry: 'Retry',
        generateProReport: 'Generate Professional Report',
        generateProReportSubtitle: 'Generate complete PDF (ReportLab) and Excel (openpyxl) reports directly from verified Neon PostgreSQL data.',
        generatePdf: 'Generate PDF',
        generateExcel: 'Generate Excel',
        generateBoth: 'Generate Both Formats',
        reportTitleLabel: 'Custom report title',
        sectionsToInclude: 'Sections to include in report',
        previewBeforeGen: 'Content preview before generation',
        generatingReport: 'Generating report...',
        reportSuccess: 'Report generated and downloaded successfully.',
        reportError: 'Error generating report.',
        secExecSummary: '1. Executive Summary',
        secProducts: '2. Product Analysis',
        secPrices: '3. Price Analysis',
        secCompetitors: '4. Competitor Analysis',
        secReviews: '5. Customer Reviews',
        secAiMl: '6. AI & Machine Learning',
        secSources: '7. Data Sources & Quality',
        filterAllSources: 'All active sources',
        filterAllCategories: 'All categories',
      };
}
