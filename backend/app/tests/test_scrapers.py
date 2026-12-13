import pytest

from app.scrapers import (
    AmazonScraper,
    AuthorizedSourceScraper,
    JumiaScraper,
    UltraPCScraper,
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


def test_ultrapc_catalog_parser_preserves_mad_and_zero_fake_reviews():
    html = """
    <article class="block-product-miniature">
      <p class="block-product-title"><a href="https://www.ultrapc.ma/pc-pro/4512-lenovo.html">Lenovo ThinkPad X1</a></p>
      <div class="block-product-price"><span class="price">18 990,00 MAD</span></div>
    </article>
    """
    scraper = UltraPCScraper()
    items, _ = scraper.parse_catalog_html(html)
    assert len(items) == 1
    assert items[0].model_ref == "UPC-4512"
    assert items[0].price == 18990.0
    assert items[0].currency == "MAD"
    assert items[0].reviews == []


def test_authorized_source_bs4_parsing_authentic_gbp_and_no_fake_reviews():
    html = """
    <article class="product_pod">
      <p class="star-rating Five"></p>
      <h3><a href="item-one_1/index.html" title="Data Science From Scratch">Data Science From Scratch</a></h3>
      <p class="price_color">£30.00</p>
      <p class="instock availability">In stock</p>
    </article>
    <article class="product_pod">
      <p class="star-rating Five"></p>
      <h3><a href="item-one_1/index.html" title="Data Science From Scratch">Data Science From Scratch</a></h3>
      <p class="price_color">£30.00</p>
      <p class="instock availability">In stock</p>
    </article>
    <li class="next"><a href="page-2.html">next</a></li>
    """
    scraper = AuthorizedSourceScraper()
    items, next_url = scraper.parse_books_html(
        html, base_url="https://books.toscrape.com/catalogue/page-1.html"
    )
    assert len(items) == 1
    assert items[0].price == 30.0
    assert items[0].currency == "GBP"
    assert items[0].reviews == []
    assert items[0].source_url == "https://books.toscrape.com/catalogue/item-one_1/index.html"
    assert next_url == "https://books.toscrape.com/catalogue/page-2.html"
