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

        if not items:
            title_el = soup.select_one("#productTitle")
            price_el = soup.select_one(
                "#corePriceDisplay_desktop_feature_div .a-price .a-offscreen, "
                "#corePrice_feature_div .a-price .a-offscreen, "
                "#priceblock_ourprice, #priceblock_dealprice, "
                "#tp_price_block_total_price_ww .a-offscreen, .apexPriceToPay .a-offscreen"
            )
            if title_el and price_el:
                raw_price_text = price_el.get_text(strip=True)
                price = self.parse_price(raw_price_text)
                if price is not None:
                    canonical_el = soup.select_one('link[rel="canonical"], meta[property="og:url"]')
                    canonical_raw = ""
                    if canonical_el:
                        canonical_raw = str(
                            canonical_el.get("href") or canonical_el.get("content") or ""
                        ).strip()
                    asin_el = soup.select_one('input#ASIN, input[name="ASIN"]')
                    asin = str(asin_el.get("value") or "").strip() if asin_el else ""
                    if not asin and canonical_raw:
                        m_asin = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})", canonical_raw, re.IGNORECASE)
                        if m_asin:
                            asin = m_asin.group(1).upper()
                    effective_base = (
                        "https://www.amazon.com"
                        if "amazon.com" in canonical_raw.lower()
                        else website_url
                    )
                    product_url = canonical_raw or (f"{effective_base.rstrip('/')}/dp/{asin}" if asin else None)
                    brand_el = soup.select_one("#bylineInfo, #brand")
                    raw_brand = brand_el.get_text(" ", strip=True) if brand_el else ""
                    brand = re.sub(
                        r"^(?:Marque\s*:\s*|Brand\s*:\s*|Visiter la boutique\s*|Visit the\s*)",
                        "",
                        raw_brand,
                        flags=re.IGNORECASE,
                    )
                    brand = re.sub(r"\s*Store$", "", brand, flags=re.IGNORECASE).strip()
                    img_el = soup.select_one("#landingImage, #imgBlkFront")
                    img_url = None
                    if img_el:
                        cand_img = str(img_el.get("data-old-hires") or img_el.get("src") or "").strip()
                        if cand_img.startswith("http"):
                            img_url = cand_img
                    currency = "USD" if ("$" in raw_price_text or "amazon.com" in effective_base.lower()) else "EUR"
                    avail_el = soup.select_one("#availability")
                    avail_raw = avail_el.get_text(" ", strip=True).lower() if avail_el else ""
                    availability = (
                        "in_stock"
                        if ("in stock" in avail_raw or "en stock" in avail_raw)
                        else ("out_of_stock" if ("unavailable" in avail_raw or "rupture" in avail_raw or "indisponible" in avail_raw) else "unverified")
                    )
                    model_ref = f"ASIN-{asin}" if asin else f"AMZ-{re.sub(r'[^A-Z0-9]+', '', title_el.get_text(strip=True).upper())[:12]}"
                    candidate = ScrapedProduct(
                        name=title_el.get_text(" ", strip=True),
                        brand=brand or "Non spécifiée",
                        model_ref=model_ref,
                        external_id=asin or None,
                        category="Non spécifiée",
                        price=price,
                        currency=currency,
                        seller_name="Amazon US" if "amazon.com" in effective_base.lower() else "Amazon EU Sarl",
                        platform="Amazon",
                        website_url=effective_base,
                        source_url=product_url,
                        availability=availability,
                        image_url=img_url,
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
