"""Marketplace detection and scraper factory.

Scraper classes are imported lazily inside :func:`get_scraper` so that
importing this package (for example from the dashboard) does not pull in
Playwright or Selenium. Only the scraper that is actually requested is
loaded.
"""

import importlib
from urllib.parse import urlparse

from scrapers.base import ProductData

__all__ = ["ProductData", "detect_marketplace", "get_scraper", "SCRAPER_MAP"]

# Marketplace name to "module:ClassName". Kept as strings so importing this
# package stays cheap and free of browser-automation dependencies.
SCRAPER_MAP = {
    "tokopedia": "scrapers.tokopedia:TokopediaScraper",
    "shopee": "scrapers.shopee:ShopeeScraper",
    "amazon": "scrapers.amazon:AmazonScraper",
}


def get_scraper(marketplace: str):
    """Factory function: return the right scraper for a marketplace."""
    if not isinstance(marketplace, str):
        raise ValueError(f"Unknown marketplace: {marketplace!r}")
    target = SCRAPER_MAP.get(marketplace.strip().lower())
    if target is None:
        raise ValueError(
            f"Unknown marketplace: {marketplace}. "
            f"Choose from: {sorted(SCRAPER_MAP)}"
        )
    module_name, class_name = target.split(":")
    module = importlib.import_module(module_name)
    return getattr(module, class_name)()


def _host_matches(hostname: str, domain: str) -> bool:
    """True when hostname is domain itself or a subdomain of it."""
    return hostname == domain or hostname.endswith("." + domain)


def detect_marketplace(url: str) -> str:
    """Auto-detect marketplace from the URL hostname.

    Matching is done on the parsed hostname, not on substrings of the whole
    URL, so lookalike hosts such as ``tokopedia.com.evil.example`` or a
    query string that merely mentions a marketplace are rejected.
    """
    if not isinstance(url, str) or not url.strip():
        raise ValueError(f"Cannot detect marketplace from URL: {url!r}")
    hostname = (urlparse(url.strip()).hostname or "").lower().rstrip(".")
    if not hostname:
        raise ValueError(f"Cannot detect marketplace from URL: {url}")

    if _host_matches(hostname, "tokopedia.com"):
        return "tokopedia"
    if _host_matches(hostname, "shopee.co.id") or _host_matches(hostname, "shopee.com"):
        return "shopee"
    # Amazon runs on many country domains: amazon.com, amazon.co.uk,
    # amazon.de, amazon.co.jp, and so on. The label directly left of the
    # public suffix must be exactly "amazon".
    labels = hostname.split(".")
    if "amazon" in labels:
        suffix = labels[labels.index("amazon") + 1:]
        if len(suffix) == 1 and len(suffix[0]) >= 2:
            return "amazon"
        if len(suffix) == 2 and suffix[0] in ("co", "com") and len(suffix[1]) == 2:
            return "amazon"
    raise ValueError(f"Cannot detect marketplace from URL: {url}")
