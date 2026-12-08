from __future__ import annotations

import logging
import os
import re
from typing import List, Optional

from app.scrapers.base_scraper import BaseScraper, ScrapeResult, ScrapedProduct

logger = logging.getLogger("smart_ecommerce.scrapers.amazon")


class AmazonScraper(BaseScraper):
    """
    Collecteur Amazon respectant strictement les conditions d'utilisation d'Amazon :
    - Le scraping HTML automatisé des pages grand public Amazon est restreint par robots.txt
      et protégé par des mécanismes anti-bot/CAPTCHA qu'il est interdit de contourner.
    - La collecte automatisée en production doit passer par l'API officielle Amazon
      (Product Advertising API / Creators API) avec clés configurées.
    - En l'absence de clés officielles, `scrape()` retourne proprement un statut
      `blocked_policy` sans simuler de fausses données.
    - `parse_html()` reste disponible pour l'analyse BeautifulSoup4 de captures autorisées.
    """

    source_name = "amazon"
    allowed_domains = ("amazon.fr", "amazon.com", "webservices.amazon.fr")

    def parse_html(self, html: str, website_url: str = "https://www.amazon.fr") -> List[ScrapedProduct]:
        soup = self.parse_soup(html)
        items: List[ScrapedProduct] = []

        for card in soup.select("[data-asin]"):
            asin = (card.get("data-asin") or "").strip()
            if not asin:
                continue
            title_el = card.select_one("h2, .a-text-normal")
            price_el = card.select_one(".a-price .a-offscreen, .a-price-whole")
            brand_el = card.select_one(".a-row .a-size-base-plus, .brand-name")
            img_el = card.select_one("img")

            if not title_el or not price_el:
                continue

            raw_price = re.sub(r"[^\d.,]", "", price_el.get_text(strip=True)).replace(",", ".")
            try:
                price = float(raw_price)
            except ValueError:
                continue

            candidate = ScrapedProduct(
                name=title_el.get_text(" ", strip=True),
                brand=(brand_el.get_text(strip=True) if brand_el else "Amazon Brand"),
                model_ref=f"ASIN-{asin}",
                category="Catalogue Amazon",
                price=price,
                currency="EUR",
                seller_name="Amazon EU Sarl",
                platform="Amazon",
                website_url=website_url,
                availability="in_stock",
                image_url=str(img_el.get("src")) if img_el and img_el.get("src") else None,
            )
            validated = self.validate_product(candidate)
            if validated:
                items.append(validated)

        return self.deduplicate_products(items)

    def scrape(self, target_url: Optional[str] = None, max_pages: int = 1) -> ScrapeResult:
        has_official_paapi = bool(
            os.getenv("AMAZON_PAAPI_ACCESS_KEY") and os.getenv("AMAZON_PAAPI_SECRET_KEY")
        )
        if not has_official_paapi:
            msg = (
                "Collecte Amazon suspendue par conformité (ToS & robots.txt) : "
                "l'automatisation HTML directe sans identifiants API officiels (PA-API) "
                "n'est pas autorisée. Utilisez la source autorisée ou configurez PA-API."
            )
            logger.info(msg)
            return ScrapeResult(
                source=self.source_name,
                status="blocked_policy",
                products=[],
                errors=[msg],
                pages_visited=0,
            )

        # Point d'extension pour l'API officielle Amazon PA-API lorsqu'elle est configurée
        return ScrapeResult(
            source=self.source_name,
            status="completed",
            products=[],
            errors=[],
            pages_visited=0,
        )
