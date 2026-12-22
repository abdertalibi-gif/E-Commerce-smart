from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urljoin

import requests

from app.scrapers.base_scraper import (
    BaseScraper,
    RateLimitedError,
    ScrapedProduct,
    ScrapedReview,
    ScrapeResult,
)

logger = logging.getLogger("smart_ecommerce.scrapers.jumia")


class JumiaScraper(BaseScraper):
    """
    Collecteur Jumia Maroc réel (Requests + BeautifulSoup4) :
    - Vérifie strictement `robots.txt` avant tout appel HTTP.
    - Interrompt immédiatement en cas de challenge anti-bot / HTTP 403 (`blocked_policy`)
      ou indisponibilité réseau (`source_unavailable`).
    - Extrait prix réels (MAD), SKU (`data-gtm-id`), marques, catégories, URLs exactes
      et avis clients vérifiés réels depuis `/catalog/productratingsreviews/sku/{SKU}/`.
    - Aucun avis ni prix synthétique n'est jamais fabriqué.
    """

    source_name = "jumia"
    allowed_domains = ("jumia.ma", "www.jumia.ma")
    default_url = "https://www.jumia.ma/electronique/"

    def parse_reviews_html(
        self,
        html: str,
        review_page_url: str,
    ) -> List[ScrapedReview]:
        soup = self.parse_soup(html)
        reviews: List[ScrapedReview] = []
        for art in soup.select("article"):
            stars_el = art.select_one(".stars")
            if not stars_el:
                continue
            stars_txt = stars_el.get_text(" ", strip=True)
            m_rate = re.search(r"(\d)\s*out\s*of\s*5", stars_txt, re.IGNORECASE)
            if not m_rate:
                continue
            rating = int(m_rate.group(1))
            if not (1 <= rating <= 5):
                continue

            title_el = art.select_one("h3")
            body_el = art.select_one("p.-pvm") or art.select_one("p")
            title_txt = title_el.get_text(" ", strip=True) if title_el else ""
            body_txt = body_el.get_text(" ", strip=True) if body_el else ""
            combined = (
                f"{title_txt} — {body_txt}".strip(" —")
                if title_txt and body_txt and title_txt != body_txt
                else (body_txt or title_txt)
            )
            if not combined:
                continue

            date_val: Optional[datetime] = None
            author: Optional[str] = None
            for sp in art.select("span"):
                txt = sp.get_text(" ", strip=True)
                if re.fullmatch(r"\d{2}-\d{2}-\d{4}", txt):
                    try:
                        date_val = datetime.strptime(txt, "%d-%m-%Y").replace(
                            tzinfo=timezone.utc
                        )
                    except ValueError:
                        date_val = None
                elif txt.lower().startswith("par "):
                    author = txt[4:].strip() or None

            if date_val is None:
                # Ne pas inventer la date du jour si la source ne fournit pas une date d'avis valide
                continue

            verified = "achat vérifié" in art.get_text(" ", strip=True).lower()
            reviews.append(
                ScrapedReview(
                    rating=rating,
                    review_text=combined,
                    review_date=date_val,
                    author=author,
                    source_url=review_page_url,
                    verification_status="verified" if verified else "unverified",
                )
            )
        return reviews

    def parse_catalog_html(
        self,
        html: str,
        website_url: str = "https://www.jumia.ma",
    ) -> tuple[List[ScrapedProduct], Optional[str], dict[str, int]]:
        soup = self.parse_soup(html)
        items: List[ScrapedProduct] = []
        review_counts_by_sku: dict[str, int] = {}

        for article in soup.select("article.prd, .prd"):
            name_el = article.select_one("h3.name, .name")
            price_el = article.select_one("div.prc, .prc")
            # Priorité explicite au lien produit : un sélecteur combiné
            # ("a.core, a") peut renvoyer le lien de connexion placé avant la
            # fiche produit dans certaines cartes, ce qui produisait de fausses
            # URL de provenance.
            link_el = article.select_one("a.core") or article.select_one("a[href]")
            img_el = article.select_one("img")

            if not name_el or not price_el:
                continue

            title = name_el.get_text(" ", strip=True)
            price = self.parse_price(price_el.get_text(strip=True))
            if price is None:
                continue

            href = str(link_el.get("href")) if link_el and link_el.get("href") else ""
            if not href or "customer/account/login" in href or ".html" not in href:
                # Carte sans lien produit exploitable : on l'ignore plutôt que
                # d'enregistrer une provenance erronée.
                continue
            product_url = urljoin(website_url, href)

            platform_sku = (
                article.get("data-id")
                or (link_el.get("data-gtm-id") if link_el else None)
                or (link_el.get("data-id") if link_el else None)
            )
            raw_sku = platform_sku or re.sub(r"[^A-Z0-9]", "", title.upper())[:14]
            sku = str(raw_sku).strip()

            brand_raw = (
                (link_el.get("data-gtm-brand") if link_el else None)
                or "Non spécifiée"
            )
            cat_raw = (
                (link_el.get("data-gtm-category") if link_el else None)
                or "Non spécifiée"
            )
            category_clean = str(cat_raw).split("/")[0].strip() or "Non spécifiée"

            card_txt = article.get_text(" ", strip=True).lower()
            if any(k in card_txt for k in ("épuisé", "rupture", "out of stock", "indisponible")):
                availability = "out_of_stock"
            elif "en stock" in card_txt or "disponible" in card_txt:
                availability = "in_stock"
            else:
                availability = "unverified"

            rv_cnt_el = article.select_one(".rv-cnt")
            parsed_rev_cnt: Optional[int] = None
            if rv_cnt_el:
                m_cnt = re.search(r"(\d+)", rv_cnt_el.get_text(strip=True))
                if m_cnt:
                    parsed_rev_cnt = int(m_cnt.group(1))
                    if platform_sku:
                        review_counts_by_sku[sku] = parsed_rev_cnt
            elif link_el and link_el.get("data-gtm-dimension26"):
                try:
                    parsed_rev_cnt = int(str(link_el.get("data-gtm-dimension26")).strip())
                    if platform_sku and parsed_rev_cnt > 0:
                        review_counts_by_sku[sku] = parsed_rev_cnt
                except ValueError:
                    parsed_rev_cnt = None

            old_price_el = article.select_one("div.old, .old")
            old_price: Optional[float] = None
            if old_price_el:
                parsed_old = self.parse_price(old_price_el.get_text(strip=True))
                if parsed_old is not None and parsed_old > price:
                    old_price = parsed_old

            discount_el = article.select_one(".bdg._dsct, ._dsct")
            discount_val: Optional[str] = None
            if discount_el:
                raw_disc = discount_el.get_text(" ", strip=True)
                if raw_disc:
                    discount_val = raw_disc

            rating_val: Optional[float] = None
            rv_avg_el = article.select_one(".rv-avg, .stars")
            if rv_avg_el:
                rv_txt = rv_avg_el.get_text(" ", strip=True)
                m_rat = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:out\s*of\s*5|sur\s*5)?", rv_txt, re.IGNORECASE)
                if m_rat:
                    try:
                        candidate_rat = float(m_rat.group(1).replace(",", "."))
                        if 0.0 < candidate_rat <= 5.0:
                            rating_val = round(candidate_rat, 2)
                    except ValueError:
                        rating_val = None
            if rating_val is None and link_el and link_el.get("data-gtm-dimension27"):
                try:
                    candidate_rat = float(str(link_el.get("data-gtm-dimension27")).replace(",", ".").strip())
                    if 0.0 < candidate_rat <= 5.0:
                        rating_val = round(candidate_rat, 2)
                except ValueError:
                    rating_val = None

            candidate = ScrapedProduct(
                name=title,
                brand=str(brand_raw).strip(),
                model_ref=f"JUM-{sku}",
                external_id=str(platform_sku).strip() if platform_sku else None,
                category=category_clean,
                price=price,
                old_price=old_price,
                discount=discount_val,
                rating=rating_val,
                reviews_count=parsed_rev_cnt,
                currency="MAD",
                seller_name="Jumia Maroc",
                platform="Jumia",
                website_url=website_url,
                source_url=product_url,
                availability=availability,
                verification_status="verified",
                collected_at=self.utc_now(),
                image_url=str(img_el.get("data-src") or img_el.get("src"))
                if img_el and (img_el.get("data-src") or img_el.get("src"))
                else None,
            )
            validated = self.validate_product(candidate)
            if validated:
                items.append(validated)

        if not items:
            h1 = soup.select_one("h1.-fs20, h1")
            price_el = soup.select_one("span.-b.-fs24, .-b.-ltr.-tal.-fs24, .prc")
            if h1 and price_el:
                price = self.parse_price(price_el.get_text(strip=True))
                title = h1.get_text(" ", strip=True)
                if price is not None and title:
                    canonical_el = soup.select_one('link[rel="canonical"]')
                    canonical = str(canonical_el.get("href") or "").strip() if canonical_el else website_url
                    sku_el = soup.select_one("[data-sku], input[name='sku']")
                    sku_raw = str(sku_el.get("data-sku") or sku_el.get("value") or "").strip() if sku_el else ""
                    if not sku_raw:
                        m_sku = re.search(r"-([a-zA-Z0-9]+)\.html", canonical)
                        sku_raw = m_sku.group(1) if m_sku else re.sub(r"[^A-Z0-9]", "", title.upper())[:14]
                    brand_el = soup.select_one(".-pvxs a[href*='/'], [data-track-brand]")
                    raw_brand = brand_el.get_text(" ", strip=True) if brand_el else (title.split(" ")[0] if title else "Non spécifiée")
                    img_el = soup.select_one("#imgs a.itm img, .image-wrapper img, img.-fw.-fh, meta[property='og:image']")
                    img_url = None
                    if img_el:
                        cand_img = str(img_el.get("data-src") or img_el.get("src") or img_el.get("content") or "").strip()
                        if cand_img.startswith("http"):
                            img_url = cand_img
                    stock_text = soup.select_one(".stock, [data-stock], .-df.-i-ctr.-pts, p")
                    stock_raw = stock_text.get_text(" ", strip=True).lower() if stock_text else ""
                    availability = "in_stock" if ("stock" in stock_raw or "article" in stock_raw or "disponible" in stock_raw) else "unverified"
                    candidate = ScrapedProduct(
                        name=title,
                        brand=raw_brand or "Non spécifiée",
                        model_ref=f"JUM-{sku_raw}",
                        external_id=sku_raw or None,
                        category="Électronique",
                        price=price,
                        currency="MAD",
                        seller_name="Jumia Maroc",
                        platform="Jumia",
                        website_url=website_url,
                        source_url=canonical,
                        availability=availability,
                        verification_status="verified",
                        collected_at=self.utc_now(),
                        image_url=img_url,
                    )
                    validated = self.validate_product(candidate)
                    if validated:
                        items.append(validated)

        next_link = soup.select_one('a[aria-label="Page suivante"], a.pg[href*="page="]')
        next_url = str(next_link.get("href")) if next_link and next_link.get("href") else None
        return self.deduplicate_products(items), next_url, review_counts_by_sku

    def scrape(
        self,
        target_url: Optional[str] = None,
        max_pages: int = 1,
        fetch_reviews: bool = True,
        max_review_products: int = 6,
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
            msg = f"Collecte Jumia refusée ({deny_status}) par robots.txt pour {url}."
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
        review_counts_all: dict[str, int] = {}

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
                page_items, next_url, rev_counts = self.parse_catalog_html(
                    html, website_url="https://www.jumia.ma"
                )
                collected.extend(page_items)
                review_counts_all.update(rev_counts)
                _emit({
                    "type": "page_visited",
                    "page_number": pages_visited,
                    "pages_visited": pages_visited,
                    "url": current_url,
                    "items_found": len(page_items),
                    "http_status": self._last_http_status,
                })
                current_url = urljoin("https://www.jumia.ma", next_url) if next_url else None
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
                err_msg = f"Source Jumia indisponible: {exc}"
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

        # Collecter les avis clients réels vérifiés pour les produits ayant des avis
        if fetch_reviews and deduped:
            fetched_rev_products = 0
            for prod in deduped:
                if fetched_rev_products >= max_review_products:
                    break
                raw_sku = prod.model_ref.removeprefix("JUM-")
                if review_counts_all.get(raw_sku, 0) <= 0:
                    continue
                rev_url = f"https://www.jumia.ma/catalog/productratingsreviews/sku/{raw_sku}/"
                if not self.is_allowed_by_robots(rev_url):
                    continue
                try:
                    rev_html = self.fetch_html(rev_url)
                    pages_visited += 1
                    prod.reviews = self.parse_reviews_html(rev_html, review_page_url=rev_url)
                    fetched_rev_products += 1
                    _emit({
                        "type": "page_visited",
                        "page_number": pages_visited,
                        "pages_visited": pages_visited,
                        "url": rev_url,
                        "items_found": len(prod.reviews),
                        "http_status": self._last_http_status,
                    })
                except RateLimitedError as exc:
                    errors.append(str(exc))
                    _emit({"type": "warning", "message": str(exc), "url": rev_url, "http_status": 429})
                    return ScrapeResult(
                        source=self.source_name,
                        status="partial_success",
                        products=deduped,
                        errors=errors,
                        pages_visited=pages_visited,
                        examined_count=len(deduped),
                        http_status=429,
                    )
                except PermissionError as exc:
                    errors.append(str(exc))
                    _emit({"type": "warning", "message": str(exc), "url": rev_url, "http_status": self._last_http_status})
                    return ScrapeResult(
                        source=self.source_name,
                        status="partial_success" if deduped else "blocked_policy",
                        products=deduped,
                        errors=errors,
                        pages_visited=pages_visited,
                        examined_count=len(deduped),
                        http_status=self._last_http_status,
                    )
                except requests.RequestException as exc:
                    logger.warning("Avis non récupérés pour %s: %s", raw_sku, exc)
                    _emit({"type": "warning", "message": f"Avis non récupérés pour {raw_sku}: {exc}", "url": rev_url})

        if not deduped and not errors:
            errors.append("Aucun produit extrait depuis Jumia (page vide ou structure HTML modifiée).")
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
