# Guide du Système Professionnel de Génération de Rapports (PDF & Excel)

**Smart E-Commerce Intelligence — Phase 10**  
*Master SDIA — Faculté des Sciences de Meknès — Université Moulay Ismaïl*

---

## 1. Vue d'ensemble & Architecture

Le système de génération de rapports de **Smart E-Commerce Intelligence** permet d'exporter l'intégralité des données commerciales vérifiées et des analyses algorithmiques stockées dans **Neon PostgreSQL** sous deux formats professionnels prêts à l'usage exécutif :
1. **Rapport PDF Haute Qualité** (moteur ReportLab + visualisations matplotlib intégrées).
2. **Classeur Excel Multi-Feuilles Structuré** (moteur openpyxl avec 11 feuilles thématiques, filtres automatiques et volets figés).

### Règle d'Intégrité « REAL DATA ONLY »
- **Aucune donnée synthétique ou fictive :** Toutes les métriques (prix, moyennes, avis, vendeurs) proviennent exclusivement des tables Neon PostgreSQL.
- **Transparence algorithmique :** Les prévisions et recommandations sont expressément identifiées comme des estimations statistiques calculées, et ne sont jamais présentées comme des observations empiriques réelles.
- **Gestion des états vides :** Si un filtre ne correspond à aucun enregistrement ou si un modèle ML n'a pas encore été entraîné, les rapports affichent explicitement « *Aucune donnée réelle disponible* » au lieu d'interpoler des valeurs factices.

---

## 2. Bibliothèques Techniques Utilisées

| Bibliothèque | Rôle Technique | Justification du Choix |
|---|---|---|
| **ReportLab (v5.1+)** | Moteur de rendu PDF vectoriel | Standard industriel Python pour la mise en page documentaire, tableaux paginés (`Platypus`), en-têtes/pieds de page et numérotation dynamique à deux passes (`NumberedCanvas`). |
| **openpyxl (v3.1+)** | Moteur de création de classeurs `.xlsx` | Permet de créer des classeurs multi-feuilles avec styles personnalisés, auto-filtres, gel des volets (`freeze_panes`) et liens hypertextes sans dépendance bureautique externe. |
| **matplotlib (v3.11+)** | Génération de graphiques haute définition | Rendu graphique vectoriel/bitmap en mode headless (`Agg`) exporté en mémoire vive (`io.BytesIO`) puis incorporé dans le flux ReportLab. |
| **FastAPI + SQLAlchemy** | Backend REST & ORM | Endpoints dédiés avec réponses en flux (`Response` / `StreamingResponse`) et filtrage paramétré via SQLAlchemy 2.0. |

---

## 3. Spécification des Endpoints Backend

Tous les endpoints sont préfixés par `/api/v1` et sont disponibles via le backend FastAPI.

### 3.1. Aperçu Dynamique (`POST /api/v1/reports/preview`)
Calcule et retourne la synthèse des enregistrements qui seront inclus dans le document avant de lancer la génération lourde.
- **Corps de la requête (JSON) :**
  ```json
  {
    "title": "SMART E-COMMERCE INTELLIGENCE",
    "period": "all",
    "source": "all",
    "category": "all",
    "sections": [
      "executive_summary",
      "product_analysis",
      "price_analysis",
      "competitor_analysis",
      "customer_reviews",
      "ai_ml",
      "data_sources"
    ]
  }
  ```
- **Réponse :** `ReportPreviewOut` avec compteurs de produits, relevés de prix, avis, vendeurs, sources actives et échantillon des premiers produits.

### 3.2. Téléchargement PDF (`POST /api/v1/reports/pdf`)
- **Corps :** `ReportFilterRequest`
- **Réponse :** Flux binaire `application/pdf`
- **En-têtes HTTP :**
  - `Content-Disposition: attachment; filename="rapport_ecommerce_YYYYMMDD_HHMMSS.pdf"`
  - `Content-Type: application/pdf`

### 3.3. Téléchargement Excel (`POST /api/v1/reports/excel`)
- **Corps :** `ReportFilterRequest`
- **Réponse :** Flux binaire `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`
- **En-têtes HTTP :**
  - `Content-Disposition: attachment; filename="rapport_ecommerce_YYYYMMDD_HHMMSS.xlsx"`

---

## 4. Structure Détaillée du Rapport PDF

Le document PDF généré respecte les normes graphiques et éditoriales professionnelles :
1. **Page de couverture :**
   - Titre principal et sous-titre de l'étude.
   - Métadonnées complètes : date/heure de génération (UTC), période couverte, source principale, base Neon cible.
   - Mention légale de conformité automatique et avertissement d'intégrité des données.
   - Rupture de page (`PageBreak`).
2. **Sommaire Exécutif :**
   - Tableau synthétique des sections du rapport avec descriptif et pagination.
3. **Section 1 — Résumé Exécutif :**
   - Cartes d'indicateurs macro : Total produits vérifiés, Prix collectés, Avis authentiques, Vendeurs actifs, Sources actives.
   - Synthèse des observations principales réelles.
4. **Section 2 — Analyse Détaillée des Produits :**
   - Tableau structuré : ID, Nom, Catégorie, Marque, Prix observé, Devise, Vendeur, Disponibilité, URL source.
5. **Section 3 — Analyse Tarifaire & Dispersion des Prix :**
   - Statistiques par devise (Min, Max, Moyenne, Écart-Type sans mélange de devises).
   - Graphique haute résolution intégré représentant la distribution des prix moyens en MAD par catégorie.
6. **Section 4 — Analyse Concurrentielle :**
   - Tableau comparatif des vendeurs : Marchand, Plateforme, Produits suivis, Prix moyen observé.
7. **Section 5 — Avis Clients & Réputation :**
   - Corpus d'avis authentiques, note moyenne observée (/5), ventilation par étoiles (1 à 5★) et citations d'avis avec auteur et source.
8. **Section 6 — Intelligence Artificielle & Machine Learning :**
   - Revue méthodique des 5 modules : Segmentation K-Means, Analyse de sentiments TF-IDF, Détection d'anomalies Isolation Forest, Prévisions temporelles Ridge et Recommandations tarifaires.
   - Pour chaque module : Méthode, Volume d'échantillons réels, Résultats/Métriques, et **Limites Scientifiques explicites**.
9. **Section 7 — Sources et Qualité des Données :**
   - Traçabilité des jobs d'automatisation, statut de collecte, respect de `robots.txt` et horodatages.
10. **Conclusion & Synthèse Décisionnelle :**
    - Synthèse neutre fondée sur les faits observés.
11. **Pied de page dynamique :**
    - Numérotation « Page X sur Y » sur toutes les pages de contenu via la classe `NumberedCanvas`.

---

## 5. Structure du Classeur Excel (.xlsx)

Le fichier Excel contient **11 feuilles thématiques** organisées et préconfigurées :
1. `Résumé` : Indicateurs globaux, métriques clés et paramètres d'extraction.
2. `Produits` : Catalogue intégral des produits filtrés avec URLs cliquables et formats monétaires.
3. `Prix` : Snapshots temporels de prix avec date et heure précises de collecte.
4. `Vendeurs` : Liste des marchands identifiés, plateformes et sites web officiels.
5. `Avis` : Retours clients réels avec notes de 1 à 5, textes complets et vérification.
6. `Sentiments` : Prédictions de polarité NLP et scores de confiance.
7. `Clustering` : Regroupements de produits par segment tarifaire et distances aux centres.
8. `Anomalies` : Relevés aberrants identifiés par Isolation Forest / IQR.
9. `Prévisions` : Projections tarifaires futures à 3 pas (modèle Ridge indicatif).
10. `Recommandations` : Suggestions de prix et positionnement par rapport au marché.
11. `Sources` : Journal d'exécution des jobs de collecte et audits de conformité.

### Caractéristiques de Mise en Forme Excel :
- **En-têtes sombres (`#0F172A`)** avec texte blanc contrasté en gras.
- **Volet supérieur figé (`freeze_panes = "A2"`)** pour faciliter le défilement dans les grands volumes.
- **Filtres automatiques Excel** activés sur la ligne d'en-tête de chaque feuille.
- **Alternance de couleurs (zebra striping `#F8FAFC`)** pour le confort visuel.
- **Formats de nombres stricts :** monétaire (`#,##0.00`), entiers (`#,##0`), dates (`YYYY-MM-DD HH:MM:SS`).
- **Liens hypertextes natifs** vers les pages sources des produits et marchands.

---

## 6. Utilisation depuis l'Interface Frontend

1. Accédez à la page **Reports & Export** dans le menu de navigation.
2. La section principale **« Générer un rapport professionnel »** vous permet de :
   - Personnaliser le titre du document.
   - Sélectionner la période temporelle (Toutes les dates, 7j, 30j, 90j).
   - Filtrer par source ou par catégorie.
   - Activer ou désactiver les sections spécifiques du rapport.
3. L'encart **Aperçu du contenu avant génération** met à jour en temps réel le nombre exact de produits, prix, avis et indicateurs qui seront inclus.
4. Cliquez sur :
   - **Générer PDF** pour télécharger le rapport imprimable format A4.
   - **Générer Excel** pour télécharger le classeur analytique complet.
   - **Générer les deux formats** pour déclencher le téléchargement simultané des deux fichiers.

---

## 7. Validation & Tests Automatisés

Le système de génération de rapports est couvert par une suite de tests unitaires et d'intégration (`backend/app/tests/test_reports.py`) :
- **Validation du format PDF :** Vérification de l'en-tête binaire `%PDF` et de la présence des polices et graphiques.
- **Validation du format Excel :** Chargement et inspection du classeur via `openpyxl`, vérification des 11 feuilles obligatoires et des types de cellules.
- **Test avec base vide :** Génération sans erreur, affichage du message « Aucune donnée réelle disponible », zéro injection de données factices.
- **Test des filtres :** Cohérence des compteurs d'aperçu avec la base de données.
