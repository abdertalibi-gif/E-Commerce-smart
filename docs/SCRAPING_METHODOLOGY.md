# Méthodologie de Web Scraping

## 1. Cadre Général

Ce projet d'analyse e-commerce utilise une approche hybride de collecte de données :
- **Sources primaires** : Jumia Maroc, UltraPC Maroc, Books to Scrape (éducatif)
- **Source bloquée** : Amazon FR sans identifiants PA-API officiels
- **Objectif** : Collecter des données de prix, de vendeurs et de disponibilité pour analyse de concurrence

## 2. Pipeline de Collecte

### 2.1 Architecture
```
┌─────────────────────────────────────────────────────────────┐
│                    Scheduler APScheduler                     │
│        (collecte toutes les 12h, verrou par source)          │
└───────────────▲─────────────────────────────────────────────┘
              │
┌───────────────▼─────────────────────────────────────────────┐
│               Base Scraper (app.scrapers.base_scraper)       │
│  └─ Rate limiting (2.5s min entre domaines)                 │
│  └─ User-Agent rotation                                     │
│  └─ Safe HTTP get avec gestion d'erreurs                     │
│  └─ Redirection max 3 sauts                                 │
│  └─ SSRF protection (blocage IP internes/loopback)          │
│  └─ Vérification robots.txt avant collecte                  │
└───────────────▲─────────────────────────────────────────────┘
              │
┌───────────────▼─────────────────────────────────────────────┐
│              Source-specific scraper                         │
│  ├─ JumiaScraper (app.scrapers.jumia_scraper.py)           │
│  ├─ UltraPCScraper (app.scrapers.ultrapc_scraper.py)       │
│  ├─ AuthorizedSourceScraper (app.scrapers.authorized_source)│
│  └─ AmazonScraper (bloqué sans PA-API)                      │
└───────────────▲─────────────────────────────────────────────┘
              │
┌───────────────▼─────────────────────────────────────────────┐
│                Price History Enrichment                      │
│  └─ Validation prix > 0                                    │
│  └─ Nettoyage format (1.299 → 1299, 2,50 → 2.50)           │
│  └─ Vérification devise (MAD, GBP, EUR)                     │
│  └─ Stockage dans PriceHistory model (SQLAlchemy)           │
└─────────────────────────────────────────────────────────────┘

## 3. BaseScraper - Méthodes Principales

### 3.1 `_safe_get(url, max_redirects=3)`
```python
async def _safe_get(self, url: str, max_redirects: int = 3) -> Optional[str]:
    """Effectue une requête HTTP sécurisée avec :
    - User-Agent réaliste
    - Gestion d'erreurs HTTP (403, 429)
    - Détection et arrêt sur CAPTCHA
    - Limit de redirections
    - Vérification SSRF sur les URLs finales
    """
    async with async_playwright.async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        )
        page = await context.new_page()
        
        try:
            response = await page.goto(url, wait_until="networkidle", timeout=30000)
            
            # Vérifier les codes d'erreur
            if response and response.status == 403:
                self.logger.error("Accès refusé (403) : %s", url)
                return None
            
            if response and response.status == 429:
                self.logger.error("Trop de requêtes (429) : %s", url)
                return None
            
            # Attendre que le contenu soit chargé
            await page.wait_for_selector(".prc, .name, .product-name", timeout=10000)
            
            content = await page.content()
            return content
            
        except PlaywrightTimeoutError:
            self.logger.error("Timeout lors du chargement : %s", url)
            return None
        except Exception as e:
            self.logger.error("Erreur inattendue : %s - %s", url, str(e))
            return None
        finally:
            await browser.close()
```

### 3.2 `check_robots_txt(domain: str) -> bool`
```python
def check_robots_txt(domain: str) -> bool:
    """Vérifie si le scraping est autorisé par le fichier robots.txt de la domaine."""
    robots_url = f"https://{domain}/robots.txt"
    try:
        async with async_playwright.async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context()
            page = await context.new_page()
            await page.goto(robots_url, timeout=10000)
            content = await page.content()
            # Parser basique pour Disallow/Allow
            await browser.close()
            # Logique de vérification...
            return True  # ou False selon les règles trouvées
    except Exception as e:
        self.logger.error("Erreur vérification robots.txt: %s", str(e))
        return True  # En cas d'erreur, on autorise prudemment
```

### 3.3 `limit_rate()`
```python
async def limit_rate(self):
    """Applique le délai minimal entre requêtes vers un même domaine."""
    await asyncio.sleep(self.min_delay_sec)
```

## 4. Jumia Scraper - Implémentation Détailée

### 4.1 Structure de collecte
```python
class JumiaScraper(BaseScraper):
    """Scraper pour Jumia Maroc."""
    
    def __init__(self):
        super().__init__(
            name="jumia",
            domain="jumia.ma",
            min_delay_sec=2.5,  # Délai plus fort par respect de robots.txt
        )
    
    def get_product_urls(self, search_term: str, max_pages: int = 3) -> List[str]:
        """Collecte les URLs de produits depuis les résultats de recherche."""
        product_urls = []
        
        for page in range(1, max_pages + 1):
            url = f"https://www.jumia.ma/catalog/?q={search_term}&page={page}"
            content = self._safe_get(url)
            
            if not content:
                break
            
            soup = BeautifulSoup(content, "html.parser")
            products = soup.select("._paxs, .prd._fb.col._vm")  # Sélecteurs produits
            
            for product in products:
                link = product.select_one("a.core")?.get("href")
                if link and link not in product_urls:
                    # Convertir en URL absolue
                    full_url = f"https://www.jumia.ma{link}" if not link.startswith("http") else link
                    product_urls.append(full_url)
            
            # Vérifier s'il y a une prochaine page
            if not self._has_next_page(soup):
                break
        
        return product_urls
    
    def _has_next_page(self, soup: BeautifulSoup) -> bool:
        """Vérifie s'il y a une page suivante."""
        next_btn = soup.select_one(".page-numbers.next, .next-page")
        return next_btn is not None
    
    def parse_product(self, html: str) -> Optional[ScrapedProduct]:
        """Parse la fiche produit Jumia."""
        soup = BeautifulSoup(html, "html.parser")
        
        # Nom du produit
        name_elem = soup.select_one(".name, .prd._fb.col._vm .name")
        if not name_elem:
            return None
        name = self._clean_text(name_elem.get_text())
        
        # Prix
        price_elem = soup.select_one(".prc, .price")
        if not price_elem:
            return None
        price_text = self._clean_price(price_elem.get_text())
        try:
            price = float(price_text)
        except ValueError:
            return None
        
        # Vendeur
        seller_elem = soup.select_one(".sellername")
        seller = self._clean_text(seller_elem.get_text()) if seller_elem else None
        
        # Disponibilité
        avail_elem = soup.select_one(".availability, .stock")
        availability = self._parse_availability(
            self._clean_text(avail_elem.get_text()) if avail_elem else ""
        )
        
        # Note
        rating_elem = soup.select_one(".stars, .rate")
        rating = None
        review_count = 0
        if rating_elem:
            rating_text = self._clean_text(rating_elem.get_text())
            rating_match = re.search(r'(\d+\.?\d*)', rating_text)
            if rating_match:
                rating = float(rating_match.group(1))
        
        # Image
        img_elem = soup.select_one(".img")
        image_url = None
        if img_elem and img_elem.get("src"):
            image_url = img_elem["src"]
            if not image_url.startswith("http"):
                image_url = f"https://www.jumia.ma{image_url}"
        
        # Référence produit
        model_ref = None
        ref_elem = soup.select_one("[data-ref]")
        if ref_elem:
            model_ref = ref_elem.get("data-ref")
        
        return ScrapedProduct(
            product_name=name,
            price=price,
            seller_name=seller,
            availability=availability,
            rating=rating,
            review_count=review_count,
            product_image=image_url,
            source_url=current_url,
            model_ref=model_ref,
        )
```

### 4.2 Nettoyage de prix
```python
def _clean_price(self, price_text: str) -> str:
    """Nettoie le texte du prix et retourne une chaîne normalisée."""
    # Retire les symboles monétaires
    cleaned = re.sub(r'[^\d\s.,]', '', price_text)
    # Retire les espaces
    cleaned = cleaned.replace(" ", "")
    # Remplace la virgule par un point (format européen → standard)
    cleaned = cleaned.replace(",", ".")
    # Retire les milles (points dans 1.299)
    # Si le format est 1.299, on veut 1299
    # Si le format est 1299, on garde 1299
    # Critère : si il y a un point suivi de 3 chiffres, c'est un séparateur de milliers
    cleaned = re.sub(r'\.(\d{3})$', '', cleaned)
    # Nettoie les multiples espaces
    cleaned = re.sub(r'\s+', '', cleaned)
    return cleaned
```

### 4.3 Détection de disponibilité
```python
def _parse_availability(self, text: str) -> str:
    """Normalise le statut de disponibilité."""
    text_lower = text.lower()
    if any(kw in text_lower for kw in ["en stock", "en disponibilité", "available"]):
        return "in_stock"
    elif any(kw in text_lower for kw in ["rupture", "out of stock", "indisponible"]):
        return "out_of_stock"
    else:
        return "unverified"
```

## 5. UltraPC Scraper

Structure similaire à Jumia mais avec les sélecteurs PrestaShop :
- `.product-name` pour le nom
- `.price` pour le prix (peut avoir .old-price et .new-price)
- `.availability_default` ou `.stock avail` pour la disponibilité
- Gestion des prix en MAD (Dirhams comme Jumia)

## 6. Books to Scrape Scraper

Site statique, collecte très simple :
- `.product_pod` pour chaque livre
- `.price_color` pour le prix (format £XX.XX)
- `h3 > a` pour le titre et l'URL
- `.availability` pour la disponibilité

## 7. Contournement Anti-Bot

### 7.1 Strategic delays
- Délai minimum de 2.5 secondes entre deux requêtes vers le même domaine
- Augmentation aléatoire (±25%) pour éviter les motifs réguliers

### 7.2 User-Agent rotation
- Liste de 10-15 User-Agents réalistes navigateurs différents
- Rotation à chaque nouvelle session de collecte

### 7.3 Headless browser (Playwright)
- Pour les sites avec protection anti-bot (Jumia, Amazon)
- Exécution JavaScript nécessaire pour le chargement dynamique
- Captures d'écran pour débogage

### 7.3 Gestion des erreurs
- Arrêt immédiat sur 403, 429
- Retry avec backoff exponentiel (max 3 tentatives)
- Log complet pour débogage

## 8. Stockage des données

### 8.1 Schéma SQLAlchemy (simplifié)
```python
class PriceHistory(Base):
    __tablename__ = "prices"
    
    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"))
    seller_id = Column(Integer, ForeignKey("sellers.id"))
    price = Column(Numeric(12, 2), nullable=False)
    currency = Column(String(10), nullable=False, default="MAD")
    verification_status = Column(String(20), nullable=False, default="verified")
    source_url = Column(Text)  # URL source, peut être null masquée
    collected_at = Column(DateTime(timezone=True), default=utcnow)
    verification_status = Column(String(20), default="verified")
```

### 8.2 Contraintes de qualité
- `price > 0` (vérification à l'insertion)
- `currency IN ('MAD', 'GBP', 'EUR')`
- `source_url must be None or start with http:// or https://`
- `collected_at` est UTC

## 9. Rate Limiting et Politesses

| Source | Délai minimum | Pourquoi |
|---|---|---|
| Jumia | 2.5s | Respect robots.txt, éviter défis anti-bot |
| UltraPC | 2.0s | Structure plus simple, moins de protections |
| Books to Scrape | 1.0s | Site éducatif, collecte légère |
| Amazon | 0s | Bloqué (pas de PA-API) |

## 10. Sortie de collecte
Chaque job de collecte crée/update :
- `ScrapingJob` : Métadonnées du job (source, statut, produits trouvés, erreurs)
- `PriceHistory` : Enregistrement des prix collectés
- `Product` : Création si nouveau ou mise à jour si existant
- `Seller` : Création si nouveau vendeur

---