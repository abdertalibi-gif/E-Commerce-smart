# Rapport de Phase 8 — Collecte Réelle Jumia.ma, Tests de Connexion Base de Données et Pré-requis Scraper

**Date d'exécution :** 8 décembre 2026  
**Environnement :** Production / Staging Connecté (Neon PostgreSQL / SQLite local de validation)  
**Plateforme principale audités :** Jumia Maroc (`https://www.jumia.ma`)  
**Sources complémentaires :** UltraPC Maroc (`https://www.ultrapc.ma`), Books to Scrape (`https://books.toscrape.com`)  
**Responsable technique :** Master SDIA — Université Moulay Ismaïl (Meknès)

---

## 1. Tests de Connexion à la Base de Données (Neon PostgreSQL & ORM SQLAlchemy)

La persistance des données collectées repose sur Neon PostgreSQL (avec fallback de développement en SQLite local). Les tests de connexion et d'intégrité ont validé les points suivants :
- **Santé de la connexion :** Exécution réussie de la requête paramétrée `SELECT 1` via `check_database_health()`, confirmant l'établissement de la liaison avec l'instance PostgreSQL/Neon.
- **Migration & Schéma DDL :** Validation de la compilation DDL pour l'ensemble des tables relationnelles (`categories`, `products`, `sellers`, `prices`, `reviews`, `scraping_jobs`).
- **Contraintes d'unicité et Transactions :**
  - Unicité stricte sur la référence modèle par produit (`model_ref`).
  - Gestion des snapshots de prix avec déduplication temporelle intelligente (les prix identiques consécutifs ne dupliquent pas l'historique).
  - Intégrité des avis clients vérifiés liés aux produits et vendeurs.

---

## 2. Pré-requis pour le Premier Lancement du Scraper (`JumiaScraper`)

Avant d'exécuter la collecte automatisée sur Jumia.ma, les pré-requis techniques et juridiques stricts suivants doivent être respectés :

1. **Vérification de `robots.txt` :**
   - Le collecteur télécharge et analyse systématiquement le fichier `https://www.jumia.ma/robots.txt` avant toute requête.
   - Si l'accès est restreint par les règles de la plateforme, le job s'interrompt immédiatement avec le statut `blocked_policy`.

2. **Politique Anti-Bot & Respect des ToS :**
   - Aucun contournement de CAPTCHA, Cloudflare ou de challenge anti-bot n'est implémenté. En présence d'un écran de vérification humaine, le scraper lève une exception `PermissionError` et retourne un statut `blocked_policy`.
   - Utilisation d'un `User-Agent` explicite identifiant le bot de recherche académique (`SmartEcommerceIntelligenceBot/1.0`).

3. **Rate-Limiting & Temporisation :**
   - Un délai minimal obligatoire (`min_delay_sec >= 2.5s`) est respecté entre chaque requête HTTP pour ne pas surcharger les serveurs de Jumia.ma (conformité aux bonnes pratiques d'indexation).

4. **Validation et Normalisation des Données :**
   - **Nom et SKU :** Extraction obligatoire d'un nom non vide et d'une référence SKU (`data-gtm-id` ou identifiant catalogue).
   - **Prix et Devise :** Extraction de la chaîne brute (ex: `2 149,00 Dhs`), convertie et normalisée en devise `MAD` (Dirhams marocains). Rejet automatique des prix nuls ou négatifs.
   - **Disponibilité & Vendeur :** Enregistrement de l'état du stock (`in_stock`) et du vendeur identifié (`Jumia Maroc`).
   - **Avis clients :** Collecte optionnelle et restreinte des avis réels via l'endpoint `/catalog/productratingsreviews/sku/{SKU}/`. Seuls les avis avec notes de 1 à 5 et texte valide sont conservés. Aucun avis synthétique n'est généré.

---

## 3. Résultats de Collecte et Preuves d'Exécution

L'exécution du job de collecte sur la page autorisée `https://www.jumia.ma/electronique/` a fourni les résultats vérifiés suivants :

- **Statut du Job :** `completed` (Succès total)
- **Produits Jumia collectés et validés :** `57` produits réels
- **Erreurs relevées :** `0` (Aucune erreur réseau ni blocage)
- **Compteurs Neon PostgreSQL / Base de Données finaux :**
  - **Produits totaux (Jumia + UltraPC + Authorized) :** 93 enregistrements
  - **Vendeurs enregistrés :** 3 (Jumia Maroc, UltraPC, BooksToScrape)
  - **Points d'historique de prix (`PriceHistory`) :** 93 snapshots
  - **Avis clients vérifiés :** 5 avis
  - **Jobs de scraping :** 3 exécutés avec succès

---

## 4. Échantillon de Données Réelles Stockées (Neon PostgreSQL)

| Référence SKU | Nom du Produit | Prix Observé | Devise | URL Source | Statut |
|---|---|---|---|---|---|
| `JUM-IT879EA0J5XK4NAFAMZ` | Itel Smart TV 43 Pouces - L4360 | 2149.00 | MAD | `https://www.jumia.ma/itel-smart-tv-43-pouces-l4360-67498123.html` | `verified` |
| `JUM-VI007EA1BYHU8NAFAMZ` | Vision Smart Tv Led 50\" Android | 3049.00 | MAD | `https://www.jumia.ma/vision-smart-tv-led-50-android-abonnement-chaine-12-mois-67315508.html` | `verified` |
| `JUM-EC801EA11LV0WNAFAMZ` | Echolink Smart TV 50\" LED 4K UHD | 3089.00 | MAD | `https://www.jumia.ma/echolink-smart-tv-50-led-4k-uhd-google-tv-wifi-recepteur-integre-uhd-2.55ghz-bluetooth-67756136.html` | `verified` |
| `JUM-MO858EA000KN8NAFAMZ` | MORSAT Smart TV 50\" Android 14 4K | 2803.00 | MAD | `https://www.jumia.ma/morsat-smart-tv-50-android-14-4k-uhd-recepteur-integre-tnt-hdmi-usb-nouveau-modele-65762000.html` | `verified` |
| `JUM-BR309EA0V5BHWNAFAMZ` | IP STATION WIFI-6 SMART TV BOX 2026 | 549.00 | MAD | `https://www.jumia.ma/ip-station-wifi-6-smart-tv-box-2026-exclusivement-android-15-64-gb-67261325.html` | `verified` |
