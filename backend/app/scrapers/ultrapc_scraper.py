from __future__ import annotations

import logging
import re
from typing import List, Optional
from urllib.parse import urljoin

import requests

from app.scrapers.base_scraper import BaseScraper, ScrapedProduct, ScrapeResult

logger = logging.getLogger("smart_ecommerce.scrapers.ultrapc")


class UltraPCScraper(BaseScraper):
    """
    Collecteur réel UltraPC Maroc (https://www.ultrapc.ma, PrestaShop) :
    - Vérifie strictement `robots.txt` avant tout appel HTTP.
    - Extrait les fiches produits réelles en MAD (nom, prix, URL exacte, image, description, SKU).
    - N'invente aucun avis client (reviews=[]).
    - Retourne `blocked_policy` ou `source_unavailable` en cas de blocage ou d'indisponibilité.
    """

    source_name = "ultrapc"
    allowed_domains = ("ultrapc.ma", "www.ultrapc.ma")
    default_url = "https://www.ultrapc.ma/12-pc-pro"

    def parse_catalog_html(
        self,
        html: str,
        base_url: str = "https://www.ultrapc.ma/12-pc-pro",
    ) -> tuple[List[ScrapedProduct], Optional[str]]:
        soup = self.parse_soup(html)
        items: List[ScrapedProduct] = []

        for article in soup.select("article.block-product-miniature"):
            title_el = article.select_one(".block-product-title a, p.block-product-title a")
            price_el = article.select_one(".block-product-price .price, .price")
            desc_el = article.select_one(".block-product-description-short")
            img_el = article.select_one("img")

            if not title_el or not price_el:
                continue

            title = title_el.get_text(" ", strip=True)
            price = self.parse_price(price_el.get_text(strip=True))
            if price is None:
                continue

            href = str(title_el.get("href") or "")
            product_url = urljoin(base_url, href) if href else base_url
            m_id = re.search(r"/(\d+)-", product_url)
            sku = f"UPC-{m_id.group(1)}" if m_id else f"UPC-{re.sub(r'[^A-Z0-9]', '', title.upper())[:12]}"
            brand_guess = title.split()[0] if title.split() else "UltraPC"

            img_src = str(img_el.get("src")) if img_el and img_el.get("src") else None
            desc_txt = desc_el.get_text(" ", strip=True) if desc_el else None

            candidate = ScrapedProduct(
                name=title,
                brand=brand_guess,
                model_ref=sku,
                category="Informatique",
                price=price,
                currency="MAD",
                seller_name="UltraPC Maroc",
                platform="UltraPC",
                website_url="https://www.ultrapc.ma",
                source_url=product_url,
                availability="in_stock",
                verification_status="verified",
                collected_at=self.utc_now(),
                description=desc_txt,
                image_url=urljoin(base_url, img_src) if img_src else None,
                reviews=[],
            )
            validated = self.validate_product(candidate)
            if validated:
                items.append(validated)

        next_el = soup.select_one("a.next.js-search-link, a[rel='next']")
        next_url = (
            urljoin(base_url, str(next_el.get("href")))
            if next_el and next_el.get("href")
            else None
        )
        return self.deduplicate_products(items), next_url

    def scrape(self, target_url: Optional[str] = None, max_pages: int = 1) -> ScrapeResult:
        url = target_url or self.default_url
        try:
            self.validate_target_url(url)
        except ValueError as exc:
            return ScrapeResult(source=self.source_name, status="failed", errors=[str(exc)])

        if not self.is_allowed_by_robots(url):
            msg = f"Collecte UltraPC bloquée par robots.txt pour {url}."
            logger.info(msg)
            return ScrapeResult(source=self.source_name, status="blocked_policy", errors=[msg])

        collected: List[ScrapedProduct] = []
        errors: List[str] = []
        pages_visited = 0
        current_url: Optional[str] = url

        for _ in range(max_pages):
            if not current_url:
                break
            try:
                html = self.fetch_html(current_url)
                pages_visited += 1
                page_items, next_url = self.parse_catalog_html(html, base_url=current_url)
                collected.extend(page_items)
                current_url = next_url
            except PermissionError as exc:
                errors.append(str(exc))
                return ScrapeResult(
                    source=self.source_name,
                    status="blocked_policy",
                    products=self.deduplicate_products(collected),
                    errors=errors,
                    pages_visited=pages_visited,
                )
            except requests.RequestException as exc:
                errors.append(f"Source UltraPC indisponible: {exc}")
                return ScrapeResult(
                    source=self.source_name,
                    status="completed" if collected else "source_unavailable",
                    products=self.deduplicate_products(collected),
                    errors=errors,
                    pages_visited=pages_visited,
                )

        deduped = self.deduplicate_products(collected)
        return ScrapeResult(
            source=self.source_name,
            status="completed" if deduped else "source_unavailable",
            products=deduped,
            errors=errors,
            pages_visited=pages_visited,
        )
