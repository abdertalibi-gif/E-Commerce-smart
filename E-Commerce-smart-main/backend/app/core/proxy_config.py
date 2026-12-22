from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote, urlparse, urlunparse


_ALLOWED_PROXY_SCHEMES = ("http", "https")
_CREDENTIAL_IN_URL_RE = re.compile(r"(https?://)([^:/@\s]+):([^@\s]+)@")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        val = float(raw.strip())
        return val if val > 0 else default
    except ValueError:
        return default


def mask_proxy_url(url: Optional[str]) -> Optional[str]:
    """Return a proxy URL with any embedded username/password masked."""
    if not url:
        return None
    try:
        parsed = urlparse(url.strip())
        if not parsed.scheme or not parsed.netloc:
            return _CREDENTIAL_IN_URL_RE.sub(r"\1***:***@", url)
        host = parsed.hostname or ""
        port = f":{parsed.port}" if parsed.port else ""
        if parsed.username or parsed.password:
            netloc = f"***:***@{host}{port}"
        else:
            netloc = f"{host}{port}"
        return urlunparse((parsed.scheme, netloc, parsed.path or "", "", "", ""))
    except Exception:
        return _CREDENTIAL_IN_URL_RE.sub(r"\1***:***@", url)


def redact_proxy_secrets(text: str, password: Optional[str] = None) -> str:
    """Redact proxy credentials from log lines or error messages."""
    if not text:
        return text
    redacted = _CREDENTIAL_IN_URL_RE.sub(r"\1***:***@", text)
    if password:
        redacted = redacted.replace(password, "***")
    return redacted


@dataclass(frozen=True)
class ProxySettings:
    enabled: bool
    required: bool
    http_url: Optional[str]
    https_url: Optional[str]
    username: Optional[str]
    password: Optional[str]
    health_check_url: str
    health_check_timeout_sec: float

    @property
    def is_configured(self) -> bool:
        return bool(self.http_url or self.https_url)

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.enabled and not self.required:
            return errors
        if not self.is_configured:
            errors.append("Proxy enabled/required but no PROXY_URL, PROXY_HTTP_URL, or PROXY_HTTPS_URL is set.")
            return errors
        for label, url in (("http", self.http_url), ("https", self.https_url)):
            if not url:
                continue
            parsed = urlparse(url)
            if parsed.scheme.lower() not in _ALLOWED_PROXY_SCHEMES:
                errors.append(
                    f"Unsupported {label} proxy scheme '{parsed.scheme}'. Only HTTP/HTTPS proxies are allowed."
                )
            if not parsed.hostname:
                errors.append(f"Invalid {label} proxy URL: missing hostname.")
        return errors

    def _inject_credentials(self, url: Optional[str]) -> Optional[str]:
        if not url:
            return None
        parsed = urlparse(url)
        if parsed.username or parsed.password:
            return url
        if self.username and self.password:
            user = quote(self.username, safe="")
            pwd = quote(self.password, safe="")
            host = parsed.hostname or ""
            port = f":{parsed.port}" if parsed.port else ""
            return urlunparse((parsed.scheme, f"{user}:{pwd}@{host}{port}", parsed.path or "", "", "", ""))
        return url

    def build_requests_proxies(self) -> dict[str, str]:
        proxies: dict[str, str] = {}
        http_u = self._inject_credentials(self.http_url or self.https_url)
        https_u = self._inject_credentials(self.https_url or self.http_url)
        if http_u:
            proxies["http"] = http_u
        if https_u:
            proxies["https"] = https_u
        return proxies

    def primary_masked_url(self) -> Optional[str]:
        return mask_proxy_url(self.https_url or self.http_url)


def load_proxy_settings() -> ProxySettings:
    """Load proxy configuration strictly from environment variables."""
    base_url = (os.getenv("PROXY_URL") or "").strip() or None
    http_url = (os.getenv("PROXY_HTTP_URL") or "").strip() or base_url
    https_url = (os.getenv("PROXY_HTTPS_URL") or "").strip() or base_url
    username = (os.getenv("PROXY_USERNAME") or "").strip() or None
    password = (os.getenv("PROXY_PASSWORD") or "").strip() or None
    enabled = _env_bool("PROXY_ENABLED", default=bool(http_url or https_url))
    required = _env_bool("PROXY_REQUIRED", default=False)
    health_check_url = (os.getenv("PROXY_HEALTH_CHECK_URL") or "https://www.jumia.ma").strip()
    health_check_timeout_sec = _env_float("PROXY_HEALTH_CHECK_TIMEOUT_SEC", default=8.0)

    return ProxySettings(
        enabled=enabled,
        required=required,
        http_url=http_url,
        https_url=https_url,
        username=username,
        password=password,
        health_check_url=health_check_url,
        health_check_timeout_sec=health_check_timeout_sec,
    )
