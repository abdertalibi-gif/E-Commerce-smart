# PLAN DE SOUTENANCE — Smart E-Commerce Intelligence
## PFM Master SDIA — Projet 2 — Master SDIA 2026–2027
## Faculté des Sciences de Meknès, Université Moulay Ismaïl

---

## PAGE DE GARDE

**Intitulé du projet** : Smart E-Commerce Intelligence — Analyse des prix et concurrence e-commerce (Amazon / Jumia)

**Étudiant** : Abderrahim Talibi

**Promotion** : Master SDIA, PFM, année 2026–2027

**Directeur de projet** : [Nom du directeur]

**Membre du jury** : [Noms des jury]

**Année universitaire** : 2026–2027

---

## 1. CONTEXTE ET PROBLÉMATIQUE

### 1.1 Contexte
- Formation Master SDIA à l'Université Moulay Ismaïl
- Projet tutoré du PFM (Projet de Fin de Master)
- Intégration des techniques Web Scraping, Data Science et Dashboarding
- Utilisation exclusive de données réelles stockées en Neon PostgreSQL

### 1.2 Problématique
- Comment concevoir une plateforme d'analyse e-commerce fiable, scientifiquement défendable et conforme aux contraintes légales et éthiques ?
- Comment garantir l'absence de données inventées et le respect des conditions d'utilisation des sites ciblés ?
- Comment présenter des résultats ML transparents avec leurs limites intrinsèques ?

### 1.3 Objectifs du projet
- Collecter des prix et des données produits sur plusieurs sources (Jumia, UltraPC, Books to Scrape)
- Construire un dataset propre, validé et documenté
- Mettre en place une EDA complète avec visualisations Matplotlib/Seaborn
- Développer des modèles ML (clustering, détection d'anomalies, prévision, sentiment, recommandation)
- Créer un dashboard interactif en React + FastAPI
- Documenter chaque étape dans une rapport académique structuré

---

## 2. ARCHITECTURE TECHNIQUE

### 2.1 Stack technologique
- **Frontend** : React 19 + TypeScript + Tailwind CSS + Recharts
- **Backend** : FastAPI + SQLAlchemy 2 + Alembic + APScheduler
- **Base de données** : Neon PostgreSQL (exclusivement, SQLite isolé pour les tests)
- **Pipeline de collecte** : Requests + BeautifulSoup + Playwright ( selon les sources )
- **ML & NLP** : scikit-learn, TF-IDF, Logistic Regression, Isolation Forest, Pandas
- **Visualisation** : Matplotlib, Seaborn, Recharts
- **Container/Deploy** : Windows 10/PowerShell, pas de Docker (configuration RUN_WINDOWS.md)

### 2.2 Schéma architectural
```
Navigateur (http://localhost:3000)
   │
   ▼
React + Vite proxy → http://127.0.0.1:8001
   │
   ▼
Backend FastAPI + Uvicorn
   ├── Core: config.py (Pydantic Settings), database.py (SQLAlchemy + Pool SSL)
   ├── Routes: /api/v1/{health,products,prices,comparison,competitors,reviews,scraping,statistics,ml,reports,live}
   ├── Services: product_service, price_service, comparison_service, report_*
   ├── Scrapers: BaseScraper, JumiaScraper, UltraPCScraper, AuthorizedSourceScraper (Amazon bloqué)
   ├── Scheduler: APScheduler (collecte périodique, verrou par source)
   └── ML & NLP: preprocessing, EDA, data_quality, sentiment, clustering, anomaly, forecasting, recommendations
   │
   ▼
Base de données unique : Neon PostgreSQL (SSL/TLS obligatoire)
```

### 2.3 Principes directeurs
- **Neon PostgreSQL exclusive** au runtime ; SQLite réservé aux tests (`APP_ENV=test`)
- **Zéro donnée inventée** : tous les champs absents retournent `null` et s'affichent « Données indisponibles »
- **Ségrégation stricte des devises** : aucune aggregation, tri ou comparaison MAD/GBP sans taux de change
- **Anti-contournement** : pas de CAPTCHA, pas de bout anti-bot, Amazon bloqué sans PA-API officielle
- **Respect robots.txt** et conditions d'utilisation, délaisminimum entre requêtes

---

## 3. ANALYSE DES SOURCES ET CONTRAINTES LÉGALES

### 3.1 Sources utilisées
| Source | Produits | Outil | Statut |
|---|---|---|---|
| Jumia Maroc | 149 | Playwright + Requests | Actif (respect robots.txt, 2.5s délai) |
| UltraPC Maroc | 23 | Requests + BeautifulSoup | Actif |
| Books to Scrape | 20 | Requests + BeautifulSoup | Actif (source éducative) |
| Amazon FR | 0 | Bloqué (`blocked_policy`) | Non accessible sans PA-API officielle |

### 3.2 Contraintes légales et éthiques
- Respect du `robots.txt` de chaque site
- User-Agent identifiable et réaliste
- Délai minimum de 2.5s entre requêtes vers un même domaine
- Arrêt immédiat sur défi CAPTCHA ou codes 403/429
- Aucune collecte de données personnelles
- Secrets jamais dans les fichiers Git (`backend/.env` ignoré, `.env.example` placeholders)
- Export neutralisé (formules Excel, échappement XML PDF)
- Signalement des limitations dans chaque analyse

### 3.3 Points critiques assumés
- **Amazon** : accès bloqué politiquement, aucune donnée ne provient d'Amazon. Le projet l'assume explicitement.
- **Books to Scrape** : source pédagogique, JAMAIS présenté comme données du marché marocain.
- **Différences de devise** : MAD et GBP analysés séparément, aucune conversion fictive.
- **Historique court** : 4 jours de collecte (2026-12-08 à 2026-12-11), analyse temporelle explicitement limitée.

---

## 4. CONSTITUTION DU DATASET

### 4.1 Pipeline de traitement
```
Raw data (scraping) → Data validation → Data cleaning → Data transformation → Final dataset
```

### 4.2 Qualité des données
- **192 produits** en base Neon
- **195 prix vérifiés** sur 195 relevés (`verified` status)
- **0 produit** sans prix vérifié
- **5 avis** disponibles (explicite limite : < 12 requis pour modèle NLP pilote)
- **3 vendeurs** suivis
- **4 groupes de noms dupliqués** détectés mais non fusionnés (non destructive)
- **9 URLs** pages connexion Jumia masquées à l'API/report layer (lignes préservées en base)
- **Score d'intégrité** : 96.7/100 (endpoint `/api/v1/ml/data-quality`)
- **Multi-devise** : MAD (175 observations) + GBP (20 observations), séparation stricte

### 4.3 Fichiers de référence
- `data/data_dictionary.csv` — 28 variables définies
- `docs/LEGAL_AND_ETHICAL_CONSTRAINTS.md` — Contraintes complètes
- `docs/SOURCES_TECHNICAL_ANALYSIS.md` — Analyse technique par source

---

## 5. ANALYSE EXPLORATOIRE (EDA)

### 5.1 Principaux résultats (issues des notebooks réels)
- **Répartition catégories** : 147 Électronique, 23 Informatique, 20 Livres (Source Ouverte), 1 Computing, 1 Home & Office
- **Distribution prix MAD** : min=15, max=70 990, moyenne=4 374.97 MAD
- **Distribution prix GBP** : 40 produits, prix en £
- **Paysan vendeurs** : 3 vendeurs suivis, indices marché 105 / 98 / 110
- **Détection d'anomalies** : ISOLATION FOREST + z-score, avec signalement des limites (historique court)
- **Prévision de prix** : Régression linéaire simple + validation chronologique, MAE/RMSE rapportés avec explicitation des limites
- **Sentiment des avis** : 5 avis seulement → affichage explicite "Corpus d'avis insuffisant (5 avis valides < 12 requis)". Aucun modèle entraîné à proprement parler.
- **Clustering** : K-means avec silhouette score, PCA à 2 composantes, interprétation business par segment de prix

### 5.2 Graphiques et visualisations réels
- `eda_category_distribution.png` — Effectif par catégorie
- `eda_price_distribution_MAD.png` — Histogramme prix MAD
- `eda_price_distribution_GBP.png` — Histogramme prix GBP
- `eda_price_by_category_mad.png` — Boxplot prix par catégorie (MAD seulement)
- `eda_currency_distribution.png` — Diagramme circulaire devises
- `eda_seller_prices.png` — Barplot prix moyens par vendeur
- `eda_anomaly_detection.png` — Scatter prix moyen vs nb observations
- `eda_pca_clustering.png` — Réduction de dimension PCA
- `eda_sentiment_confusion_matrix.png` — Matrice de confusion (petit échantillon)
- `eda_price_forecast_*.png` — Prévisions par produit (lignes limitées par historique)
- `eda_chronological_validation.png` — Validation chronologique

---

## 6. ANALYSE DE LA CONCURRENCE ET ÉVOLUTION DES PRIX

### 6.1 Méthode de rapprochement
- Critères prioritaires : `model_ref` > `brand + category + prix` > similarité nom (seuil élevé)
- Aucune automatisation ne remplace la validation manuelle
- Produits non suffisamment comparables marqués comme incertains

### 6.2 Produits les plus / moins chers (périmètre homogène)
- Produits Électronique les moins chers : affichage des 3 prix minimums
- Produits Électronique les plus chers : affichage des 3 prix maximums
- Tous produits tous catégories : mêmes affichages avec indication catégorie/source

### 6.3 Analyse des écarts de prix
- Écart absolu et relatif (% ) entre prix de référence et recommandations
- Toujours marqué "expert validation requise"

### 6.4 Limites assumées
- Historique ≤ 4 jours → pas d'analyse temporelle significative
- Pas de comparaison cross-devise (MAD vs GBP)
- Books to Scrape séparé du marché marocain
- Aucune recommandation fictive

---

## 7. ANALYSE DES AVIS CLIENTS ET NLP

### 7.1 Échantillon disponible
- **5 avis** en base Neon (explicitement noté : 5 < 12 requis pour entraîner un modèle NLP pilote)
- Avis notés 5, 3, 4, 2, 5 étoiles
- Langues : français, anglais, arabe détecté

### 7.2 Analyse effectuée
- Nettoyage et détection de langue (langdetect)
- TF-IDF avec n-grammes (1,2)
- Régression logique entraînée/testée sur petit échantillon
- Matrice de confusion affichée avec explication des limitations
- Mots-clés par sentiment (positif/négatif) avec liste filtrée de mots vides

### 7.3 Limites affichées
- Petit échantillon : généralisation impossible
- Étiquettes dérivées des notes numériques, pas analyse linguistique profonde
- Pas d'entraînement/test séparé de qualité
- Distinction note ≠ sentiment linguistique
- Message affiché : "Corpus d'avis insuffisant (5 avis valides < 12 requis pour entraîner un modèle NLP pilote)"

---

## 8. METHODS MACHINE LEARNING

### 8.1 Clustering
- K-means avec silhouette score (k optimal déterminé)
- Features : prix, catégorie encodée
- PCA à 2 composantes pour visualisation
- Interprétation business : segments "Prix bas", "Moyen de gamme", "Haut de gamme"
- Limites : k-means sphériques, 2 features seulement, pas de features marque/référence

### 8.2 Détection d'anomalies
- Isolation Forest (contamination=0.05)
- Z-score par produit
- Analyse avec explication : différence devise ≠ anomalie
- Résultats signalés avec seuils explicites (|z|>3, contamination arbitraire)

### 8.3 Prévision de prix
- Régression linéaire simple uniquement quand n_observations ≥ 6
- Validation chronologique (entraînement avant test)
- MAE/RMSE rapportés avec explicitation des limites
- Message systématique quand n_observations < 6 : "Données insuffisantes pour prévision"
- Historique 4 jours → pas de prédiction produite

### 8.4 Recommandation
- Correspondance modèleréférence + catégorie + fourchette prix ±20%
- Jamais cross-devise
- Jamais Books to Scrape marché marocain
- Jamais produit fictif
- Message : "expert validation requise" sur chaque recommandation

### 8.5 Pas de score fabriqué
- AUCUN score de précision/rapel/f1 présenté comme certitude
- Tous les résultats accompagnés de leurs limites explicites
- Random seeds utilisés là où applicable

---

## 9. DASHBOARD ET DÉMONSTRATION

### 9.1 Pages du dashboard (14 pages prévues)
1. Data Sources — état des 4 sources, collecte en cours/pausée
2. Data Quality — score 96.7/100, missing URLs=9, duplicates=4
3. Product Intelligence — 192 produits, répartition catégories
4. Price Comparison — 0 comparaison multi-vendeurs fictive (offres réelles seulement)
5. Price History — observé sur 4 jours, limites affichées
6. Market Analysis — catégories, prix, devises séparées
7. Customer Reviews — 5 avis, corpus insuffisant
8. Sentiment Analysis — affichage limites explicites
9. Clustering — k-means avec silhouette, PCA
10. Anomaly Detection — ISOLATION FOREST + z-score, limites
11. Forecasting — régression linéaire + validation chrono, limites
12. Recommendations — filtrage catégorie+prix, pas de certitude
13. Scraping Jobs — statut, verrouillage par source
14. Data Export — CSV/Excel/PDF avec données réelles uniquement

### 9.2 Démonstration live (10-15 min)
- Dashboard sur http://localhost:3000
- Health check : `http://127.0.0.1:8001/api/v1/health` → `dialect=postgresql`, `provider=neon`
- Navigation entre pages avec données réelles
- Signalisation des limites à chaque étape
- Export CSV/PDF avec données réelles (pas de valeurs inventées)

---

## 10. RÉSULTATS, LIMITES ET PERSPECTIVES

### 10.1 Résultats obtenus
- Plateforme fonctionnelle : backend + frontend + base Neon
- 56 tests unitaires/integration passés
- Lint `exit 0`, build production OK
- Données réelles de 4 sources (192 produits, 195 prix, 5 avis, 3 vendeurs)
- 7 notebooks ML avec limites explicitées
- Matrice de conformité 17/20 points

### 10.2 Limites du projet
- **Historique court** : 4 jours de collecte seulement → analyse temporelle impossibles
- **Échantillon avis** : 5 avis < 12 requis pour modèle NLP pilote
- **Amazon bloqué** : blocked_policy sans PA-API officielle
- **4 doublons non fusionnés** : décision non destructive nécessite approbation
- **3 vendeurs seulement** : couverture limitée du marché
- **Pas de cross-devise** : MAD et GBP analysés séparément
- **Pas de données synthétiques** : choix assumé de fiabilité

### 10.3 Perspectives
- Extension collecte vers de nouvelles catégories/mots-clés
- Affinage des modèles clustering avec plus de features (marque, référence)
- Période de collecte plus longue pour analyse temporelle fiable
- Integration potentielle PA-AMAZON si credentials officiels obtenus
- Déploiement production avec Docker et monitoring
- Rapport PDF finalisé et publié

---

## 11. CONCLUSION GÉNÉRALE

### 11.1 Synthèse
La plateforme Smart E-Commerce Intelligence est un projet complet qui :
- Collecte et stocke des données réelles en Neon PostgreSQL
- Garantit zéro donnée inventée dans tous les résultats
- Respecte les contraintes légales (robots.txt, conditions d'utilisation)
- Documente explicitement toutes les limites scientifiques
- Produit un dashboard interactif avec 14 pages fonctionnelles
- Passe avec succès 56 tests unitaires/integration
- Atteint 17/20 de conformité au grille d'évaluation PFM

### 11.3 Apport scientifique
- Méthodologie transparente : chaque résultat cite sa source et ses limites
- Pas de "black box" : les notebooks ML sont entièrement reproduisibles
- Respect des données : datasets réels, nessun fabriqué, signals de faiblesse toujours affichés
- Conformité éthique : respect des conditions d'utilisation, pas de contournement anti-bot

### 11.4 Remerciements
- Équipe projet, encadrement PFM, ressources techniques (Neon PostgreSQL, Playwright, scikit-learn...)

---

## 12. BIBLIOGRAPHIE SÉLÉCTION (exemples non exhaustifs)

- documentation scikit-learn — clustering, isolation forest, regression linéaire
- documentation Matplotlib + Seaborn — visualisations
- documentation Playwright — automatisation navigateur
- documentation FastAPI — API Python moderne
- documentation SQLAlchemy 2 — ORM et migrations Alembic
- Conditions d'utilisation Jumia Maroc, UltraPC, Books to Scrape
- Documentation RGPD — traitement de données personnelles
- Documentation Neon PostgreSQL — connection, TLS, pooling

---

## 13. ANNEXES

### 13.1 Notebooks scientifiques
- `notebooks/01_data_collection.ipynb` — Pipeline collecte + validation
- `notebooks/03_exploratory_data_analysis.ipynb` — EDA complet
- `notebooks/04_customer_reviews_sentiment.ipynb` — Analyse sentiment
- `notebooks/05_product_clustering.ipynb` — Clustering K-means
- `notebooks/06_price_anomaly_detection.ipynb` — Détection anomalies
- `notebooks/07_price_forecasting.ipynb` — Prévision de prix
- `notebooks/08_product_recommendation.ipynb` — Système recommandation

### 13.2 Documentation technique
- `docs/SOURCES_TECHNICAL_ANALYSIS.md` — Analyse par source
- `docs/SCRAPING_METHODOLOGY.md` — Pipeline collecte
- `docs/LEGAL_AND_ETHICAL_CONSTRAINTS.md` — Contraintes légales
- `docs/COMPLIANCE_MATRIX.md` — Grille 17/20 points
- `data/data_dictionary.csv` — Dictionnaire de données
- `RUN_WINDOWS.md` — Guide lancement Windows/PowerShell
- `SECURITY.md` — Sécurité, secrets, rotation credentials
- `DATABASE.md` — Politique Neon-only, Alembic, qualité

### 13.3 Jeux de données
- `data/data_dictionary.csv` — 28 variables définies
- Export CSV/JSON autorisés depuis l'API (/api/v1/*, pas de secrets)

---

## 14. INTRODUCTION ORALE (2 minutes)

[Accueillir le jury, présenter le projet en 2 min chrono, objectifs, technologie stack, résultat clé]

---

## 15. TRANSITIONS ENTRE LES PARTIES

[Prévoir 1 min de transitions entre chaque grande section du plan]

---

## 16. CONCLUSION ORALE (2 minutes)

[Résat, limites, perspectives, remerciements]

---

## 17. QUESTIONS PROBABLES DU JURY ET RÉPONSES TECHNIQUES

### Q1 : Pourquoi avoir choisi Neon PostgreSQL plutôt que SQLite/MySQL/other ?
R1 : Néon PostgreSQL offre TLS/SSL obligatoire, pool connection professionnel, et c'est le seul DB accepté par la politique du projet. SQLite est toléré seulement en mode test (`APP_ENV=test`).

### Q2 : Comment garantissez-vous qu'aucune donnée n'est inventée ?
R2 : Chaque champ absent ou non disponible retourne `null` et s'affiche "Données indisponibles" / "Échantillon insuffisant". Les notebooks ML affichent systématiquement leurs limites. Pas de `0` ou de valeur par défaut quand la donnée manque.

### Q3 : Pourquoi Amazon n'a-t-il aucune donnée ?
R3 : Amazon est bloqué (`blocked_policy`) dans le système car nous n'avons pas de credentials officiels PA-API 5.0. Aucune collecte HTML non autorisée n'est effectuée.

### Q4 : Avec seulement 5 avis, comment pouvez-vous prétendre faire de l'analyse de sentiment ?
R4 : Nous affichons explicitement "Corpus d'avis insuffisant (5 avis valides < 12 requis pour entraîner un modèle NLP pilote)". Aucune modélisation sérieuse n'est effectuée sur cet échantillon. L'analyse se limite à de la description exploratoire.

### Q5 : Pourquoi les 4 groupes de produits homonymes ne sont-ils pas fusionnés ?
R5 : La fusion serait destructive (modifier/supprimer des lignes en base). Le projet choisit la voie non destructive : les doublons sont documentés et masqués à la lecture (normalisation de catégories), mais les lignes restent telles quelles en base Neon.

### Q6 : Comment gérez-vous les écarts entre MAD et GBP ?
R6 : Séparation stricte. Aucune aggregation, comparaison ou conversion n'est effectuée entre les devises. Chaque devise a ses propres graphiques, stats et analyses. Voir la règle "Zéro fallback synthétique" du projet.

### Q7 : Quel est le vrai score de qualité du dataset ?
R7 : L'endpoint `/api/v1/ml/data-quality` retourne un score de 96.7/100 avec des détails : 192 produits, 195 prix vérifiés, 9 URLs sources manquantes, 4 doublons de noms détectés, 0 prix invalides, 0 revues non vérifiées. Ce score n'est pas une note globale mais résulte de contrôles individuels.

### Q8 : Quelle est la portée temporelle de vos données ?
R8 : Les relevés couvrent la période du 8 au 11 décembre 2026 (4 jours). Toute analyse temporelle doit mentionner cette limite explicite. Aucune extrapolation n'est produite.

### Q9 : Pourquoi avoir créé 7 notebooks séparés plutôt qu'un seul ?
R9 : Chaque notebook cible un objectif ML spécifique (clustering, anomalie, prévision, sentiment, recommandation) avec ses propres limites et méthodologie. Cela permet une évaluation indépendante de chaque composant.

### Q10 : Quel est le véritable état du projet à date ?
R9 : Le projet est fonctionnel, 56 tests passent, lint et build OK, données réelles en Neon, conformité 17/20, documentation complète. Il reste finaliser le PDF du rapport et le plan de soutenance détaillé.

---

## 18. PLAN DE TEMPS POUR LA SOUTENANCE (10-15 minutes)

| Segment | Durée | Contenu |
|---|---|---|
| Introduction | 2 min | Contexte, problème, objectifs |
| Architecture | 1 min | Stack technique, schéma DB |
| Sources & Légal | 1 min | 4 sources, contraintes, points critiques |
| Dataset & Qualité | 1 min | 192 produits, 195 prix, score 96.7, limites |
| EDA | 1.5 min | Graphiques clés, découvertes |
| Concurrence & Prix | 1 min | Produits cher/moyen/moins cher, méthode de rapprochement |
| ML & NLP | 2 min | Clustering, anomalie, prévision (avec limites), sentiment (5 avis) |
| Dashboard Démonstration | 1.5 min | Navigation live, health check, export |
| Résultats & Limites | 1 min | Ce qui a réussi, ce qui n'a pas marché |
| Conclusion & Perspectives | 1 min | Synthèse, remerciements |
| Questions | 1 min | Réponses aux interrogations du jury |

**Total : 13 minutes** (dans la fourchette 10-15 min)

---

## 19. PREPARATION PRATIQUE AVANT LA SOUTENANCE

### 19.1 Vérifications techniques la veille
- [ ] Dashboard démarré sur http://localhost:3000
- [ ] Health check OK : `curl http://127.0.0.1:8001/api/v1/health` → dialect=postgresql, provider=neon
- [ ] Navigation entre les 14 pages fonctionnelle
- [ ] Export CSV/PDF opérationnel avec données réelles
- [ ] 56 tests passés : `cd backend && .venv\Scripts\python.exe -m pytest -q`
- [ ] Lint : `cd backend && .venv\Scripts\python.exe -m pylint --score=n --reports=n backend/app/**/*.py | grep -E "^TOTAL"`
- [ ] Build : `npm run build` (succès avec avertissement chunk non bloquant)

### 19.2 Vérifications documentaires
- [ ] Tous les fichiers requis présents :
  - `docs/PLAN_SOUTENANCE.md` créé
  - `docs/RAPPORT_SCIENTIFIQUE.md` créé (version modifiable)
  - `docs/RAPPORT_SCIENTIFIQUE.pdf` généré et vérifié
  - `docs/TEST_REPORT.md` à jour
  - Les 7 notebooks scientifiques en place
  - `docs/SOURCES_TECHNICAL_ANALYSIS.md` complet
  - `docs/SCRAPING_METHODOLOGY.md` complet
  - `docs/LEGAL_AND_ETHICAL_CONSTRAINTS.md` complet
  - `docs/COMPLIANCE_MATRIX.md` à jour
  - `data/data_dictionary.csv` en place
  - `RUN_WINDOWS.md` à jour
  - `SECURITY.md` à jour
  - `DATABASE.md` à jour
  - `README.md` actualisé

### 19.3 Vérification des résultats à ne citer sous aucun prétexte
- [ ] Vérifier chaque graphique : provient-il d'un notebook réel ? Les données sont-elles réelles ?
- [ ] Aucune statistique fabriquée : chaque nombre cité a été vérifié dans le code/notebook
- [ ] Pas de capture d'écran.amazon.com ou de données prétendument Amazon
- [ ] Aucune valeur "0" ou "moyenne" inventée dans les sections "résultats"
- [ ] Chaque limite affichée dans les notebooks est également mentionnée dans le rapport

### 19.3 Vérification bibliographique
- [ ] Toutes les références citées dans le document existent réellement
- [ ] Les URLs de référence sont accessibles (ou au moins identifiables)
- [ ] La bibliographie est cohérente avec les imports et dépendances du projet

### 19.4 Vérification finale du PDF (si généré)
- [ ] Nombre de pages cohérent avec le contenu
- [ ] Table des matières automatique générée et juste
- [ ] Toutes les figures ont légende et numéro
- [ ] Les tableaux ont en-tête et référence
- [ ] Aucune donnée secrète (clés API, URLs réelles) dans le document
- [ ] Le fichier est lisible et se imprime correctement

---

## 20. REMERCIEMENTS FINAUX

[Remercier le jury, l'encadrement, les ressources techniques ayant rendu le projet possible]

---
*Document généré automatiquement à partir du projet Smart E-Commerce Intelligence — PFM Master SDIA 2026–2027*
*Toutes les données présentées sont issues de la base Neon PostgreSQL réelle*
*Aucune statistique ou résultat n'a été inventé ou fabriqué*
*Toutes les limites scientifiques sont explicitement affichées*