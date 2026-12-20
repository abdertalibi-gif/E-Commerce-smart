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

            link_el = card.select_one("a[href]")
            raw_href = str(link_el.get("href")).strip() if link_el and link_el.get("href") else ""
            product_url = f"{website_url.rstrip('/')}/{raw_href.lstrip('/')}" if raw_href and not raw_href.startswith("http") else (raw_href or None)

            price = self.parse_price(price_el.get_text(strip=True))
            if price is None:
                continue

            old_price_el = card.select_one(".a-text-price .a-offscreen")
            old_price: Optional[float] = None
            if old_price_el:
                parsed_old = self.parse_price(old_price_el.get_text(strip=True))
                if parsed_old is not None and parsed_old > price:
                    old_price = parsed_old

            rating_val: Optional[float] = None
            rating_el = card.select_one(".a-icon-alt")
            if rating_el:
                m_rat = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:out\s*of|sur)\s*5", rating_el.get_text(" ", strip=True), re.IGNORECASE)
                if m_rat:
                    try:
                        cand_rat = float(m_rat.group(1).replace(",", "."))
                        if 0.0 < cand_rat <= 5.0:
                            rating_val = round(cand_rat, 2)
                    except ValueError:
                        rating_val = None

            reviews_count_val: Optional[int] = None
            rev_el = card.select_one(".a-size-base.s-underline-text, [aria-label*='ratings'], [aria-label*='évaluations']")
            if rev_el:
                rev_txt = re.sub(r"[\s\u00a0.,]", "", rev_el.get_text(strip=True))
                m_cnt = re.search(r"(\d+)", rev_txt)
                if m_cnt:
                    reviews_count_val = int(m_cnt.group(1))

            discount_el = card.select_one(".savingsPercentage")
            discount_val = discount_el.get_text(" ", strip=True) if discount_el else None

            candidate = ScrapedProduct(
                name=title_el.get_text(" ", strip=True),
                brand=(brand_el.get_text(strip=True) if brand_el else "Non spécifiée"),
                model_ref=f"ASIN-{asin}",
                external_id=asin,
                category="Non spécifiée",
                price=price,
                old_price=old_price,
                discount=discount_val or None,
                rating=rating_val,
                reviews_count=reviews_count_val,
                currency="EUR",
                seller_name="Amazon EU Sarl",
                platform="Amazon",
                website_url=website_url,
                source_url=product_url,
                availability="unverified",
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

        msg = (
            "Clés PA-API détectées mais le client signé PA-API 5.0 n'est pas encore implémenté : "
            "aucune collecte simulée autorisée."
        )
        return ScrapeResult(
            source=self.source_name,
            status="blocked_policy",
            products=[],
            errors=[msg],
            pages_visited=0,
        )
