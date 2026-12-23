"""Scraper logic tests. No network calls are made."""

import math
import os
import subprocess
import sys

import pytest

from scrapers import detect_marketplace, get_scraper
from scrapers.amazon import AmazonScraper
from scrapers.base import ProductData


class TestDetectMarketplace:
    def test_tokopedia(self):
        assert detect_marketplace("https://www.tokopedia.com/product/12345") == "tokopedia"

    def test_shopee(self):
        assert detect_marketplace("https://shopee.co.id/product/123/456") == "shopee"

    def test_amazon(self):
        assert detect_marketplace("https://www.amazon.com/dp/B08N5WRWNW") == "amazon"

    def test_amazon_country_domain(self):
        assert detect_marketplace("https://www.amazon.co.uk/dp/B08N5WRWNW") == "amazon"
        assert detect_marketplace("https://www.amazon.de/dp/B08N5WRWNW") == "amazon"

    def test_unknown_raises(self):
        with pytest.raises(ValueError):
            detect_marketplace("https://lazada.co.id/product/123")

    @pytest.mark.parametrize(
        "url",
        [
            "https://tokopedia.com.evil.example/product/123",
            "https://evil.example/?next=tokopedia.com",
            "https://notamazon.com/dp/B08N5WRWNW",
            "https://amazon.evil.example/dp/B08N5WRWNW",
            "https://shopee.co.id.evil.example/product/123",
            "not a url",
            "",
            None,
        ],
    )
    def test_lookalike_and_invalid_urls_raise(self, url):
        with pytest.raises(ValueError):
            detect_marketplace(url)


class TestProductData:
    def test_valid_product(self):
        data = ProductData(url="https://test.com", name="Test", marketplace="shopee", price=100000)
        assert data.is_valid

    def test_invalid_zero_price(self):
        data = ProductData(url="https://test.com", name="Test", marketplace="shopee", price=0)
        assert not data.is_valid

    def test_invalid_no_name(self):
        data = ProductData(url="https://test.com", name=None, marketplace="shopee", price=50000)
        assert not data.is_valid

    def test_invalid_blank_name(self):
        data = ProductData(url="https://test.com", name="  ", marketplace="shopee", price=50000)
        assert not data.is_valid

    @pytest.mark.parametrize("price", [math.nan, math.inf, None, "1000"])
    def test_invalid_price_types(self, price):
        data = ProductData(url="https://test.com", name="Test", marketplace="shopee", price=price)
        assert not data.is_valid


class TestNumberParsing:
    def setup_method(self):
        self.scraper = AmazonScraper()

    def test_parse_usd_basic(self):
        assert self.scraper._parse_usd("$1,299.99") == 1299.99

    def test_parse_usd_no_dollar(self):
        assert self.scraper._parse_usd("299.00") == 299.00

    def test_parse_usd_invalid(self):
        assert self.scraper._parse_usd("N/A") == 0.0

    @pytest.mark.parametrize(
        "value,expected",
        [
            ("1,234", 1234),
            ("500+", 500),
            ("1,234 ratings", 1234),
            ("1.234 terjual", 1234),
            ("10rb+", 10000),
            ("1,5 rb", 1500),
            ("1.5k", 1500),
            ("2jt", 2000000),
            (42, 42),
        ],
    )
    def test_safe_int(self, value, expected):
        assert self.scraper._safe_int(value) == expected

    @pytest.mark.parametrize("value", [None, "abc", ""])
    def test_safe_int_invalid(self, value):
        assert self.scraper._safe_int(value) is None

    @pytest.mark.parametrize(
        "value,expected",
        [
            ("4.5", 4.5),
            ("4,5", 4.5),
            ("Rp1.500.000", 1500000.0),
            ("1.500.000,50", 1500000.5),
            ("$1,299.99", 1299.99),
            ("4.8 out of 5 stars", 4.8),
        ],
    )
    def test_safe_float(self, value, expected):
        assert self.scraper._safe_float(value) == expected

    @pytest.mark.parametrize("value", [None, "N/A", math.nan, math.inf])
    def test_safe_float_invalid(self, value):
        assert self.scraper._safe_float(value) is None

    @pytest.mark.parametrize(
        "value,expected",
        [
            ("Rp1.500.000", 1500000.0),
            ("Rp 2.499.000 - Rp3.000.000", 2499000.0),
            ("Rp1.500,50", 1500.5),
            (None, 0.0),
            ("", 0.0),
        ],
    )
    def test_parse_idr(self, value, expected):
        assert self.scraper._parse_idr(value) == expected


class TestGetScraper:
    def test_get_tokopedia(self):
        from scrapers.tokopedia import TokopediaScraper

        assert isinstance(get_scraper("tokopedia"), TokopediaScraper)

    def test_get_shopee(self):
        from scrapers.shopee import ShopeeScraper

        assert isinstance(get_scraper("shopee"), ShopeeScraper)

    def test_get_amazon(self):
        assert isinstance(get_scraper("amazon"), AmazonScraper)

    def test_get_scraper_normalizes_case_and_space(self):
        assert isinstance(get_scraper(" Amazon "), AmazonScraper)

    @pytest.mark.parametrize("marketplace", ["lazada", "", None, 123])
    def test_unknown_raises(self, marketplace):
        with pytest.raises(ValueError):
            get_scraper(marketplace)


class TestLazyImports:
    def test_dashboard_import_does_not_load_playwright(self):
        """Importing the dashboard must not pull in browser automation."""
        env = dict(os.environ, DATABASE_URL="sqlite://")
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; import dashboard.app; "
                "assert 'playwright' not in sys.modules; "
                "assert 'pandas' not in sys.modules; "
                "print('light import ok')",
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
        assert result.returncode == 0, result.stderr
        assert "light import ok" in result.stdout
