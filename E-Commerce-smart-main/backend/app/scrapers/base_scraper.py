from __future__ import annotations

import ipaddress
import logging
import math
import re
import socket
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlsplit, urlunsplit
import threading
from urllib.robotparser import RobotFileParser

import requests

from app.services.proxy_manager import proxy_manager
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger("smart_ecommerce.scrapers")


@dataclass
class ScrapedReview:
    rating: int
    review_text: str
    review_date: datetime
    author: Optional[str] = None
    source_url: Optional[str] = None
    verification_status: str = "verified"


@dataclass
class ScrapedProduct:
    name: str
    brand: str
    model_ref: str
    category: str
    price: float
    currency: str
    seller_name: str
    platform: str
    website_url: str
    source_url: Optional[str] = None
    availability: str = "unverified"
    verification_status: str = "verified"
    collected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    description: Optional[str] = None
    image_url: Optional[str] = None
    external_id: Optional[str] = None
    old_price: Optional[float] = None
    discount: Optional[str] = None
    rating: Optional[float] = None
    reviews_count: Optional[int] = None
    reviews: List[ScrapedReview] = field(default_factory=list)

    def to_export_dict(self) -> dict[str, object]:
        """Sérialise le produit selon le schéma Data Science / Tracking sans inventer les champs absents."""
        brand_val = (
            None
            if not self.brand or self.brand.strip().lower() in ("non spécifiée", "unknown", "")
            else self.brand.strip()
        )
        cat_val = (
            None
            if not self.category or self.category.strip().lower() in ("non spécifiée", "unknown", "")
            else self.category.strip()
        )
        is_amazon = self.platform.strip().lower() == "amazon" or self.model_ref.upper().startswith("ASIN-")
        asin_or_id = self.external_id or (
            self.model_ref.removeprefix("ASIN-") if is_amazon else self.model_ref
        )
        scraped_iso = (
            self.collected_at.isoformat()
            if isinstance(self.collected_at, datetime)
            else str(self.collected_at)
        )
        return {
            "platform": self.platform,
            "product_id": self.model_ref,
            "asin": asin_or_id if is_amazon else self.external_id,
            "title": self.name,
            "brand": brand_val,
            "category": cat_val,
            "description": self.description,
            "current_price": self.price,
            "old_price": self.old_price,
            "discount": self.discount,
            "currency": self.currency,
            "rating": self.rating,
            "reviews_count": self.reviews_count if self.reviews_count is not None else (len(self.reviews) if self.reviews else None),
            "seller": self.seller_name,
            "availability": self.availability,
            "image_url": self.image_url,
            "product_url": self.source_url,
            "scraped_at": scraped_iso,
        }


@dataclass
class ScrapeResult:
    source: str
    status: str  # completed | partial_success | rate_limited | source_unavailable | blocked_policy | failed
    products: List[ScrapedProduct] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    pages_visited: int = 0
    examined_count: int = 0
    rejected_count: int = 0
    rejection_reasons: List[str] = field(default_factory=list)
    http_status: Optional[int] = None


class RateLimitedError(PermissionError):
    """Erreur spécifique levée lorsqu'une source retourne HTTP 429."""

    def __init__(self, message: str, retry_after_sec: Optional[float] = None) -> None:
        super().__init__(message)
        self.retry_after_sec = retry_after_sec


class CancelledByWatchdog(RuntimeError):
    """Annulation coopérative demandée par le watchdog (timeout global)."""


class BaseScraper(ABC):
    """
    Classe abstraite modulaire pour tous les collecteurs e-commerce.
    Fournit la gestion HTTP, les timeouts, le respect robots.txt, la validation
    et la déduplication sans jamais contourner de protections anti-bot/CAPTCHA.
    """

    source_name: str = "base"
    allowed_domains: tuple[str, ...] = ()

    def __init__(
        self,
        timeout_sec: float = 12.0,
        min_delay_sec: float = 1.0,
        max_retries: int = 2,
        user_agent: str = "SmartEcommerceIntelligenceBot/1.0 (+https://github.com/abdertalibi-gif/E-Commerce-smart; contact: master-sdia@umi.ac.ma)",
        allow_localhost_for_tests: bool = False,
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        self.cancel_event = cancel_event
        self.timeout_sec = timeout_sec
        self.min_delay_sec = min_delay_sec
        self.max_retries = max(0, int(max_retries))
        self.user_agent = user_agent
        self.allow_localhost_for_tests = allow_localhost_for_tests
        self._last_request_ts: float = 0.0
        self._last_robots_status: Optional[int] = None
        self._last_http_status: Optional[int] = None
        self.session = requests.Session()
        self.collection_route = proxy_manager.configure_session(self.session)
        retry_cfg = Retry(
            total=self.max_retries,
            backoff_factor=1.0,
            status_forcelist=[500, 502, 503, 504],
            allowed_methods=["GET", "HEAD"],
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry_cfg)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        self.session.headers.update(
            {
                "User-Agent": self.user_agent,
                "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
            }
        )

    def page_url(self, url: str, page_no: int) -> str:
        """URL de la page `page_no` (rotation de couverture, requêtes inchangées par page)."""

        if page_no <= 1:
            return url
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        query["page"] = str(page_no)
        return urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
        )

    def raise_if_cancelled(self) -> None:
        """Point d'annulation coopérative : aucun thread n'est tué, aucun verrou relâché."""

        if self.cancel_event is not None and self.cancel_event.is_set():
            raise CancelledByWatchdog(
                "Collecte annulée par le watchdog (timeout global ou heartbeat expiré)."
            )

    @staticmethod
    def parse_price(raw_text: str) -> Optional[float]:
        """Parse des prix multi-formats réels ('2,149.00 Dhs', '129,00 MAD', '1.299,99 €', '1.299', '£51.77')."""
        if not raw_text:
            return None
        # Extraire uniquement le premier jeton tarifaire pour éviter de concaténer deux prix adjacents
        m_token = re.search(r"-?\d[\d\s\xa0.,]*", raw_text)
        if not m_token:
            return None
        token = m_token.group(0)
        if token.startswith("-"):
            return None
        cleaned = re.sub(r"[\s\xa0]", "", token).strip(".,")
        if not cleaned:
            return None

        if "," in cleaned and "." in cleaned:
            # Ex: 2,149.00 -> ',' milliers, '.' décimal ; 1.299,99 -> '.' milliers, ',' décimal
            if cleaned.rfind(".") > cleaned.rfind(","):
                cleaned = cleaned.replace(",", "")
            else:
                cleaned = cleaned.replace(".", "").replace(",", ".")
        elif "," in cleaned:
            parts = cleaned.split(",")
            if len(parts[-1]) in (1, 2):
                cleaned = "".join(parts[:-1]) + "." + parts[-1]
            elif all(len(p) == 3 for p in parts[1:]):
                cleaned = "".join(parts)
            else:
                return None
        elif "." in cleaned:
            parts = cleaned.split(".")
            # Ex: '1.299' ou '12.490' (séparateur de milliers européen sans décimales)
            if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) <= 3):
                if all(len(p) == 3 for p in parts[1:]):
                    cleaned = "".join(parts)
                else:
                    return None

        try:
            val = float(cleaned)
            if not math.isfinite(val) or val <= 0:
                return None
            return round(val, 2)
        except ValueError:
            return None

    def validate_target_url(self, url: str) -> str:
        """Valide le schéma, l'hôte autorisé et bloque les cibles SSRF privées."""
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https"):
            raise ValueError(f"Schéma URL non autorisé: {parsed.scheme}")
        hostname = (parsed.hostname or "").lower()
        if not hostname:
            raise ValueError("Nom d'hôte manquant dans l'URL cible.")

        if not self.allow_localhost_for_tests:
            if hostname in ("localhost", "127.0.0.1", "::1"):
                raise ValueError("Accès aux adresses locales bloqué par sécurité.")
            is_ip_literal = False
            try:
                ip = ipaddress.ip_address(hostname)
                is_ip_literal = True
            except ValueError:
                ip = None

            if is_ip_literal and ip is not None:
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                    raise ValueError("Accès aux plages IP privées bloqué par sécurité.")
            else:
                try:
                    addr_infos = socket.getaddrinfo(hostname, None)
                    for info in addr_infos:
                        resolved_ip = ipaddress.ip_address(info[4][0])
                        if (
                            resolved_ip.is_private
                            or resolved_ip.is_loopback
                            or resolved_ip.is_link_local
                            or resolved_ip.is_reserved
                        ):
                            raise ValueError("Résolution DNS vers une adresse IP interne bloquée.")
                except socket.gaierror:
                    logger.warning("Résolution DNS impossible pour '%s'.", hostname)

        if self.allowed_domains and not any(
            hostname == d or hostname.endswith(f".{d}") for d in self.allowed_domains
        ):
            raise ValueError(
                f"Domaine '{hostname}' hors de la liste autorisée pour {self.source_name}."
            )
        return url.strip()

    def _safe_get(self, url: str, timeout: float, max_redirects: int = 3) -> requests.Response:
        """Exécute GET sans redirection automatique pour valider chaque saut contre SSRF."""
        current_url = self.validate_target_url(url)
        for _ in range(max_redirects + 1):
            self.raise_if_cancelled()
            resp = self.session.get(current_url, timeout=timeout, allow_redirects=False)
            self.raise_if_cancelled()
            if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("Location")
                if not location:
                    return resp
                next_hop = urljoin(current_url, location)
                current_url = self.validate_target_url(next_hop)
                continue
            return resp
        raise requests.TooManyRedirects(f"Trop de redirections HTTP sur {self.source_name}.")

    def is_allowed_by_robots(self, url: str) -> bool:
        """Vérifie robots.txt avant toute requête automatisée et respecte Crawl-delay (RFC 9309)."""
        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        rp = RobotFileParser()
        self._last_robots_status = None
        try:
            self.validate_target_url(robots_url)
            resp = self._safe_get(robots_url, timeout=min(self.timeout_sec, 5.0))
            self._last_robots_status = resp.status_code
            if resp.status_code in (401, 403, 429) or resp.status_code >= 500:
                return False
            if resp.status_code >= 400:
                # 404 / 410 = absence de fichier robots.txt (autorisé selon RFC 9309)
                return True
            rp.parse(resp.text.splitlines())
            crawl_delay = rp.crawl_delay(self.user_agent)
            if crawl_delay is not None and float(crawl_delay) > self.min_delay_sec:
                self.min_delay_sec = float(crawl_delay)
            return rp.can_fetch(self.user_agent, url)
        except (ValueError, requests.RequestException) as exc:
            logger.warning("Impossible de valider robots.txt sur %s (%s) — application de la politique fail-open RFC 9309", robots_url, exc)
            self._last_robots_status = 0
            return True

    def _robots_denial_status(self) -> str:
        if self._last_robots_status == 429:
            return "rate_limited"
        if self._last_robots_status is None or self._last_robots_status == 0 or self._last_robots_status >= 500:
            return "source_unavailable"
        return "blocked_policy"

    def _respect_rate_limit(self) -> None:
        self.raise_if_cancelled()
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.min_delay_sec and self._last_request_ts > 0:
            wait_sec = self.min_delay_sec - elapsed
            if self.cancel_event is not None:
                # Attente interruptible : le watchdog peut demander l'arrêt pendant le délai.
                if self.cancel_event.wait(wait_sec):
                    self.raise_if_cancelled()
            else:
                time.sleep(wait_sec)
        self._last_request_ts = time.monotonic()

    def fetch_html(self, url: str) -> str:
        """Récupère le HTML via Requests avec timeout, validation SSRF, gestion d'erreurs et rate-limiting."""
        safe_url = self.validate_target_url(url)
        self._respect_rate_limit()
        response = self._safe_get(safe_url, timeout=self.timeout_sec)
        self._last_http_status = response.status_code
        if response.status_code == 429:
            retry_raw = response.headers.get("Retry-After")
            retry_after = float(retry_raw) if retry_raw and retry_raw.isdigit() else None
            raise RateLimitedError(
                f"Limitation de fréquence HTTP 429 sur {self.source_name}.",
                retry_after_sec=retry_after,
            )
        if response.status_code in (401, 403):
            raise PermissionError(
                f"Accès bloqué par la source ({response.status_code}) sur {self.source_name}."
            )
        response.raise_for_status()
        if self._contains_bot_challenge(response.text):
            raise PermissionError(
                f"Challenge anti-bot / CAPTCHA détecté sur {self.source_name}. Collecte interrompue."
            )
        return response.text

    def fetch_html_playwright(self, url: str, wait_selector: Optional[str] = None) -> str:
        """
        Rendu dynamique via Playwright pour les sources autorisées nécessitant JavaScript.
        Lève RuntimeError si les binaires navigateur Playwright ne sont pas installés.
        """
        safe_url = self.validate_target_url(url)
        self._respect_rate_limit()
        self.raise_if_cancelled()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError("Playwright n'est pas installé dans cet environnement.") from exc

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(user_agent=self.user_agent)
                page.goto(safe_url, timeout=int(self.timeout_sec * 1000), wait_until="domcontentloaded")
                if wait_selector:
                    page.wait_for_selector(wait_selector, timeout=int(self.timeout_sec * 1000))
                html = page.content()
                if self._contains_bot_challenge(html):
                    raise PermissionError(
                        f"CAPTCHA ou restriction d'accès détecté via Playwright sur {self.source_name}."
                    )
                return html
            finally:
                browser.close()

    @staticmethod
    def _contains_bot_challenge(html: str) -> bool:
        lower = html.lower()
        markers = (
            "captcha",
            "robot check",
            "cf-browser-verification",
            "are you a human",
        )
        return any(m in lower for m in markers)

    @staticmethod
    def is_empty_html(html: Optional[str]) -> bool:
        if not html or not html.strip():
            return True
        soup = BeautifulSoup(html, "html.parser")
        text = soup.get_text(" ", strip=True)
        return len(text) == 0 and len(soup.find_all(["article", "div", "li", "a"])) == 0

    @staticmethod
    def parse_soup(html: str) -> BeautifulSoup:
        return BeautifulSoup(html, "html.parser")

    @staticmethod
    def deduplicate_products(products: List[ScrapedProduct]) -> List[ScrapedProduct]:
        """Déduplique les produits collectés selon (model_ref, seller_name, platform)."""
        seen: set[tuple[str, str, str]] = set()
        unique: List[ScrapedProduct] = []
        for item in products:
            key = (
                item.model_ref.strip().upper(),
                item.seller_name.strip().lower(),
                item.platform.strip().lower(),
            )
            if key in seen:
                continue
            if item.price <= 0 or not item.name.strip() or not item.model_ref.strip():
                continue
            seen.add(key)
            unique.append(item)
        return unique

    @staticmethod
    def validate_product(product: ScrapedProduct) -> Optional[ScrapedProduct]:
        """Valide et normalise un enregistrement produit collecté."""
        if not product.name.strip() or not product.model_ref.strip():
            return None
        if not math.isfinite(product.price) or product.price <= 0:
            return None
        curr = product.currency.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", curr):
            return None
        if product.source_url is not None:
            parsed = urlparse(product.source_url.strip())
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                return None
            product.source_url = product.source_url.strip()

        allowed_avail = {"in_stock", "low_stock", "out_of_stock", "unverified"}
        if product.availability not in allowed_avail:
            product.availability = "unverified"

        now_limit = datetime.now(timezone.utc) + timedelta(minutes=5)
        valid_reviews = []
        for r in product.reviews:
            if not (1 <= r.rating <= 5 and r.review_text.strip()):
                continue
            r_dt = (
                r.review_date.replace(tzinfo=timezone.utc)
                if r.review_date.tzinfo is None
                else r.review_date.astimezone(timezone.utc)
            )
            if r_dt > now_limit:
                continue
            r.review_date = r_dt
            valid_reviews.append(r)

        product.name = " ".join(product.name.split())
        product.brand = " ".join(product.brand.split()) or "Non spécifiée"
        product.model_ref = product.model_ref.strip()
        product.currency = curr
        product.reviews = valid_reviews
        return product

    @abstractmethod
    def scrape(self, target_url: Optional[str] = None, max_pages: int = 1) -> ScrapeResult:
        """Exécute la collecte complète et retourne un ScrapeResult normalisé."""

    @staticmethod
    def utc_now() -> datetime:
        return datetime.now(timezone.utc)
