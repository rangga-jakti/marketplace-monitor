from scrapers.tokopedia import TokopediaScraper
from scrapers.shopee import ShopeeScraper
from scrapers.amazon import AmazonScraper
from scrapers.base import ProductData


SCRAPER_MAP = {
    "tokopedia": TokopediaScraper,
    "shopee": ShopeeScraper,
    "amazon": AmazonScraper,
}


def get_scraper(marketplace: str):
    """Factory function — returns the right scraper for a marketplace."""
    scraper_class = SCRAPER_MAP.get(marketplace.lower())
    if not scraper_class:
        raise ValueError(f"Unknown marketplace: {marketplace}. Choose from: {list(SCRAPER_MAP.keys())}")
    return scraper_class()


def detect_marketplace(url: str) -> str:
    """Auto-detect marketplace from URL."""
    url_lower = url.lower()
    if "tokopedia.com" in url_lower:
        return "tokopedia"
    elif "shopee.co.id" in url_lower or "shopee.com" in url_lower:
        return "shopee"
    elif "amazon." in url_lower:
        return "amazon"
    raise ValueError(f"Cannot detect marketplace from URL: {url}")
