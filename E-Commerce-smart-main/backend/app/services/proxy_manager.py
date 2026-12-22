from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Literal, Optional

import requests

from app.core.proxy_config import (
    ProxySettings,
    load_proxy_settings,
    redact_proxy_secrets,
)
from app.schemas.proxy import ProxyHealthCheckOut, ProxyStatusOut

logger = logging.getLogger("smart_ecommerce.proxy_manager")


class ProxyUnavailableError(RuntimeError):
    """Raised when an authorized proxy is required/enabled but unavailable or invalid.

    Never falls back to the direct public IP.
    """


class ProxyManager:
    """Centralized, fail-closed proxy manager for authorized data collection."""

    def __init__(self) -> None:
        self._health: Literal["ONLINE", "OFFLINE", "UNKNOWN"] = "UNKNOWN"
        self._connection_status: str = "Not checked"
        self._last_health_check: Optional[datetime] = None
        self._errors: list[str] = []

    def get_settings(self) -> ProxySettings:
        return load_proxy_settings()

    def get_requests_proxies(self) -> Optional[dict[str, str]]:
        """Return requests-compatible proxies dict, or None for DIRECT.

        Fails closed (raises ProxyUnavailableError) if proxy is enabled/required
        but misconfigured. Never silently falls back to direct IP.
        """
        cfg = self.get_settings()
        if not cfg.enabled and not cfg.required:
            return None

        errors = cfg.validate()
        if errors:
            self._health = "OFFLINE"
            self._connection_status = "Misconfigured"
            self._errors = errors
            raise ProxyUnavailableError("; ".join(errors))

        proxies = cfg.build_requests_proxies()
        if not proxies:
            msg = "Proxy is enabled/required but no valid proxy endpoints could be built."
            self._health = "OFFLINE"
            self._connection_status = "Unavailable"
            self._errors = [msg]
            raise ProxyUnavailableError(msg)

        return proxies

    def configure_session(self, session: requests.Session) -> Literal["DIRECT", "AUTHORIZED PROXY"]:
        """Configure a requests.Session with either the authorized proxy or explicit direct mode."""
        session.trust_env = False
        proxies = self.get_requests_proxies()
        if proxies is None:
            session.proxies.clear()
            return "DIRECT"
        session.proxies.clear()
        session.proxies.update(proxies)
        return "AUTHORIZED PROXY"

    def check_health(self) -> ProxyHealthCheckOut:
        """Actively verify proxy connectivity without exposing credentials."""
        cfg = self.get_settings()
        now = datetime.now(timezone.utc)
        self._last_health_check = now

        if not cfg.enabled and not cfg.required:
            self._health = "UNKNOWN"
            self._connection_status = "Direct collection (proxy disabled)"
            self._errors = []
            return ProxyHealthCheckOut(
                proxy_configured=cfg.is_configured,
                proxy_enabled=cfg.enabled,
                proxy_required=cfg.required,
                proxy_health="UNKNOWN",
                connection_status=self._connection_status,
                last_health_check=now,
                collection_route="DIRECT",
                masked_proxy_url=cfg.primary_masked_url(),
                proxy_errors=[],
                checked_url=None,
                latency_ms=None,
            )

        validation_errors = cfg.validate()
        if validation_errors:
            self._health = "OFFLINE"
            self._connection_status = "Configuration invalid"
            self._errors = validation_errors
            return ProxyHealthCheckOut(
                proxy_configured=cfg.is_configured,
                proxy_enabled=cfg.enabled,
                proxy_required=cfg.required,
                proxy_health="OFFLINE",
                connection_status=self._connection_status,
                last_health_check=now,
                collection_route="AUTHORIZED PROXY",
                masked_proxy_url=cfg.primary_masked_url(),
                proxy_errors=list(self._errors),
                checked_url=cfg.health_check_url,
                latency_ms=None,
            )

        proxies = cfg.build_requests_proxies()
        t0 = time.monotonic()
        try:
            resp = requests.head(
                cfg.health_check_url,
                proxies=proxies,
                timeout=cfg.health_check_timeout_sec,
                allow_redirects=True,
                headers={"User-Agent": "SmartEcommerceIntelligenceBot/1.0"},
            )
            latency_ms = int((time.monotonic() - t0) * 1000)
            if resp.status_code == 407:
                self._health = "OFFLINE"
                self._connection_status = "Proxy authentication failed (HTTP 407)"
                self._errors = [self._connection_status]
            elif resp.status_code >= 500:
                self._health = "OFFLINE"
                self._connection_status = f"Target/proxy error (HTTP {resp.status_code})"
                self._errors = [self._connection_status]
            else:
                self._health = "ONLINE"
                self._connection_status = f"Connected (HTTP {resp.status_code})"
                self._errors = []
            return ProxyHealthCheckOut(
                proxy_configured=cfg.is_configured,
                proxy_enabled=cfg.enabled,
                proxy_required=cfg.required,
                proxy_health=self._health,
                connection_status=self._connection_status,
                last_health_check=now,
                collection_route="AUTHORIZED PROXY",
                masked_proxy_url=cfg.primary_masked_url(),
                proxy_errors=list(self._errors),
                checked_url=cfg.health_check_url,
                latency_ms=latency_ms,
            )
        except Exception as exc:
            safe_err = redact_proxy_secrets(str(exc), password=cfg.password)
            self._health = "OFFLINE"
            self._connection_status = "Proxy connection failed"
            self._errors = [safe_err]
            logger.warning("Proxy health check failed: %s", safe_err)
            return ProxyHealthCheckOut(
                proxy_configured=cfg.is_configured,
                proxy_enabled=cfg.enabled,
                proxy_required=cfg.required,
                proxy_health="OFFLINE",
                connection_status=self._connection_status,
                last_health_check=now,
                collection_route="AUTHORIZED PROXY",
                masked_proxy_url=cfg.primary_masked_url(),
                proxy_errors=list(self._errors),
                checked_url=cfg.health_check_url,
                latency_ms=None,
            )

    def get_status(self) -> ProxyStatusOut:
        cfg = self.get_settings()
        route: Literal["DIRECT", "AUTHORIZED PROXY"] = (
            "AUTHORIZED PROXY" if (cfg.enabled or cfg.required) else "DIRECT"
        )
        status_text = self._connection_status
        if route == "DIRECT" and self._health == "UNKNOWN":
            status_text = "Direct collection (proxy disabled)"
        return ProxyStatusOut(
            proxy_configured=cfg.is_configured,
            proxy_enabled=cfg.enabled,
            proxy_required=cfg.required,
            proxy_health=self._health,
            connection_status=status_text,
            last_health_check=self._last_health_check,
            collection_route=route,
            masked_proxy_url=cfg.primary_masked_url(),
            proxy_errors=list(self._errors),
        )


proxy_manager = ProxyManager()
