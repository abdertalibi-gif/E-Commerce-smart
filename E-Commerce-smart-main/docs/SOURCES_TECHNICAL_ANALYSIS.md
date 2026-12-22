# Analyse Technique des Sites Web

## 1. Jumia Maroc (jumia.ma)

### 1.1 Structure HTML
- **Sélecteurs de produits** : Les produits sont contenus dans des éléments avec classe `_paxs` (résultat de recherche) ou `_1AtVbV` (produit individuel).
- **Prix** : Format `<div class="prc">` contenant le prix, souvent avec le symbole DH (Dirhams) ou MAD mentionné dans le texte.
- **Nom du produit** : `<h3>` ou `<div class="name">` contenant le titre du produit.
- **Vendeur** : `<div class="sellername">` ou `<span>` avec le nom du vendeur.
- **Note client** : `<div class="stars">` avec des étoiles remplies/non remplies, et `<div class="rate">` pour la note numérique.
- **Image** : `<img class="img" src="URL">` avec URL relative qui devient absolue via le protocole de la page.

### 1.2 Données statiques vs dynamiques
- **Statique** : Structure HTML de base, liens vers les produits, noms de produits apparents.
- **Dynamique** : Prix qui peuvent être modifiés par JavaScript après chargement, disponibilité stock qui dépend de l'état du panier, prix promotionnels appliqués dynamiquement.

### 1.3 API JavaScript accessibles
- **Aucune API JSON publique** n'est documentée par Jumia pour l'accès aux prix.
- Les requêtes de recherche génèrent des URLs du type `https://www.jumia.ma/catalog/?q=mot-clé` qui renvoient du HTML.
- Des paramètres de pagination sont visibles dans l'URL.

### 1.4 Pagination
- La pagination s'effectue via des liens numériques en bas de page.
- Les URLs de paginations suivent le modèle `page-2`, `page-3`, etc. dans l'URL.
- Un nombre limité de pages est disponible (souvent 1-5 pages maximum par recherche).

### 1.5 Difficultés de collecte
- **Anti-bot** : Jumia détecte et bloque les requêtes automatisées par IP.
- **User-Agent requis** : Un User-Agent réaliste est nécessaire pour éviter le blocage immédiat.
- **Redirections** : Les URLs de redirection vers des pages de connexion ou de panier doivent être gérées.
- **Formatage de prix** : Les prix sont formatés différemment selon les produits (1.299 DH, 2 500 MAD, etc.) et doivent être normalisés.
- **Suppression de caractères** : Retrait des symboles monétaires, espaces, et conversion des virgules en points.

### 1.6 Choix de l'outil de collecte
- **Requests + BeautifulSoup** : Suffisant pour la collecte initiale de la structure des produits, noms et prix apparents.
- **Playwright** : Requis pour contourner le challenge anti-bot, exécuter JavaScript et récupérer les prix dynamiquement mis à jour.
- **Décision** : Utiliser Playwright pour les collecte principales là où JavaScript modifie les prix ou la disponibilité,Requests pour les pages de catégorie simples.

### 1.7 Conditions d'utilisation et restrictions
- **robots.txt** : Jumia.ma dispose de directives qui restreignent le scraping automatisé.
- **Conditions d'utilisation** : Le scraping doit respecter les limites de fréquence et ne pas perturber le service.
- **User-Agent** : Doit être identifiable et réaliste.
- **Arrêt sur défi** : Arrêt immédiat face aux défis CAPTCHA ou aux codes d'état 403/429.

### 1.8 Informations réellement accessibles
- Noms de produits
- Prix (sous format numérique après nettoyage)
- Nom des vendeurs
- Disponibilité (in_stock/out_of_stock)
- Notes clients et nombre d'avis
- Images produits
- Références produit (model_ref)

### 1.9 Fiche technique Jumia
| Champ | Type | Source HTML | Traitement |
|---|---|---|---|
| product_name | string | `.name` | Nettoyage espaces, caractères spéciaux |
| price | float | `.prc` | Suppression symbole DH/monnaie, conversion |
| seller_name | string | `.sellername` | Texte brut |
| availability | string | Stock status | in_stock / out_of_stock / unverified |
| rating | float | `.stars` | Extraction note sur 5 |
| review_count | int | `.rate` | Nombre d'avis |
| product_image | string | `<img src>` | URL absolue |
| model_ref | string | Donnée caché ou URL | Référence interne |

---

## 2. UltraPC (ultrapc.ma)

### 2.1 Structure HTML
- **Sélecteurs de produits** : Structure PrestaShop avec classes `.product-name`, `.price`, `.availability_default`.
- **Prix** : Format standard PrestaShop dans `<span class="price">`.
- **Nom du produit** : `<h3 class="product-name">` ou `<a>`.
- **Vendeur** : Souvent la même que la plateforme (UltraPC).
- **Image** : `<img class="product-image" src="URL">`.

### 2.2 Données statiques vs dynamiques
- **Statique** : Structure PrestaShop est principalement statique côté serveur.
- **Dynamique** : Certains filtres et tris s'effectuent via JavaScript.

### 2.3 API JavaScript accessibles
- Aucune API JSON publique n'est disponible.
- Le site utilise des formulaires de recherche classiques.

### 2.4 Pagination
- Navigation par pages avec liens `Next` et numéros de page.
- Limité par les catégories et la disponibilité.

### 2.5 Difficultés de collecte
- Structure PrestaShop légèrement différente de Jumia.
- Prix parfois avec réduction "old_price" / "new_price" à gérer.
- Disponibilité indiquée par icônes plutôt que par texte lisible.

### 2.6 Choix de l'outil
- **Requests + BeautifulSoup** : Suffisant pour UltraPC étant donné la structure relativement statique.
- **Playwright** : Non requis sauf pour des cas spécifiques de JavaScript.

### 2.7 Conditions d'utilisation
- Respecter `robots.txt` de la plateforme.
- User-Agent identifiable.
- Pas de bombardement de requêtes.

### 2.8 Informations réellement accessibles
- Noms de produits
- Prix (avec anciennes et nouvelles prix)
- Disponibilité
- Images

---

## 3. Books to Scrape (books.toscrape.com)

### 3.1 Structure HTML
- Site éducatif avec structure très régulière.
- **Produits** : `.product_pod` contenant tout l'information.
- **Prix** : `<p class="price_color">` avec format `£XX.XX`.
- **Titre** : `<h3>` dans l'élément du produit, lien vers la page détail.
- **Disponibilité** : `<p class="availability">` avec texte "In stock", "Out of stock", etc.

### 3.2 Données statiques vs dynamiques
- Entièrement statique. Aucun JavaScript complexe.

### 3.3 API JavaScript accessibles
- Aucune. Site statique génération HTML pure.

### 3.4 Pagination
- Pagination par bouton "Next" avec URL `catalogue/page-3.html`, etc.

### 3.5 Difficultés de collecte
- Très peu de difficultés compte donné la nature éducative du site.
- La structure régulière facilite le parsing.

### 3.6 Outil de collecte
- **Requests + BeautifulSoup** : Suffisant, le site est statique.

### 3.7 Conditions d'utilisation
- Ce site est explicitement créé pour l'exercice de scraping éducatif.
- Respecter tout de même les limites raisonnables.

### 3.8 Informations réellement accessibles
- Titre du livre
- Prix en livres (£)
- Disponibilité
- URL de la page détail
- Couverture du livre (image)

---

## 4. Amazon FR (amazon.fr)

### 4.1 Structure HTML
- Structure complexe avec de nombreuses classes CSS dynamique (styles hashés).
- **Produits** : Dans des divs avec des classes comme `s-result-item`, `puis-reultign`).
- **Prix** : Plusieurs formats selon le type de produit :
  - `<span class="a-price-whole">` pour la partie entière
  - `<span class="a-price-fraction">` pour la décimale
  - `<span class="a-offscreen">` pour le prix complet avec devise
- **Titre** : `<span id="productTitle">` ou `<h1 id="title">`.
- **Vendeur** : `<div class="a-row a-size-small">` ou dans la section "Expédition de".
- **Disponibilité** : `<span class="a-text-strike">` ou texte "En stock".
- **Note** : `<i class="a-icon-star-small a-icon-star-a-star">` et `<span class="a-icon-alt">4.5 sur 5</span>`.

### 4.2 Données statiques vs dynamiques
- Une grande partie du contenu est chargées via JavaScript après le rendu initial.
- Les prix et la disponibilité sont souvent modifiés par AJAX.

### 4.3 API JavaScript accessibles
- **Aucune API publique** officielle n'est accessible sans PA-API 5.0.
- Des requêtes GraphQL peuvent être observées dans le réseau navigateur, mais nécessitent authentification.

### 4.4 Pagination
- Navigation par pages avec `data-page` attributs.
- Résultats illimités avec "Load more" button.

### 4.5 Difficultés de collecte
- **Anti-bot très sophistiqué** : CAPTCHA, défis JS, detection d'IP.
- **User-Agent rotation** nécessaire.
- **Problèmes de conformité** : Le scraping HTML non autorisé violette les conditions d'utilisation.
- **Frais de données** : Les prix varient selon la région, la devise, et la disponibilité en temps réel.

### 4.6 Choix de l'outil
- **Playwright** : Indispensable pour contourner les défis anti-bot.
- **Requests** : Suffisant uniquement pour des tests basiques qui se font bloquer immédiatement.
- **Décision** : Amazon reste bloqué (`blocked_policy`) sans identifiants PA-API officiels.

### 4.7 Conditions d'utilisation
- Conditions d'utilisation d'Amazon interdisent le scraping non autorisé.
- Exigences PA-API 5.0 avec crédentials OAuth.
- Aucune contournement CAPTCHA ou authentification forcée.

### 4.8 Informations réellement accessibles (sans PA-API)
- Aucune donnée fiable via scraping HTML standard.
- Les tentatives de collecte entraînent blocage immédiat ou CAPTCHA.
- Données théoriquement visibles mais inaccessibles de manièreprogrammatique fiable.

---

## 5. Synthèse comparée des sources

| Source | Outil requis | Pagination | Anti-bot | Données accessibles | Statut |
|---|---|---|---|---|---|
| Jumia Maroc | Playwright+Requests | Limité (5 pages max) | Modéré | Prix, nom, vendeur, disponibilité | Actif (149 produits) |
| UltraPC | Requests+BS | Pages standards | Faible | Prix, nom, disponibilité | Actif (23 produits) |
| Books to Scrape | Requests+BS | Pages paginées | Très faible | Titre, prix, disponibilité | Actif (20 produits) |
| Amazon FR | Playwright only | Illimité | Très fort | Presque rien (blocked) | Bloqué (policy) |

**Note** : Books to Scrape est une source pédagogique, pas du marché marocain. Amazon est bloqué sans PA-API officielle.

---