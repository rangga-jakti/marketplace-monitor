import math
import random
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import requests
from bs4 import BeautifulSoup
from tenacity import retry, stop_after_attempt, wait_exponential

from config.settings import config


def _utcnow_naive() -> datetime:
    """Current UTC time as a naive datetime, matching the DB columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


@dataclass
class ProductData:
    """Standardized product data across all marketplaces."""
    url: str
    name: str
    marketplace: str
    price: float
    original_price: Optional[float] = None
    discount_percentage: float = 0.0
    stock: Optional[int] = None
    rating: Optional[float] = None
    review_count: Optional[int] = None
    sold_count: Optional[int] = None
    seller_name: Optional[str] = None
    seller_location: Optional[str] = None
    image_url: Optional[str] = None
    category: Optional[str] = None
    brand: Optional[str] = None
    product_id_external: Optional[str] = None
    scraped_at: datetime = field(default_factory=_utcnow_naive)
    error: Optional[str] = None

    @property
    def is_valid(self) -> bool:
        return (
            isinstance(self.name, str)
            and bool(self.name.strip())
            and isinstance(self.price, (int, float))
            and not isinstance(self.price, bool)
            and math.isfinite(self.price)
            and self.price > 0
        )


class BaseScraper(ABC):
    """Base scraper with built-in anti-bot and retry logic."""

    marketplace_name: str = "base"

    def __init__(self):
        self.session = requests.Session()
        self._setup_session()

    def _setup_session(self):
        self.session.headers.update(self._get_headers())

    def _get_headers(self) -> dict:
        return {
            "User-Agent": random.choice(config.USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
        }

    def _get_proxy(self) -> Optional[dict]:
        if not config.PROXY_LIST:
            return None
        proxy = random.choice(config.PROXY_LIST)
        return {"http": proxy, "https": proxy}

    def _human_delay(self, min_s: float = 1.5, max_s: float = 4.0):
        """Simulate human browsing delay."""
        time.sleep(random.uniform(min_s, max_s))

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        reraise=True
    )
    def _get_html(self, url: str) -> BeautifulSoup:
        self._human_delay()
        self.session.headers.update({"User-Agent": random.choice(config.USER_AGENTS)})

        proxies = self._get_proxy()
        resp = self.session.get(
            url,
            proxies=proxies,
            timeout=config.REQUEST_TIMEOUT,
            allow_redirects=True
        )
        resp.raise_for_status()
        return BeautifulSoup(resp.text, "lxml")

    @abstractmethod
    def scrape(self, url: str) -> ProductData:
        """Scrape product data from URL. Must be implemented by each marketplace."""
        pass

    @abstractmethod
    def search(self, keyword: str, max_results: int = 20) -> list[ProductData]:
        """Search products by keyword."""
        pass

    def _safe_float(self, value) -> Optional[float]:
        """Parse a number from scraped text, or return None.

        Handles plain decimals ("4.5", "4,5"), Indonesian thousands
        ("1.500.000", "1.500.000,50"), US thousands ("1,299.99"), and
        surrounding words ("4.8 out of 5 stars"). A single dot is treated
        as a decimal point; use _parse_idr for Rupiah prices where a dot
        is always a thousands separator.
        """
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return float(value) if math.isfinite(value) else None
        match = re.search(r"[-+]?\d[\d.,]*", str(value))
        if not match:
            return None
        s = match.group(0).rstrip(".,")
        try:
            if "," in s and "." in s:
                # The last separator is the decimal separator.
                if s.rfind(",") > s.rfind("."):
                    s = s.replace(".", "").replace(",", ".")
                else:
                    s = s.replace(",", "")
            elif "," in s:
                parts = s.split(",")
                if len(parts) == 2 and len(parts[1]) <= 2:
                    s = s.replace(",", ".")
                else:
                    s = s.replace(",", "")
            elif s.count(".") > 1:
                # Repeated dots can only be thousands separators.
                s = s.replace(".", "")
            result = float(s)
        except ValueError:
            return None
        return result if math.isfinite(result) else None

    def _parse_idr(self, text) -> float:
        """Parse an Indonesian Rupiah price: "Rp1.500.000" -> 1500000.0.

        Dots are thousands separators and a comma is the decimal separator.
        For a price range the first price is used. Returns 0.0 when no
        number is present, matching the previous scraper behaviour.
        """
        if text is None:
            return 0.0
        match = re.search(r"\d[\d.,]*", str(text))
        if not match:
            return 0.0
        s = match.group(0).rstrip(".,").replace(".", "").replace(",", ".")
        try:
            return float(s)
        except ValueError:
            return 0.0

    def _safe_int(self, value) -> Optional[int]:
        """Parse a count from scraped text, or return None.

        Handles "1,234 ratings", "1.234 terjual", "500+", and the compact
        suffixes used by Indonesian marketplaces: "10rb+", "1,5 rb",
        "1.5k", "2jt".
        """
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return int(value) if math.isfinite(value) else None
        match = re.search(
            r"(\d[\d.,]*)\s*(ribu|rb|juta|jt|k)?\b",
            str(value).lower(),
        )
        if not match:
            return None
        token = match.group(1).rstrip(".,")
        suffix = match.group(2)
        multiplier = {"ribu": 1_000, "rb": 1_000, "k": 1_000,
                      "juta": 1_000_000, "jt": 1_000_000}.get(suffix, 1)
        try:
            if multiplier > 1:
                # With a suffix the separator is decimal: "1,5 rb" is 1500.
                number = float(token.replace(".", "").replace(",", ".")
                               if token.count(".") > 1 or
                               ("," in token and "." in token)
                               else token.replace(",", "."))
            elif re.fullmatch(r"\d{1,3}([.,]\d{3})+", token):
                # Grouped thousands without a suffix: "1.234" is 1234.
                number = float(re.sub(r"[.,]", "", token))
            else:
                parsed = self._safe_float(token)
                if parsed is None:
                    return None
                number = parsed
        except ValueError:
            return None
        return int(round(number * multiplier))
