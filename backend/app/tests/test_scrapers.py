import pytest

from app.scrapers import (
    AmazonScraper,
    JumiaScraper,
)


def test_amazon_scraper_respects_policy_without_paapi(monkeypatch):
    monkeypatch.delenv("AMAZON_PAAPI_ACCESS_KEY", raising=False)
    monkeypatch.delenv("AMAZON_PAAPI_SECRET_KEY", raising=False)
    scraper = AmazonScraper()
    res = scraper.scrape()
    assert res.status == "blocked_policy"
    assert res.products == []
    assert len(res.errors) == 1


def test_amazon_html_parser_bs4():
    html = """
    <div data-asin="B09XS7JWHH">
      <h2>Sony WH-1000XM5 Casque Sans Fil</h2>
      <span class="a-price"><span class="a-offscreen">329,99 €</span></span>
    </div>
    """
    scraper = AmazonScraper()
    items = scraper.parse_html(html)
    assert len(items) == 1
    assert items[0].model_ref == "ASIN-B09XS7JWHH"
    assert items[0].price == 329.99


def test_amazon_dp_detail_page_html_parser_bs4():
    html = """
    <html>
      <head><link rel="canonical" href="https://www.amazon.com/dp/B0D1XD1ZV3" /></head>
      <body>
        <input id="ASIN" value="B0D1XD1ZV3" />
        <span id="productTitle">Apple AirPods Pro 2</span>
        <a id="bylineInfo">Visit the Apple Store</a>
        <div id="corePriceDisplay_desktop_feature_div">
          <span class="a-price"><span class="a-offscreen">$189.99</span></span>
        </div>
        <div id="availability"><span>In Stock</span></div>
      </body>
    </html>
    """
    scraper = AmazonScraper()
    items = scraper.parse_html(html)
    assert len(items) == 1
    assert items[0].model_ref == "ASIN-B0D1XD1ZV3"
    assert items[0].brand == "Apple"
    assert items[0].price == 189.99
    assert items[0].currency == "USD"
    assert items[0].availability == "in_stock"


def test_jumia_catalog_and_reviews_parser_and_ssrf_guard():
    html = """
    <article class="prd" data-id="JUM9981">
      <a class="core" href="/produit-test.html" data-gtm-brand="Samsung" data-gtm-category="Smartphones/Android">
        <h3 class="name">Samsung Galaxy S24 Ultra</h3>
        <div class="prc">2,149.00 Dhs</div>
        <span class="rv-cnt">(3)</span>
      </a>
    </article>
    <a aria-label="Page suivante" href="/electronique/?page=2">Suivant</a>
    """
    scraper = JumiaScraper()
    items, next_url, rev_counts = scraper.parse_catalog_html(html)
    assert len(items) == 1
    assert items[0].model_ref == "JUM-JUM9981"
    assert items[0].price == 2149.0
    assert items[0].currency == "MAD"
    assert items[0].source_url == "https://www.jumia.ma/produit-test.html"
    assert items[0].verification_status == "verified"
    assert next_url == "/electronique/?page=2"
    assert rev_counts["JUM9981"] == 3

    rev_html = """
    <article>
      <div class="stars">5 out of 5</div>
      <h3>Excellent produit</h3>
      <p class="-pvm">Fonctionne parfaitement.</p>
      <span>08-12-2026</span>
      <span>par Karim</span>
      <span>Achat vérifié</span>
    </article>
    """
    reviews = scraper.parse_reviews_html(
        rev_html,
        review_page_url="https://www.jumia.ma/catalog/productratingsreviews/sku/JUM9981/",
    )
    assert len(reviews) == 1
    assert reviews[0].rating == 5
    assert reviews[0].author == "Karim"
    assert reviews[0].verification_status == "verified"
    assert "Fonctionne parfaitement" in reviews[0].review_text

    with pytest.raises(ValueError):
        scraper.validate_target_url("http://127.0.0.1:8000/internal")
    with pytest.raises(ValueError):
        scraper.validate_target_url("https://evil.example.org/test")


def test_jumia_product_link_wins_over_earlier_login_anchor():
    """Régression : un lien de connexion placé avant la fiche produit ne doit
    jamais devenir la provenance enregistrée."""
    html = """
    <article class="prd">
      <a href="/customer/account/login/"><span>Mon compte</span></a>
      <a class="core" href="/itel-smart-tv-43.html" data-gtm-id="IT879EA0J5XK4NAFAMZ"
         data-gtm-brand="Itel" data-gtm-category="Electronics/TV">
        <h3 class="name">Itel Smart TV 43 Pouces</h3>
        <div class="prc">2 149,00 Dhs</div>
      </a>
    </article>
    <article class="prd">
      <a href="/customer/account/login/"><span>Connexion</span></a>
      <h3 class="name">Carte sans fiche produit</h3>
      <div class="prc">99,00 Dhs</div>
    </article>
    """
    scraper = JumiaScraper()
    items, _, _ = scraper.parse_catalog_html(html)
    assert len(items) == 1
    assert items[0].model_ref == "JUM-IT879EA0J5XK4NAFAMZ"
    assert items[0].source_url == "https://www.jumia.ma/itel-smart-tv-43.html"
    assert "customer/account/login" not in items[0].source_url
