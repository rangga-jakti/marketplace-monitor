"""
Tests for scraper logic — runs without actual network calls.
Uses mock responses to validate parsing logic.
"""
import pytest
from unittest.mock import MagicMock, patch
from scrapers.base import ProductData
from scrapers import detect_marketplace, get_scraper
from scrapers.amazon import AmazonScraper


class TestDetectMarketplace:
    def test_tokopedia(self):
        assert detect_marketplace("https://www.tokopedia.com/product/12345") == "tokopedia"

    def test_shopee(self):
        assert detect_marketplace("https://shopee.co.id/product/123/456") == "shopee"

    def test_amazon(self):
        assert detect_marketplace("https://www.amazon.com/dp/B08N5WRWNW") == "amazon"

    def test_unknown_raises(self):
        with pytest.raises(ValueError):
            detect_marketplace("https://lazada.co.id/product/123")


class TestProductData:
    def test_valid_product(self):
        pd = ProductData(url="https://test.com", name="Test", marketplace="shopee", price=100000)
        assert pd.is_valid

    def test_invalid_zero_price(self):
        pd = ProductData(url="https://test.com", name="Test", marketplace="shopee", price=0)
        assert not pd.is_valid

    def test_invalid_no_name(self):
        pd = ProductData(url="https://test.com", name=None, marketplace="shopee", price=50000)
        assert not pd.is_valid


class TestAmazonParser:
    def setup_method(self):
        self.scraper = AmazonScraper()

    def test_parse_usd_basic(self):
        assert self.scraper._parse_usd("$1,299.99") == 1299.99

    def test_parse_usd_no_dollar(self):
        assert self.scraper._parse_usd("299.00") == 299.00

    def test_parse_usd_invalid(self):
        assert self.scraper._parse_usd("N/A") == 0.0

    def test_safe_int(self):
        assert self.scraper._safe_int("1,234") == 1234
        assert self.scraper._safe_int("500+") == 500
        assert self.scraper._safe_int(None) is None

    def test_safe_float(self):
        assert self.scraper._safe_float("4.5") == 4.5
        assert self.scraper._safe_float(None) is None


class TestGetScraper:
    def test_get_tokopedia(self):
        from scrapers.tokopedia import TokopediaScraper
        scraper = get_scraper("tokopedia")
        assert isinstance(scraper, TokopediaScraper)

    def test_get_shopee(self):
        from scrapers.shopee import ShopeeScraper
        scraper = get_scraper("shopee")
        assert isinstance(scraper, ShopeeScraper)

    def test_get_amazon(self):
        scraper = get_scraper("amazon")
        assert isinstance(scraper, AmazonScraper)

    def test_unknown_raises(self):
        with pytest.raises(ValueError):
            get_scraper("lazada")
