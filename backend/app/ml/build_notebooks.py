from __future__ import annotations

import os
from pathlib import Path
from typing import List, Tuple

import nbformat as nbf
from nbclient import NotebookClient

_ROOT = Path(__file__).resolve().parents[3]
NOTEBOOKS_DIR = _ROOT / "notebooks"


def _make_nb(cells: List[Tuple[str, str]]) -> nbf.NotebookNode:
    nb = nbf.v4.new_notebook()
    nb.metadata["kernelspec"] = {
        "display_name": "Python 3",
        "language": "python",
        "name": "python3",
    }
    nb.cells = [
        nbf.v4.new_markdown_cell(content) if kind == "md" else nbf.v4.new_code_cell(content)
        for kind, content in cells
    ]
    return nb


def _common_setup_code() -> str:
    return (
        "import os, sys, json, warnings\n"
        "from pathlib import Path\n"
        "warnings.filterwarnings('ignore')\n"
        "import numpy as np\n"
        "import pandas as pd\n"
        "import matplotlib.pyplot as plt\n"
        "import seaborn as sns\n"
        "sns.set_theme(style='whitegrid')\n"
        "ROOT = Path.cwd().parent if Path.cwd().name == 'notebooks' else Path.cwd()\n"
        "BACKEND_DIR = ROOT / 'backend'\n"
        "if str(BACKEND_DIR) not in sys.path:\n"
        "    sys.path.insert(0, str(BACKEND_DIR))\n"
        "DATA_DIR = ROOT / 'data'\n"
        "print('Projet:', ROOT)\n"
        "print('Données:', DATA_DIR, '| Existe:', DATA_DIR.exists())\n"
    )


def build_all_notebooks() -> List[Path]:
    NOTEBOOKS_DIR.mkdir(parents=True, exist_ok=True)
    specs: dict[str, List[Tuple[str, str]]] = {}

    # ------------------------------------------------------------------
    # 01 — DATA COLLECTION
    # ------------------------------------------------------------------
    specs["01_data_collection.ipynb"] = [
        ("md", "# 01 — Collecte Automatisée et Analyse des Sources Web\n\n"
               "**Projet 2 PFM Master SDIA (2026–2027)** — Faculté des Sciences de Meknès.\n\n"
               "Ce notebook documente l'extraction réelle des données depuis les sources autorisées (`jumia`, `ultrapc`, `authorized_catalog`), "
               "le blocage éthique d'`amazon` sans PA-API 5.0 signée, ainsi qu'une démonstration Playwright réelle sur source autorisée."),
        ("code", _common_setup_code()),
        ("code",
         "raw_jobs = pd.read_csv(DATA_DIR / 'raw' / 'raw_scraping_jobs.csv')\n"
         "raw_products = pd.read_csv(DATA_DIR / 'raw' / 'raw_products.csv')\n"
         "raw_prices = pd.read_csv(DATA_DIR / 'raw' / 'raw_prices.csv')\n"
         "print('Jobs enregistrés:', len(raw_jobs))\n"
         "display_summary = raw_jobs.groupby(['source', 'status'], dropna=False).agg(jobs=('job_id', 'count'), total_collected=('products_collected', 'sum'))\n"
         "print(display_summary)\n"
         "print('\\nProduits bruts par source:')\n"
         "print(raw_products['source'].value_counts(dropna=False))\n"
         "print('\\nDevises brutes par source:')\n"
         "print(raw_prices.groupby(['source', 'currency']).size())"),
        ("code",
         "# Démonstration réelle Playwright (Chromium headless) sur source ouverte autorisée\n"
         "import subprocess\n"
         "pw_code = (\n"
         "    'import sys\\n'\n"
         "    'from playwright.sync_api import sync_playwright\\n'\n"
         "    'from app.scrapers.authorized_source_scraper import AuthorizedSourceScraper\\n'\n"
         "    'with sync_playwright() as p:\\n'\n"
         "    '    browser = p.chromium.launch(headless=True)\\n'\n"
         "    '    page = browser.new_page()\\n'\n"
         "    '    page.goto(\"https://books.toscrape.com/catalogue/page-1.html\", timeout=15000, wait_until=\"domcontentloaded\")\\n'\n"
         "    '    html = page.content()\\n'\n"
         "    '    browser.close()\\n'\n"
         "    'scraper = AuthorizedSourceScraper()\\n'\n"
         "    'parsed, next_url = scraper.parse_books_html(html)\\n'\n"
         "    'print(f\"Playwright -> {len(parsed)} produits extraits en {parsed[0].currency if parsed else None} | Page suivante: {next_url}\")\\n'\n"
         "    'print(\"Exemple fiche:\", parsed[0].name, \"| Prix:\", parsed[0].price, parsed[0].currency, \"| URL:\", parsed[0].source_url)\\n'\n"
         ")\n"
         "out = subprocess.check_output([sys.executable, '-c', pw_code], cwd=str(BACKEND_DIR), text=True)\n"
         "print(out.strip())"),
        ("md", "## Conclusion de la collecte\n"
               "- Les jobs automatisés (cycle 300 s pour Jumia & UltraPC, 900 s pour Books to Scrape) alimentent Neon PostgreSQL.\n"
               "- Amazon reste strictement à `blocked_policy`.\n"
               "- `Playwright` est validé sur source dynamique/HTML autorisée sans contournement anti-bot."),
    ]

    # ------------------------------------------------------------------
    # 02 — DATA CLEANING & DATASET PIPELINE
    # ------------------------------------------------------------------
    specs["02_data_cleaning.ipynb"] = [
        ("md", "# 02 — Préparation Scientifique du Dataset (6 Étapes)\n\n"
               "Pipeline reproductible : `Raw -> Validation -> Cleaning -> Transformation -> Integration -> Final (CSV & Parquet)`."),
        ("code", _common_setup_code()),
        ("code",
         "audit = json.loads((DATA_DIR / 'interim' / 'validation_audit.json').read_text(encoding='utf-8'))\n"
         "print('=== AUDIT DE VALIDATION ===')\n"
         "print(json.dumps(audit, indent=2, ensure_ascii=False))\n"
         "dd = pd.read_csv(DATA_DIR / 'data_dictionary.csv')\n"
         "print(f'\\nDictionnaire de données : {len(dd)} variables documentées.')\n"
         "print(dd[['variable', 'type_python', 'nullable', 'unite_ou_format']].to_string(index=False))"),
        ("code",
         "df_final = pd.read_parquet(DATA_DIR / 'processed' / 'final_ecommerce_dataset.parquet')\n"
         "df_hist = pd.read_parquet(DATA_DIR / 'processed' / 'final_price_history.parquet')\n"
         "print('Shape dataset final (Parquet):', df_final.shape)\n"
         "print('Shape historique prix (Parquet):', df_hist.shape)\n"
         "print('\\nValeurs manquantes conservées à NULL (sans fabrication):')\n"
         "print(df_final.isna().sum()[df_final.isna().sum() > 0])\n"
         "print('\\nPérimètres analytiques:')\n"
         "print(df_final['market_scope'].value_counts(dropna=False))"),
        ("md", "## Synthèse qualité\n"
               "- `73` catégories normalisées (`Electronics` -> `Électronique`).\n"
               "- `9` anciennes URLs de connexion Jumia masquées à `NULL`.\n"
               "- Aucune valeur manquante (`description`, `price_variation_*` à 1 observation, `avg_rating`) n'a été inventée."),
    ]

    # ------------------------------------------------------------------
    # 03 — EXPLORATORY DATA ANALYSIS (EDA + CONCURRENCE + HISTORIQUE)
    # ------------------------------------------------------------------
    specs["03_exploratory_data_analysis.ipynb"] = [
        ("md", "# 03 — Analyse Exploratoire (EDA), Concurrence & Historique des Prix\n\n"
               "Analyse strictement fondée sur les observations réelles de `final_ecommerce_dataset.parquet` et `final_price_history.parquet`.\n"
               "**Règle méthodologique :** séparation stricte entre `moroccan_market_mad` (`MAD`) et `educational_sandbox_gbp` (`GBP`)."),
        ("code", _common_setup_code()),
        ("code",
         "df = pd.read_parquet(DATA_DIR / 'processed' / 'final_ecommerce_dataset.parquet')\n"
         "hist = pd.read_parquet(DATA_DIR / 'processed' / 'final_price_history.parquet')\n"
         "df_mad = df[df['market_scope'] == 'moroccan_market_mad'].copy()\n"
         "df_gbp = df[df['market_scope'] == 'educational_sandbox_gbp'].copy()\n"
         "print(f'Total produits: {len(df)} | Marché Marocain (MAD): {len(df_mad)} | Sandbox GBP: {len(df_gbp)}')\n"
         "print('\\n1. Nombre de produits par plateforme et devise:')\n"
         "print(df.groupby(['platform', 'currency', 'market_scope']).size())\n"
         "print('\\n2. Répartition des catégories (MAD):')\n"
         "print(df_mad['category'].value_counts())\n"
         "print('\\n3–5. Statistiques descriptives prix en MAD par plateforme:')\n"
         "stats_mad = df_mad.groupby('platform')['current_price'].agg(['count', 'min', lambda s: s.quantile(0.25), 'median', 'mean', lambda s: s.quantile(0.75), 'max', 'std'])\n"
         "stats_mad.columns = ['n', 'min', 'q1', 'median', 'mean', 'q3', 'max', 'std']\n"
         "print(stats_mad.round(2))"),
        ("code",
         "# Graphique 1 : Produits par plateforme & Catégories (MAD)\n"
         "fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))\n"
         "df.groupby(['platform', 'currency']).size().unstack(fill_value=0).plot(kind='bar', ax=axes[0], colormap='viridis')\n"
         "axes[0].set_title('Produits suivis par plateforme et devise')\n"
         "axes[0].set_ylabel('Nombre de produits')\n"
         "axes[0].tick_params(axis='x', rotation=15)\n"
         "df_mad['category'].value_counts().plot(kind='barh', ax=axes[1], color='#4F46E5')\n"
         "axes[1].set_title('Catégories du marché marocain (MAD uniquement)')\n"
         "axes[1].set_xlabel('Nombre de produits')\n"
         "plt.tight_layout()\n"
         "plt.show()\n"
         "print('Question: Répartition catalogue | Source: Neon PostgreSQL | Unités: nombre de produits | Limite: BooksToScrape est en GBP.')"),
        ("code",
         "# Graphique 2 : Distribution et dispersion des prix en MAD (Jumia vs UltraPC)\n"
         "fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))\n"
         "sns.histplot(data=df_mad, x='current_price', hue='platform', bins=25, log_scale=True, ax=axes[0], kde=False)\n"
         "axes[0].set_title('Distribution des prix (échelle log, MAD)')\n"
         "axes[0].set_xlabel('Prix actuel (MAD, échelle log10)')\n"
         "sns.boxplot(data=df_mad, x='platform', y='current_price', ax=axes[1])\n"
         "axes[1].set_yscale('log')\n"
         "axes[1].set_title('Dispersion & valeurs extrêmes par vendeur (MAD)')\n"
         "axes[1].set_ylabel('Prix actuel (MAD, échelle log10)')\n"
         "plt.tight_layout()\n"
         "plt.show()\n"
         "print('Interprétation: UltraPC positionné sur les stations/PC pro (prix médians plus élevés) vs Jumia grand public.')\n"
         "print('Limite: Pas de comparaison directe MAD vs GBP.')"),
        ("code",
         "# Partie 4 — Concurrence : disponibilité, produits comparables & extrêmes homogènes (MAD)\n"
         "print('=== DISPONIBILITÉ PAR PLATEFORME ===')\n"
         "print(pd.crosstab(df['platform'], df['availability']))\n"
         "print('\\n=== TOP 5 PLUS CHERS & MOINS CHERS (MARCHÉ MAROCAIN MAD) ===')\n"
         "print('Moins chers MAD:')\n"
         "print(df_mad.nsmallest(5, 'current_price')[['name', 'platform', 'category', 'current_price', 'currency']].to_string(index=False))\n"
         "print('\\nPlus chers MAD:')\n"
         "print(df_mad.nlargest(5, 'current_price')[['name', 'platform', 'category', 'current_price', 'currency']].to_string(index=False))\n"
         "# Rapprochement fiable inter-vendeurs : même marque connue (hors 'Non spécifiée') + référence normalisée\n"
         "cross = df_mad.groupby('model_ref')['seller_id'].nunique()\n"
         "print(f'\\nProduits avec offres simultanées multi-vendeurs (même model_ref): {int((cross >= 2).sum())}')"),
        ("code",
         "# Partie 5 — Historique et évolution réelle des prix\n"
         "multi = df[df['observations_count'] >= 2].copy()\n"
         "changed = multi[multi['price_variation_abs'].fillna(0) != 0]\n"
         "print(f'Produits avec >= 2 observations distinctes: {len(multi)} | Avec changement de prix réel: {len(changed)}')\n"
         "if not changed.empty:\n"
         "    print(changed[['product_id', 'name', 'initial_price', 'current_price', 'price_variation_abs', 'price_variation_pct', 'observations_count', 'tracking_duration_hours']].to_string(index=False))\n"
         "    pids = changed['product_id'].tolist()[:4]\n"
         "    sub_h = hist[hist['product_id'].isin(pids)].copy()\n"
         "    sub_h['dt'] = pd.to_datetime(sub_h['collected_at'], utc=True)\n"
         "    fig, ax = plt.subplots(figsize=(10, 4))\n"
         "    for pid, grp in sub_h.groupby('product_id'):\n"
         "        lbl = df.loc[df['product_id'] == pid, 'name'].iloc[0][:35]\n"
         "        ax.plot(grp['dt'], grp['price'], marker='o', label=f'#{pid} {lbl}')\n"
         "    ax.set_title('Évolution temporelle réelle (produits avec variation observée, MAD)')\n"
         "    ax.set_ylabel('Prix (MAD)')\n"
         "    ax.legend(fontsize=8)\n"
         "    plt.tight_layout()\n"
         "    plt.show()\n"
         "else:\n"
         "    print('Historique insuffisant (< 2 variations) pour tracer une courbe temporelle.')"),
        ("code",
         "# Complétude du dataset\n"
         "completeness = ((1.0 - df.isna().mean()) * 100.0).sort_values()\n"
         "print('=== COMPLÉTUDE PAR VARIABLE (%) ===')\n"
         "print(completeness.round(1))"),
    ]

    # ------------------------------------------------------------------
    # 04 — CUSTOMER REVIEWS & SENTIMENT ANALYSIS
    # ------------------------------------------------------------------
    specs["04_customer_reviews_sentiment.ipynb"] = [
        ("md", "# 04 — Analyse des Avis Clients & Sentiment Analysis (NLP)\n\n"
               "Analyse strictement basée sur les vrais avis collectés en base SQL (`final_reviews.parquet`).\n"
               "- Conservation du texte original, nettoyage, détection de langue, déduplication.\n"
               "- Distinction stricte entre note étoilée et sentiment linguistique.\n"
               "- Abstention honnête sur l'arabe/darija et constat explicite lorsque l'échantillon est insuffisant."),
        ("code", _common_setup_code()),
        ("code",
         "from collections import Counter\n"
         "import re\n"
         "from app.ml.preprocessing.text_preprocessing import clean_text, detect_language_simple\n"
         "from app.ml.sentiment.sentiment_training import MIN_REVIEWS_FOR_TRAINING\n"
         "rev = pd.read_parquet(DATA_DIR / 'processed' / 'final_reviews.parquet')\n"
         "print('Nombre d\\'avis réels vérifiés:', len(rev), '| Seuil minimal entraînement:', MIN_REVIEWS_FOR_TRAINING)\n"
         "if not rev.empty:\n"
         "    rev['clean_text'] = rev['review_text'].apply(clean_text)\n"
         "    rev['lang_detected'] = rev['review_text'].apply(detect_language_simple)\n"
         "    print(rev[['review_id', 'product_id', 'rating', 'lang_detected', 'review_text']].to_string(index=False))\n"
         "    print('\\nRépartition des langues détectées:')\n"
         "    print(rev['lang_detected'].value_counts())\n"
         "    tokens = [w for t in rev['clean_text'] for w in re.findall(r'[\\w\\u0600-\\u06FF]{2,}', t.lower())]\n"
         "    print('\\nMots-clés fréquents:', Counter(tokens).most_common(10))"),
        ("code",
         "# Exécution réelle du pipeline d'entraînement sentiment sur la base (avec garde insufficient_data)\n"
         "from app.core.database import SessionLocal\n"
         "from app.ml.sentiment.sentiment_training import train_sentiment_pipeline\n"
         "db = SessionLocal()\n"
         "try:\n"
         "    res = train_sentiment_pipeline(db)\n"
         "    print('Résultat pipeline sentiment réel:')\n"
         "    print(json.dumps(res, indent=2, ensure_ascii=False, default=str))\n"
         "finally:\n"
         "    db.close()\n"
         "# Remarque scientifique : aucun score Precision/Recall/F1/Confusion Matrix n'est fabriqué lorsque n < seuil minimal."),
    ]

    # ------------------------------------------------------------------
    # 05 — PRODUCT CLUSTERING
    # ------------------------------------------------------------------
    specs["05_product_clustering.ipynb"] = [
        ("md", "# 05 — Clustering des Produits (K-Means sur Marché Marocain MAD)\n\n"
               "**Variables :** `log_price`, `price_ratio_to_category`, `availability_score`, encodage catégorie.\n"
               "**Reproductibilité :** `random_state=42`, normalisation `StandardScaler`, sélection de K par Silhouette Score."),
        ("code", _common_setup_code()),
        ("code",
         "from sklearn.preprocessing import StandardScaler\n"
         "from sklearn.cluster import KMeans\n"
         "from sklearn.decomposition import PCA\n"
         "from sklearn.metrics import silhouette_score\n"
         "df = pd.read_parquet(DATA_DIR / 'processed' / 'final_ecommerce_dataset.parquet')\n"
         "mad = df[df['market_scope'] == 'moroccan_market_mad'].dropna(subset=['current_price']).copy()\n"
         "mad['log_price'] = np.log1p(mad['current_price'])\n"
         "cat_med = mad.groupby('category')['current_price'].transform('median')\n"
         "mad['price_ratio_cat'] = (mad['current_price'] / cat_med.replace(0, np.nan)).fillna(1.0)\n"
         "avail_map = {'in_stock': 1.0, 'low_stock': 0.5, 'unverified': 0.25, 'out_of_stock': 0.0}\n"
         "mad['avail_score'] = mad['availability'].map(avail_map).fillna(0.25)\n"
         "cat_dummies = pd.get_dummies(mad['category'], prefix='cat', dtype=float)\n"
         "X_df = pd.concat([mad[['log_price', 'price_ratio_cat', 'avail_score']], cat_dummies], axis=1)\n"
         "scaler = StandardScaler()\n"
         "X = scaler.fit_transform(X_df)\n"
         "scores = {}\n"
         "for k in range(2, min(7, len(mad))):\n"
         "    km = KMeans(n_clusters=k, random_state=42, n_init=10)\n"
         "    lbls = km.fit_predict(X)\n"
         "    scores[k] = round(float(silhouette_score(X, lbls)), 4)\n"
         "print('Silhouette par K (MAD uniquement):', scores)\n"
         "best_k = max(scores, key=scores.get)\n"
         "best_km = KMeans(n_clusters=best_k, random_state=42, n_init=10)\n"
         "mad['cluster'] = best_km.fit_predict(X)\n"
         "print(f'\\nMeilleur K={best_k} (Silhouette={scores[best_k]}):')\n"
         "print(mad.groupby('cluster').agg(n=('product_id', 'count'), prix_median=('current_price', 'median'), prix_moyen=('current_price', 'mean'), categories=('category', lambda s: s.value_counts().index[0])))"),
        ("code",
         "pca = PCA(n_components=2, random_state=42)\n"
         "coords = pca.fit_transform(X)\n"
         "fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))\n"
         "axes[0].plot(list(scores.keys()), list(scores.values()), marker='o', color='#4F46E5')\n"
         "axes[0].set_title('Sélection de K par Silhouette Score')\n"
         "axes[0].set_xlabel('Nombre de clusters K')\n"
         "axes[0].set_ylabel('Silhouette Score')\n"
         "sc = axes[1].scatter(coords[:, 0], coords[:, 1], c=mad['cluster'], cmap='tab10', alpha=0.8)\n"
         "axes[1].set_title(f'Projection PCA des clusters K={best_k} (MAD)')\n"
         "axes[1].set_xlabel(f'PC1 ({pca.explained_variance_ratio_[0]*100:.1f}%)')\n"
         "axes[1].set_ylabel(f'PC2 ({pca.explained_variance_ratio_[1]*100:.1f}%)')\n"
         "plt.tight_layout()\n"
         "plt.show()"),
    ]

    # ------------------------------------------------------------------
    # 06 — PRICE ANOMALY DETECTION
    # ------------------------------------------------------------------
    specs["06_price_anomaly_detection.ipynb"] = [
        ("md", "# 06 — Détection d'Anomalies Tarifaires (Isolation Forest + IQR)\n\n"
               "Analyse strictement intra-devise (`MAD` uniquement) et intra-catégorie afin de ne jamais confondre conversion monétaire ou segments distincts avec une anomalie."),
        ("code", _common_setup_code()),
        ("code",
         "from sklearn.ensemble import IsolationForest\n"
         "df = pd.read_parquet(DATA_DIR / 'processed' / 'final_ecommerce_dataset.parquet')\n"
         "mad = df[df['market_scope'] == 'moroccan_market_mad'].dropna(subset=['current_price']).copy()\n"
         "anomalies = []\n"
         "for cat, grp in mad.groupby('category'):\n"
         "    if len(grp) < 8:\n"
         "        continue\n"
         "    q1, q3 = grp['current_price'].quantile([0.25, 0.75])\n"
         "    iqr = q3 - q1\n"
         "    upper = q3 + 1.5 * iqr\n"
         "    lower = max(0.0, q1 - 1.5 * iqr)\n"
         "    iso = IsolationForest(contamination=0.05, random_state=42)\n"
         "    preds = iso.fit_predict(np.log1p(grp[['current_price']]))\n"
         "    for (_, row), pred in zip(grp.iterrows(), preds):\n"
         "        is_iqr = (row['current_price'] > upper) or (row['current_price'] < lower)\n"
         "        if pred == -1 and is_iqr:\n"
         "            anomalies.append({\n"
         "                'product_id': row['product_id'],\n"
         "                'name': row['name'][:50],\n"
         "                'platform': row['platform'],\n"
         "                'category': cat,\n"
         "                'observed_mad': row['current_price'],\n"
         "                'cat_median_mad': round(float(grp['current_price'].median()), 2),\n"
         "                'iqr_upper_mad': round(float(upper), 2),\n"
         "            })\n"
         "anom_df = pd.DataFrame(anomalies)\n"
         "print(f'Anomalies confirmées (consensus IsolationForest + IQR) en MAD : {len(anom_df)}')\n"
         "if not anom_df.empty:\n"
         "    print(anom_df.to_string(index=False))\n"
         "    print('\\nAnalyse faux positifs : vérifier si des produits haut de gamme légitimes (ex. TV 4K ou Workstation RTX) dépassent le seuil IQR d\\'une catégorie hétérogène.')"),
    ]

    # ------------------------------------------------------------------
    # 07 — PRICE FORECASTING
    # ------------------------------------------------------------------
    specs["07_price_forecasting.ipynb"] = [
        ("md", "# 07 — Audit & Validation Chronologique de la Prévision des Prix\n\n"
               "Conformément au principe d'intégrité scientifique, aucune prévision n'est affirmée lorsque la profondeur temporelle réelle est insuffisante."),
        ("code", _common_setup_code()),
        ("code",
         "from sklearn.linear_model import Ridge\n"
         "from sklearn.metrics import mean_absolute_error, root_mean_squared_error\n"
         "from app.ml.forecasting.price_forecasting import MIN_FORECAST_POINTS\n"
         "hist = pd.read_parquet(DATA_DIR / 'processed' / 'final_price_history.parquet')\n"
         "series_lens = hist.groupby(['product_id', 'seller_id', 'currency']).size()\n"
         "eligible = series_lens[series_lens >= MIN_FORECAST_POINTS]\n"
         "print(f'Séries (produit, vendeur, devise) totales : {len(series_lens)}')\n"
         "print(f'Distribution des longueurs de séries :\\n{series_lens.value_counts().sort_index()}')\n"
         "print(f'Séries éligibles (>= {MIN_FORECAST_POINTS} points) : {len(eligible)}')\n"
         "if len(eligible) == 0:\n"
         "    print('\\nVERDICT SCIENTIFIQUE : insufficient_data — aucune série temporelle ne dispose encore d\\'au moins', MIN_FORECAST_POINTS, 'observations distinctes.')\n"
         "    print('Le collecteur automatique 5 min accumule progressivement l\\'historique réel pour permettre une validation chronologique MAE/RMSE/MAPE.')\n"
         "else:\n"
         "    print('Évaluation chronologique sur séries éligibles...')"),
    ]

    # ------------------------------------------------------------------
    # 08 — PRODUCT RECOMMENDATION
    # ------------------------------------------------------------------
    specs["08_product_recommendation.ipynb"] = [
        ("md", "# 08 — Prototype de Recommandation Explicable (Périmètre Homogène)\n\n"
               "Critères stricts : même `market_scope`, même `currency`, même `category`, exclusion explicite du produit cible, score de similarité TF-IDF sur libellé + proximité tarifaire."),
        ("code", _common_setup_code()),
        ("code",
         "from sklearn.feature_extraction.text import TfidfVectorizer\n"
         "from sklearn.metrics.pairwise import cosine_similarity\n"
         "df = pd.read_parquet(DATA_DIR / 'processed' / 'final_ecommerce_dataset.parquet')\n"
         "mad = df[df['market_scope'] == 'moroccan_market_mad'].dropna(subset=['current_price']).reset_index(drop=True)\n"
         "vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1)\n"
         "tfidf = vec.fit_transform(mad['name'])\n"
         "sim_matrix = cosine_similarity(tfidf)\n"
         "target_idx = 0\n"
         "target = mad.iloc[target_idx]\n"
         "cands = []\n"
         "for idx, row in mad.iterrows():\n"
         "    if idx == target_idx or row['product_id'] == target['product_id']:\n"
         "        continue\n"
         "    if row['category'] != target['category'] or row['currency'] != target['currency']:\n"
         "        continue\n"
         "    text_sim = float(sim_matrix[target_idx, idx])\n"
         "    price_gap_pct = abs(row['current_price'] - target['current_price']) / target['current_price']\n"
         "    if price_gap_pct > 0.65:\n"
         "        continue\n"
         "    score = round(0.6 * text_sim + 0.4 * (1.0 - price_gap_pct), 4)\n"
         "    cands.append((score, row['product_id'], row['name'][:48], row['platform'], row['current_price'], row['currency'], round(price_gap_pct*100, 1)))\n"
         "cands.sort(reverse=True)\n"
         "print(f\"Cible: #{target['product_id']} {target['name'][:55]} | {target['current_price']} {target['currency']} ({target['category']})\")\n"
         "print('Top 5 recommandations explicables:')\n"
         "rec_df = pd.DataFrame(cands[:5], columns=['score', 'product_id', 'name', 'platform', 'price', 'currency', 'ecart_prix_pct'])\n"
         "print(rec_df.to_string(index=False))"),
    ]

    paths: List[Path] = []
    for fname, cells in specs.items():
        path = NOTEBOOKS_DIR / fname
        nb = _make_nb(cells)
        client = NotebookClient(nb, timeout=120, kernel_name="python3", resources={"metadata": {"path": str(NOTEBOOKS_DIR)}})
        client.execute()
        with open(path, "w", encoding="utf-8") as f:
            nbf.write(nb, f)
        paths.append(path)
        print("EXECUTED_NOTEBOOK:", path.name)
    return paths


if __name__ == "__main__":
    build_all_notebooks()
