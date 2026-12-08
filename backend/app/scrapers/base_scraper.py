from __future__ import annotations

import ipaddress
import logging
import re
import socket
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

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
    reviews: List[ScrapedReview] = field(default_factory=list)


@dataclass
class ScrapeResult:
    source: str
    status: str  # completed | source_unavailable | blocked_policy | failed
    products: List[ScrapedProduct] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    pages_visited: int = 0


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
        user_agent: str = "SmartEcommerceIntelligenceBot/1.0 (+https://github.com/master-sdia-umi/smart-ecommerce; contact: master-sdia@umi.ac.ma)",
        allow_localhost_for_tests: bool = False,
    ) -> None:
        self.timeout_sec = timeout_sec
        self.min_delay_sec = min_delay_sec
        self.user_agent = user_agent
        self.allow_localhost_for_tests = allow_localhost_for_tests
        self._last_request_ts: float = 0.0
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": self.user_agent,
                "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
            }
        )

    @staticmethod
    def parse_price(raw_text: str) -> Optional[float]:
        """Parse des prix multi-formats réels ('2,149.00 Dhs', '129,00 MAD', '1 299,00 €', '£51.77')."""
        if not raw_text:
            return None
        cleaned = re.sub(r"[^\d.,]", "", raw_text.replace("\xa0", "").replace(" ", ""))
        if not cleaned:
            return None
        if "," in cleaned and "." in cleaned:
            # Ex: 2,149.00 -> enlever séparateur milliers ',' ; ou 2.149,00 -> ',' décimal
            if cleaned.rfind(".") > cleaned.rfind(","):
                cleaned = cleaned.replace(",", "")
            else:
                cleaned = cleaned.replace(".", "").replace(",", ".")
        elif "," in cleaned:
            parts = cleaned.split(",")
            # Si 2 chiffres après la virgule (ex: 129,00), c'est un séparateur décimal
            if len(parts[-1]) in (1, 2):
                cleaned = "".join(parts[:-1]) + "." + parts[-1]
            else:
                cleaned = "".join(parts)
        try:
            val = float(cleaned)
            return round(val, 2) if val > 0 else None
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
            try:
                ip = ipaddress.ip_address(hostname)
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                    raise ValueError("Accès aux plages IP privées bloqué par sécurité.")
            except ValueError as exc:
                if "bloqué" in str(exc):
                    raise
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
                    pass

        if self.allowed_domains and not any(
            hostname == d or hostname.endswith(f".{d}") for d in self.allowed_domains
        ):
            raise ValueError(
                f"Domaine '{hostname}' hors de la liste autorisée pour {self.source_name}."
            )
        return url.strip()

    def is_allowed_by_robots(self, url: str) -> bool:
        """Vérifie robots.txt avant toute requête automatisée."""
        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        rp = RobotFileParser()
        try:
            resp = self.session.get(robots_url, timeout=min(self.timeout_sec, 5.0))
            if resp.status_code == 403:
                return False
            if resp.status_code >= 400:
                return True
            rp.parse(resp.text.splitlines())
            return rp.can_fetch(self.user_agent, url)
        except requests.RequestException:
            logger.warning("Impossible de lire robots.txt sur %s", robots_url)
            return False

    def _respect_rate_limit(self) -> None:
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.min_delay_sec and self._last_request_ts > 0:
            time.sleep(self.min_delay_sec - elapsed)
        self._last_request_ts = time.monotonic()

    def fetch_html(self, url: str) -> str:
        """Récupère le HTML via Requests avec timeout, gestion d'erreurs et rate-limiting."""
        safe_url = self.validate_target_url(url)
        self._respect_rate_limit()
        response = self.session.get(safe_url, timeout=self.timeout_sec)
        if response.status_code in (401, 403, 429):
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
        if product.price <= 0:
            return None
        curr = product.currency.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", curr):
            return None
        valid_reviews = [
            r
            for r in product.reviews
            if 1 <= r.rating <= 5 and r.review_text.strip()
        ]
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
