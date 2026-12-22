# Sources de Données & Politique de Collecte

## 1. Inventaire des Sources

| Identifiant | Plateforme | URL | Statut | Devise | Politique & Limites |
|---|---|---|---|---|---|
| `jumia` | Jumia Maroc | `https://www.jumia.ma` | Opérationnel (selon `robots.txt`) | `MAD` | Délai minimal configuré (`2.5s`), vérification `robots.txt` à chaque page, arrêt immédiat (`blocked_policy`) sur HTTP `403`/`429` ou CAPTCHA. |
| `ultrapc` | UltraPC Maroc | `https://www.ultrapc.ma` | Opérationnel (selon `robots.txt`) | `MAD` | Extraction PrestaShop, URL produit obligatoire, disponibilité détectée sans présomption `in_stock`. |
| `authorized_catalog` | Books to Scrape | `https://books.toscrape.com` | Opérationnel (source éducative) | `GBP` | Source ouverte pédagogique uniquement — jamais présentée comme donnée du marché marocain. |
| `amazon` | Amazon FR/EU | `https://www.amazon.fr` | **Bloqué par conformité (`blocked_policy`)** | `EUR` | Aucun scraping HTML non autorisé ni contournement anti-bot ; nécessite un client officiel PA-API 5.0 signé. |

## 2. Garanties de Collecte

- **Anti-SSRF & redirections** : toutes les URL cibles, `robots.txt` et redirections HTTP (`301`/`302`, max 3 sauts) sont validés contre les plages IP privées/loopback/link-local (`BaseScraper._safe_get`).
- **Parsing tarifaire multi-format** : extraction du premier jeton numérique valide, gestion des formats `1.299`, `1.299,99`, `2,149.00` et `129,00`, rejet des valeurs non finies ou `<= 0`.
- **Aucune invention de données** : si une date d'avis ou une URL produit manque, l'enregistrement est ignoré ou marqué `unverified` (`Non disponible` côté interface).
- **Transaction atomique avec rollback** : toute erreur SQL durant l'ingestion exécute `db.rollback()` avant de clôturer le `ScrapingJob` au statut `failed`.
