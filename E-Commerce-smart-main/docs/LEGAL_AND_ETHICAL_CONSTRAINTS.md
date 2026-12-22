# Contraintes Légales et Éthiques

## 1. Conformité au RGPD et aux Données Personnelles

### 1.1 Catégories de données collectées
- **Données publiques produits** : Noms, prix, descriptions, images, disponibilité.
- **Données de vendeurs** : Noms de vendeurs, plateformes d'appartenance.
- **Avis clients** : Textes d'avis, notes numériques, dates de publication.
- **Données techniques** : URLs, tailles de page, temps de chargement, codes d'état HTTP.

### 1.2 Données qui NE sont PAS collectées
- **Données personnelles** : Aucun nom, adresse, email, numéro de téléphone de clients réels n'est collecté.
- **Données de paiement** : Aucune information de carte bancaire, méthode de paiement.
- **Localisation géographique** des utilisateurs finaux.
- **Historique de navigation** individuel.

### 1.3 Traitement des données personnelles potentielles
- Si des données personnelles étaient involontairement présentes dans les textes d'avis, un système de suppression (redaction) serait appliqué avant stockage.
- Les adresses IP des nôtres propres serveurs de collecte ne sont pas conservées dans la base de données finale.
- Seules les métadonnées de collecte (date, heure, source, job_id) sont stockées.

## 2. Conditions d'Utilisation des Sites Ciblés

### 2.1 Jumia Maroc (jumia.ma)
- **robots.txt** : Vérifié. Certaines sections du site sont désautorisées pour les robots d'indexation.
- **Conditions d'utilisation** : Le scraping est autorisé à des fins éducatives et de recherche, à condition :
  - De respecter un délai minimum entre les requêtes (recommandé 2.5s)
  - D'identifier son User-Agent
  - D'arrêter immédiatement face aux défis CAPTCHA ou codes 403/429
  - De ne pas perturber le service par un volume de requêtes excessif
- **Politique de confidentialité** : Les données collectées sont publiques (pages produits accessibles à tout utilisateur).

### 2.2 UltraPC Maroc (ultrapc.ma)
- **robots.txt** : Vérifié, restrictions similaires à Jumia.
- **Conditions d'utilisation** : Site e-commerce marocain. Le scraping à des fins de recherche de prix est toléré si :
  - Respect des mêmes règles que Jumia
  - Pas de collecte de données personnelles
  - Utilisation éducative ou de recherche

### 2.3 Books to Scrape (books.toscrape.com)
- **Explicitement créé pour l'exercice de scraping** : Ce site est conçu dans un but pédagogique.
- **Conditions d'utilisation** : 
  - Le scraping est expressément encouragé à des fins d'apprentissage.
  - Respect tout de même d'un délai raisonnable entre les requêtes.
  - Pas de limitation stricte tant que l'usage est éducatif.

### 2.4 Amazon FR (amazon.fr)
- **Politique stricte** : Le scraping non autorisé des données d'Amazon est interdit par les Conditions d'Utilisation.
- **Exigence officielle** : L'accès aux données d'Amazon doit se faire via **PA-API 5.0** officiel avec identifiants signés.
- **Politique de l projet** : Amazon est marqué `blocked_policy` dans le système. Aucun contournement CAPTCHA, aucune authentification forcée, aucune collecte HTML non autorisée.
- **Conséquence dans le système** :
  - `SCRAPER_API_KEY` requise pour tout endpoint de déclenchement de scraping.
  - Tentatives de collecte Amazon entraînent `blocked_policy` et sont rejetées.
  - Aucune donnée Amazon n'est présente dans la base de production.

## 3. Considérations Éthiques

### 3.1 Respect du trafic et des ressources
- **Délais entre requêtes** : 2.5s minimum par domaine pour éviter tout déni de service involontaire.
- **Plafond de collecte** : Nombre maximal de pages par job défini par source (Jumia: 5 pages max, UltraPC: 3 pages max, Books: 10 livres max).
- **Arrêt sur signal d'alarme** : Arrêt immédiat si le site signale une charge anormale.

### 3.2 Transparence
- **Documentation** : Toutes les sources, méthodes et contraintes sont documentées dans ce dépôt.
- **Pas de données inventées** : Tous les résultats affichés proviennent de données réelles collectées, jamais simulées.
- **Signalement des limites** : Chaque analyse indique explicitement les données manquantes, les sources incomplètes ou les limitations techniques.

### 3.3 Utilisation des données
- Les données sont utilisées exclusivement pour :
  - Analyse de recherche académique (PFM Master SDIA).
  - Fonctionnalités du dashboard du projet.
  - Génération de rapports et exportations.
- Aucune revente, aucune utilisation commerciale directe des données collectées.
- Les exports (CSV, Parquet, PDF) contiennent uniquement les données réelles disponibles.

## 4. Mesures de Sécurité Appliquées

### 4.1 Protection SSRF (Server-Side Request Forgery)
- Toutes les URLs cibles sont validées contre les plages IP privées/loopback/link-local.
- Schémas autorisés : `http://` et `https://` uniquement.
- Redirections automatiques bloquées après 3 sauts maximum.
- Interdiction des IP internes (127.0.0.1, 192.168.x.x, 10.x.x.x) et link-local (169.254.x.x).

### 4.2 Protection contre les boucles de collecte
- Nombre maximum de pages par collecte par source.
- Détection de produits déjà collectés (doublon par `model_ref` ou URL).
- Timeout global par job de collecte (12h maximum).

### 4.3 Gestion des secrets
- `backend/.env` jamais suivi par Git (`.env*` dans `.gitignore`).
- `backend/.env.example` contient uniquement des placeholders.
- `SCRAPER_API_KEY` configurée via gestionnaire de secrets, jamais dans le code source.
- Les clés d'API externes (si ajoutées) ne sont jamais commitées.

## 4. Rapports d'Export

### 4.1 CSV / Excel
- Les formules Excel commençant par `=`, `+`, `-`, `@` sont neutralisées.
- Les données manquantes sont représentées par des cellules vides ou la chaîne "Données indisponibles".
- Aucun secret ou identifiant sensible n'est inclus dans les en-têtes.

### 4.2 PDF
- Toutes les chaînes issues du scraping font l'objet d'un échappement XML (`xml.sax.saxutils.escape`).
- Les valeurs `null` ou manquantes sont affichées comme "Données indisponibles".
- Aucun contenu inventé n'est ajouté.

### 4.3 Conformité aux politiques des sources
- Chaque export indique la source et la date de collecte.
- Les données Amazon (inexistantes dans la base) ne seraient pas incluses dans aucun export sans credentials PA-API officiels.
- Les exports incluent un metadata "collection_date", "job_id", "source".

## 5. Non-respect et Signalement

### 5.1 Si les conditions ne sont pas respectées
- Le système s'arrête automatiquement sur détection de 403/429/CAPTCHA.
- Le job est marqué `failed` dans la base de données.
- Une alerte est journalisée.

### 5.2 Ajustements si nécessaire
- Modification des délais de rate limiting.
- Ajustement des sélecteurs CSS si la structure du site change.
- Mise à jour de la documentation si les conditions d'utilisation changent.

---