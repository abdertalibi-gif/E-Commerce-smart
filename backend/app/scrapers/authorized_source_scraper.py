from __future__ import annotations

import logging
import re
from typing import List, Optional
from urllib.parse import urljoin

import requests

from app.scrapers.base_scraper import BaseScraper, ScrapedProduct, ScrapeResult

logger = logging.getLogger("smart_ecommerce.scrapers.authorized")


class AuthorizedSourceScraper(BaseScraper):
    """
    Collecteur opérationnel pour la source publique ouverte autorisée `books.toscrape.com`.
    - Conserve strictement la devise réellement observée (GBP, sans conversion fictive).
    - Enregistre l'URL exacte de chaque fiche produit et sa disponibilité réelle.
    - N'invente aucun texte d'avis client (reviews=[]) puisque la source n'en publie pas.
    """

    source_name = "authorized_catalog"
    allowed_domains = ("books.toscrape.com",)
    default_url = "https://books.toscrape.com/catalogue/page-1.html"

    def parse_books_html(
        self,
        html: str,
        base_url: str = "https://books.toscrape.com/catalogue/",
    ) -> tuple[List[ScrapedProduct], Optional[str]]:
        soup = self.parse_soup(html)
        items: List[ScrapedProduct] = []

        for card in soup.select("article.product_pod"):
            title_el = card.select_one("h3 a")
            price_el = card.select_one(".price_color")
            avail_el = card.select_one(".instock.availability")
            img_el = card.select_one("img.thumbnail")

            if not title_el or not price_el:
                continue

            title = (title_el.get("title") or title_el.get_text(strip=True)).strip()
            price_gbp = self.parse_price(price_el.get_text(strip=True))
            if price_gbp is None:
                continue

            href = str(title_el.get("href") or title)
            product_url = urljoin(base_url, href)
            slug = re.sub(r"[^A-Z0-9]", "", href.upper())[-14:] or "BOOK"
            img_src = str(img_el.get("src")) if img_el and img_el.get("src") else None
            resolved_img = urljoin(base_url, img_src) if img_src else None

            availability = (
                "in_stock"
                if avail_el and "in stock" in avail_el.get_text(strip=True).lower()
                else "out_of_stock"
            )

            candidate = ScrapedProduct(
                name=title,
                brand="Catalogue Ouvert",
                model_ref=f"AUTH-{slug}",
                category="Livres (Source Ouverte)",
                price=price_gbp,
                currency="GBP",
                seller_name="Books to Scrape",
                platform="BooksToScrape",
                website_url="https://books.toscrape.com",
                source_url=product_url,
                availability=availability,
                verification_status="verified",
                collected_at=self.utc_now(),
                description=f"Collecté en HTML public depuis {product_url}",
                image_url=resolved_img,
                reviews=[],
            )
            validated = self.validate_product(candidate)
            if validated:
                items.append(validated)

        next_el = soup.select_one("li.next a")
        next_url = (
            urljoin(base_url, str(next_el.get("href")))
            if next_el and next_el.get("href")
            else None
        )
        return self.deduplicate_products(items), next_url

    def scrape(
        self,
        target_url: Optional[str] = None,
        max_pages: int = 1,
        use_playwright: bool = False,
    ) -> ScrapeResult:
        url = target_url or self.default_url
        try:
            self.validate_target_url(url)
        except ValueError as exc:
            return ScrapeResult(source=self.source_name, status="failed", errors=[str(exc)])

        if not self.is_allowed_by_robots(url):
            msg = f"Collecte bloquée par robots.txt pour {url}"
            return ScrapeResult(source=self.source_name, status="blocked_policy", errors=[msg])

        collected: List[ScrapedProduct] = []
        errors: List[str] = []
        pages_visited = 0
        current_url: Optional[str] = url

        for _ in range(max_pages):
            if not current_url:
                break
            try:
                if use_playwright:
                    try:
                        html = self.fetch_html_playwright(current_url, wait_selector="article.product_pod")
                    except RuntimeError:
                        html = self.fetch_html(current_url)
                else:
                    html = self.fetch_html(current_url)

                pages_visited += 1
                page_items, next_url = self.parse_books_html(html, base_url=current_url)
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
                errors.append(f"Source indisponible: {exc}")
                return ScrapeResult(
                    source=self.source_name,
                    status="completed" if collected else "source_unavailable",
                    products=self.deduplicate_products(collected),
                    errors=errors,
                    pages_visited=pages_visited,
                )

        deduped = self.deduplicate_products(collected)
        status = "completed" if deduped else "source_unavailable"
        return ScrapeResult(
            source=self.source_name,
            status=status,
            products=deduped,
            errors=errors,
            pages_visited=pages_visited,
        )
