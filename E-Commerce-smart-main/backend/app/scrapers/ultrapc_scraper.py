from __future__ import annotations

import hashlib
import logging
import re
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urljoin

import requests

from app.scrapers.base_scraper import BaseScraper, RateLimitedError, ScrapedProduct, ScrapeResult

logger = logging.getLogger("smart_ecommerce.scrapers.ultrapc")


class UltraPCScraper(BaseScraper):
    """
    Collecteur UltraPC Maroc réel (Requests + BeautifulSoup4, PrestaShop) :
    - Vérifie strictement `robots.txt` avant tout appel HTTP.
    - Extrait prix réels (MAD), anciens prix, remises, URLs exactes, disponibilité et images.
    - Aucun champ absent n'est inventé (valeurs absentes conservées à None/null).
    """

    source_name = "ultrapc"
    allowed_domains = ("ultrapc.ma", "www.ultrapc.ma")
    default_url = "https://www.ultrapc.ma/12-pc-pro"

    def parse_catalog_html(
        self,
        html: str,
        website_url: str = "https://www.ultrapc.ma",
    ) -> tuple[List[ScrapedProduct], Optional[str]]:
        soup = self.parse_soup(html)
        items: List[ScrapedProduct] = []

        for card in soup.select("article.product-miniature, .product-miniature"):
            title_el = card.select_one(".product-title a, h2 a, h3 a")
            price_el = card.select_one(".product-price-and-shipping .price, span.price, .price")
            old_price_el = card.select_one(".regular-price")
            discount_el = card.select_one(".discount-percentage, .discount-amount")
            img_el = card.select_one("img")

            if not title_el or not price_el:
                continue

            title = title_el.get_text(" ", strip=True)
            price = self.parse_price(price_el.get("content") or price_el.get_text(strip=True))
            if price is None:
                continue

            old_price: Optional[float] = None
            if old_price_el:
                parsed_old = self.parse_price(old_price_el.get_text(strip=True))
                if parsed_old is not None and parsed_old > price:
                    old_price = parsed_old

            discount_str: Optional[str] = None
            if discount_el:
                raw_disc = discount_el.get_text(" ", strip=True)
                if raw_disc:
                    discount_str = raw_disc

            href = str(title_el.get("href") or "").strip()
            if not href:
                continue
            product_url = urljoin(website_url, href)

            raw_id = str(card.get("data-id-product") or "").strip()
            if not raw_id:
                m_id = re.search(r"/(\d+)-", product_url)
                raw_id = m_id.group(1) if m_id else hashlib.sha1(product_url.encode("utf-8")).hexdigest()[:10]
            model_ref = f"UPC-{raw_id}"

            card_txt = card.get_text(" ", strip=True).lower()
            if any(k in card_txt for k in ("rupture", "épuisé", "hors stock", "indisponible")):
                availability = "out_of_stock"
            elif "en stock" in card_txt or "disponible" in card_txt:
                availability = "in_stock"
            else:
                availability = "unverified"

            brand_el = card.select_one(".product-manufacturer a, .manufacturer-name, [itemprop='brand']")
            brand = brand_el.get_text(" ", strip=True) if brand_el else "Non spécifiée"
            if brand == "Non spécifiée":
                for known in ("ASUS", "MSI", "HP", "Dell", "Lenovo", "Acer", "Apple", "Gigabyte", "UltraPC"):
                    if known.lower() in title.lower():
                        brand = known
                        break

            img_src = None
            if img_el:
                img_src = (
                    img_el.get("data-full-size-image-url")
                    or img_el.get("data-src")
                    or img_el.get("src")
                )
            image_url = urljoin(website_url, str(img_src).strip()) if img_src else None

            candidate = ScrapedProduct(
                name=title,
                brand=brand,
                model_ref=model_ref,
                external_id=raw_id,
                category="Informatique",
                price=price,
                old_price=old_price,
                discount=discount_str,
                rating=None,
                reviews_count=None,
                currency="MAD",
                seller_name="UltraPC Maroc",
                platform="UltraPC",
                website_url=website_url,
                source_url=product_url,
                availability=availability,
                verification_status="verified",
                collected_at=self.utc_now(),
                image_url=image_url,
                reviews=[],
            )
            validated = self.validate_product(candidate)
            if validated:
                items.append(validated)

        next_el = soup.select_one("a.next, a[rel='next']")
        next_href = str(next_el.get("href") or "").strip() if next_el else ""
        next_url = urljoin(website_url, next_href) if next_href else None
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
            msg = f"Collecte {self.source_name} refusée ({deny_status}) par robots.txt pour {url}."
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
                page_items, next_url = self.parse_catalog_html(html, website_url="https://www.ultrapc.ma")
                collected.extend(page_items)
                _emit(
                    {
                        "type": "page_visited",
                        "page_number": pages_visited,
                        "pages_visited": pages_visited,
                        "url": current_url,
                        "items_found": len(page_items),
                        "http_status": self._last_http_status,
                    }
                )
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
                err_msg = f"Source {self.source_name} indisponible: {exc}"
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
        if not deduped and not errors:
            errors.append("Aucun produit extrait depuis UltraPC (page vide ou structure modifiée).")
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
