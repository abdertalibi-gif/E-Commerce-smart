from __future__ import annotations

import logging
import re
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urljoin

import requests

from app.scrapers.base_scraper import BaseScraper, RateLimitedError, ScrapedProduct, ScrapeResult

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

            href = str(title_el.get("href") or "").strip()
            if not href:
                continue
            product_url = urljoin(base_url, href)
            m_id = re.search(r"/(\d+)-", product_url)
            sku = f"UPC-{m_id.group(1)}" if m_id else f"UPC-{re.sub(r'[^A-Z0-9]', '', title.upper())[:12]}"
            brand_el = article.select_one(".product-brand, [data-brand]")
            brand_val = (
                brand_el.get_text(" ", strip=True)
                if brand_el and brand_el.get_text(strip=True)
                else "Non spécifiée"
            )

            art_txt = article.get_text(" ", strip=True).lower()
            if any(k in art_txt for k in ("rupture", "épuisé", "out of stock", "indisponible")):
                availability = "out_of_stock"
            elif "en stock" in art_txt or "disponible" in art_txt:
                availability = "in_stock"
            else:
                availability = "unverified"

            img_src = str(img_el.get("src")) if img_el and img_el.get("src") else None
            desc_txt = desc_el.get_text(" ", strip=True) if desc_el else None

            candidate = ScrapedProduct(
                name=title,
                brand=brand_val,
                model_ref=sku,
                category="Informatique",
                price=price,
                currency="MAD",
                seller_name="UltraPC Maroc",
                platform="UltraPC",
                website_url="https://www.ultrapc.ma",
                source_url=product_url,
                availability=availability,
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

    def scrape(
        self,
        target_url: Optional[str] = None,
        max_pages: int = 1,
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
            msg = f"Collecte UltraPC refusée ({deny_status}) par robots.txt pour {url}."
            logger.info(msg)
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
                warn_msg = f"Pagination bloquée par robots.txt pour {current_url}."
                errors.append(warn_msg)
                _emit({"type": "warning", "message": warn_msg, "url": current_url})
                break
            try:
                html = self.fetch_html(current_url)
                pages_visited += 1
                page_items, next_url = self.parse_catalog_html(html, base_url=current_url)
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
                err_msg = f"Source UltraPC indisponible: {exc}"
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
            else ("completed" if deduped else "source_unavailable")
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
