import random
import time
import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import requests
from bs4 import BeautifulSoup
from loguru import logger
from tenacity import retry, stop_after_attempt, wait_exponential

from config.settings import config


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
    scraped_at: datetime = field(default_factory=datetime.utcnow)
    error: Optional[str] = None

    @property
    def is_valid(self) -> bool:
        return self.price is not None and self.price > 0 and self.name is not None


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
        if value is None:
            return None
        try:
            s = str(value).replace("Rp", "").replace("$", "").strip()
            # Indonesian format: 1.500.000 or 1.500.000,50
            if "," in s and "." in s:
                # European/Indonesian: dots = thousands, comma = decimal
                s = s.replace(".", "").replace(",", ".")
            elif "," in s:
                # Could be thousands separator (1,500) or decimal (1,5)
                parts = s.split(",")
                if len(parts) == 2 and len(parts[1]) <= 2:
                    s = s.replace(",", ".")  # treat as decimal
                else:
                    s = s.replace(",", "")   # treat as thousands
            # else: plain float like "4.5" — leave as-is
            return float(s)
        except (ValueError, AttributeError):
            return None

    def _safe_int(self, value) -> Optional[int]:
        if value is None:
            return None
        try:
            cleaned = str(value).replace(",", "").replace(".", "").replace("+", "").replace("k", "000").strip()
            return int(cleaned)
        except (ValueError, AttributeError):
            return None
