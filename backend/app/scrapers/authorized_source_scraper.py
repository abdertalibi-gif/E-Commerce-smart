from __future__ import annotations

import hashlib
import logging
import re
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urljoin

import requests

from app.scrapers.base_scraper import BaseScraper, RateLimitedError, ScrapedProduct, ScrapeResult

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

    def page_url(self, url: str, page_no: int) -> str:
        """Books to Scrape utilise des URLs `/catalogue/page-N.html`, pas un query string."""

        if page_no <= 1:
            return url
        import re

        return re.sub(r"page-\d+\.html$", f"page-{page_no}.html", url)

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

            href = str(title_el.get("href") or "").strip()
            if not href:
                continue
            product_url = urljoin(base_url, href)
            m_book = re.search(r"_(\d+)/index\.html", href)
            if m_book:
                slug = f"BK-{m_book.group(1)}"
            else:
                slug = hashlib.sha256(product_url.encode("utf-8")).hexdigest()[:12].upper()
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
        start_page: int = 1,
        progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> ScrapeResult:
        def _emit(event: Dict[str, Any]) -> None:
            if progress_callback is not None:
                try:
                    progress_callback(event)
                except Exception:
                    pass

        url = self.page_url(target_url or self.default_url, max(1, start_page))
        try:
            self.validate_target_url(url)
        except ValueError as exc:
            _emit({"type": "error", "message": str(exc), "url": url})
            return ScrapeResult(source=self.source_name, status="failed", errors=[str(exc)])

        if not self.is_allowed_by_robots(url):
            deny_status = self._robots_denial_status()
            msg = f"Collecte refusée ({deny_status}) par robots.txt pour {url}"
            _emit({"type": "error", "message": msg, "url": url, "http_status": self._last_robots_status})
            return ScrapeResult(
                source=self.source_name,
                status=deny_status,
                errors=[msg],
                http_status=self._last_robots_status,
            )

        collected: List[ScrapedProduct] = []
        errors: List[str] = []
        pages_visited = 0
        current_url: Optional[str] = url

        for _ in range(max_pages):
            if not current_url:
                break
            if not self.is_allowed_by_robots(current_url):
                warn_msg = f"Pagination bloquée par robots.txt pour {current_url}"
                errors.append(warn_msg)
                _emit({"type": "warning", "message": warn_msg, "url": current_url})
                break
            try:
                if use_playwright:
                    try:
                        html = self.fetch_html_playwright(current_url, wait_selector="article.product_pod")
                    except RuntimeError as exc:
                        logger.info("Playwright indisponible (%s), bascule sur Requests.", exc)
                        _emit({"type": "warning", "message": f"Playwright indisponible, fallback HTTP: {exc}", "url": current_url})
                        html = self.fetch_html(current_url)
                else:
                    html = self.fetch_html(current_url)

                pages_visited += 1
                page_items, next_url = self.parse_books_html(html, base_url=current_url)
                collected.extend(page_items)
                _emit({
                    "type": "page_visited",
                    "page_number": pages_visited,
                    "pages_visited": pages_visited,
                    "url": current_url,
                    "items_found": len(page_items),
                    "http_status": self._last_http_status,
                })
                current_url = next_url
            except RateLimitedError as exc:
                errors.append(str(exc))
                _emit({"type": "error", "message": str(exc), "url": current_url, "http_status": 429})
                deduped_partial = self.deduplicate_products(collected)
                return ScrapeResult(
                    source=self.source_name,
                    status="partial_success" if deduped_partial else "rate_limited",
                    products=deduped_partial,
                    errors=errors,
                    pages_visited=pages_visited,
                    examined_count=len(deduped_partial),
                    http_status=429,
                )
            except PermissionError as exc:
                errors.append(str(exc))
                _emit({"type": "error", "message": str(exc), "url": current_url, "http_status": self._last_http_status})
                deduped_partial = self.deduplicate_products(collected)
                return ScrapeResult(
                    source=self.source_name,
                    status="partial_success" if deduped_partial else "blocked_policy",
                    products=deduped_partial,
                    errors=errors,
                    pages_visited=pages_visited,
                    examined_count=len(deduped_partial),
                    http_status=self._last_http_status,
                )
            except requests.RequestException as exc:
                err_msg = f"Source indisponible: {exc}"
                errors.append(err_msg)
                _emit({"type": "error", "message": err_msg, "url": current_url, "http_status": self._last_http_status})
                deduped_partial = self.deduplicate_products(collected)
                return ScrapeResult(
                    source=self.source_name,
                    status="partial_success" if deduped_partial else "source_unavailable",
                    products=deduped_partial,
                    errors=errors,
                    pages_visited=pages_visited,
                    examined_count=len(deduped_partial),
                    http_status=self._last_http_status,
                )

        deduped = self.deduplicate_products(collected)
        status = (
            "partial_success"
            if (deduped and errors)
            else ("completed" if pages_visited > 0 else "source_unavailable")
        )
        return ScrapeResult(
            source=self.source_name,
            status=status,
            products=deduped,
            errors=errors,
            pages_visited=pages_visited,
            examined_count=len(deduped),
            http_status=self._last_http_status,
        )
