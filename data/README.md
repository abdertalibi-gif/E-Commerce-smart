# Dataset Scientifique — Smart E-Commerce Intelligence

**Projet 2 PFM Master SDIA (2026–2027)** — Faculté des Sciences de Meknès, Université Moulay Ismaïl.

Ce dossier contient le pipeline reproductible d'extraction, validation, nettoyage, transformation, intégration et exportation (CSV & Parquet) généré exclusivement à partir des observations réelles stockées dans **Neon PostgreSQL**.

---

## Arborescence

```text
data/
├── README.md                                  # Documentation du pipeline et des périmètres
├── data_dictionary.csv                        # Dictionnaire complet des variables
├── raw/                                       # 1. Extraction brute SQL sans modification
│   ├── raw_products.csv
│   ├── raw_prices.csv
│   ├── raw_reviews.csv
│   └── raw_scraping_jobs.csv
├── interim/                                   # 2–4. Validation, nettoyage et agrégats temporels
│   ├── validation_audit.json
│   ├── cleaned_products.csv
│   ├── cleaned_prices.csv
│   └── transformed_price_dynamics.csv
└── processed/                                 # 5–6. Datasets finaux intégrés (CSV + Parquet)
    ├── final_ecommerce_dataset.csv
    ├── final_ecommerce_dataset.parquet
    ├── final_price_history.csv
    ├── final_price_history.parquet
    ├── final_reviews.csv
    └── final_reviews.parquet
```

---

## Règles scientifiques appliquées

1. **Aucune donnée inventée** : les champs absents en base (`description`, `brand` non fournie, avis absents sur UltraPC/BooksToScrape, URL de connexion masquée) restent `NULL` / vides dans les exports.
2. **Séparation stricte des devises et marchés** :
   - `market_scope = "moroccan_market_mad"` : produits réels Jumia Maroc & UltraPC Maroc en `MAD`.
   - `market_scope = "educational_sandbox_gbp"` : catalogue Books to Scrape en `GBP` (jamais mélangé au marché marocain).
3. **Aucun secret exporté** : aucune chaîne de connexion Neon, clé API ou variable `.env` n'est écrite dans `data/`.

---

## Régénération

Depuis `backend/` :

```powershell
.\.venv\Scripts\python.exe -m app.ml.dataset_pipeline
```
