import pytest
import requests
from fastapi.testclient import TestClient

from app.core.proxy_config import load_proxy_settings, mask_proxy_url, redact_proxy_secrets
from app.main import app
from app.scrapers.amazon_scraper import AmazonScraper
from app.scrapers.jumia_scraper import JumiaScraper
from app.services.proxy_manager import ProxyManager, ProxyUnavailableError


def test_proxy_configuration_from_env(monkeypatch):
    monkeypatch.setenv("PROXY_ENABLED", "true")
    monkeypatch.setenv("PROXY_URL", "http://proxy.example.com:8080")
    monkeypatch.setenv("PROXY_USERNAME", "alice")
    monkeypatch.setenv("PROXY_PASSWORD", "s3cr3t_pass")

    cfg = load_proxy_settings()
    assert cfg.enabled is True
    assert cfg.is_configured is True
    assert cfg.validate() == []
    proxies = cfg.build_requests_proxies()
    assert proxies["http"] == "http://alice:s3cr3t_pass@proxy.example.com:8080"
    assert proxies["https"] == "http://alice:s3cr3t_pass@proxy.example.com:8080"


def test_proxy_rejects_unsupported_scheme(monkeypatch):
    monkeypatch.setenv("PROXY_ENABLED", "true")
    monkeypatch.setenv("PROXY_URL", "socks5://proxy.example.com:1080")

    cfg = load_proxy_settings()
    errors = cfg.validate()
    assert any("Unsupported" in e for e in errors)


def test_secret_masking_and_redaction():
    masked = mask_proxy_url("https://alice:super_secret_123@proxy.example.com:8443")
    assert masked == "https://***:***@proxy.example.com:8443"
    assert "super_secret_123" not in masked

    redacted = redact_proxy_secrets(
        "Failed connecting to http://alice:super_secret_123@proxy.example.com:8080 with super_secret_123",
        password="super_secret_123",
    )
    assert "super_secret_123" not in redacted
    assert "***:***" in redacted


def test_no_direct_ip_fallback_when_required(monkeypatch):
    monkeypatch.setenv("PROXY_REQUIRED", "true")
    monkeypatch.setenv("PROXY_ENABLED", "false")
    monkeypatch.delenv("PROXY_URL", raising=False)
    monkeypatch.delenv("PROXY_HTTP_URL", raising=False)
    monkeypatch.delenv("PROXY_HTTPS_URL", raising=False)

    mgr = ProxyManager()
    with pytest.raises(ProxyUnavailableError):
        mgr.get_requests_proxies()


def test_proxy_authentication_failure_407(monkeypatch):
    monkeypatch.setenv("PROXY_ENABLED", "true")
    monkeypatch.setenv("PROXY_URL", "http://proxy.example.com:8080")
    monkeypatch.setenv("PROXY_USERNAME", "alice")
    monkeypatch.setenv("PROXY_PASSWORD", "wrong_pass")

    class FakeResp:
        status_code = 407

    monkeypatch.setattr(requests, "head", lambda *args, **kwargs: FakeResp())
    mgr = ProxyManager()
    out = mgr.check_health()
    assert out.proxy_health == "OFFLINE"
    assert "407" in out.connection_status
    assert "wrong_pass" not in (out.masked_proxy_url or "")


def test_proxy_connection_timeout(monkeypatch):
    monkeypatch.setenv("PROXY_ENABLED", "true")
    monkeypatch.setenv("PROXY_URL", "http://alice:secret99@proxy.example.com:8080")
    monkeypatch.setenv("PROXY_PASSWORD", "secret99")

    def raise_timeout(*args, **kwargs):
        raise requests.exceptions.ConnectTimeout("timed out via http://alice:secret99@proxy.example.com:8080")

    monkeypatch.setattr(requests, "head", raise_timeout)
    mgr = ProxyManager()
    out = mgr.check_health()
    assert out.proxy_health == "OFFLINE"
    assert out.proxy_errors
    assert "secret99" not in out.proxy_errors[0]


def test_scrapers_share_centralized_proxy_session(monkeypatch):
    monkeypatch.setenv("PROXY_ENABLED", "true")
    monkeypatch.setenv("PROXY_URL", "http://proxy.example.com:8080")

    jumia = JumiaScraper()
    amazon = AmazonScraper()
    assert jumia.collection_route == "AUTHORIZED PROXY"
    assert amazon.collection_route == "AUTHORIZED PROXY"
    assert jumia.session.trust_env is False
    assert amazon.session.trust_env is False
    assert jumia.session.proxies["https"] == "http://proxy.example.com:8080"
    assert amazon.session.proxies["https"] == "http://proxy.example.com:8080"


def test_proxy_api_endpoints_never_expose_secrets(monkeypatch):
    monkeypatch.setenv("PROXY_ENABLED", "true")
    monkeypatch.setenv("PROXY_URL", "http://alice:top_secret_pw@proxy.example.com:8080")
    monkeypatch.setenv("PROXY_PASSWORD", "top_secret_pw")

    client = TestClient(app)
    res = client.get("/api/v1/scraping/proxy/status")
    assert res.status_code == 200
    body = res.json()
    assert body["proxy_configured"] is True
    assert body["collection_route"] == "AUTHORIZED PROXY"
    assert "top_secret_pw" not in str(body)
