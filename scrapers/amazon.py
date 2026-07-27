import re
import time
import random
from typing import Optional

import requests
from bs4 import BeautifulSoup
from loguru import logger

from scrapers.base import BaseScraper, ProductData
from config.settings import config


class AmazonScraper(BaseScraper):
    """
    Amazon scraper using Requests + BeautifulSoup.
    Amazon's product pages are partially server-rendered, so BS4 works for basic data.
    Uses aggressive header rotation and delays to avoid blocks.
    """

    marketplace_name = "amazon"
    BASE_URL = "https://www.amazon.com"
    SEARCH_URL = "https://www.amazon.com/s?k={keyword}&page={page}"

    # Amazon-specific headers — crucial for avoiding 503 blocks
    AMAZON_HEADERS = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "max-age=0",
        "Connection": "keep-alive",
        "DNT": "1",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-User": "?1",
    }

    def __init__(self):
        super().__init__()
        self.session.headers.update(self.AMAZON_HEADERS)

    def scrape(self, url: str) -> ProductData:
        result = ProductData(url=url, name="", marketplace=self.marketplace_name, price=0)

        try:
            self._human_delay(2.0, 5.0)
            self.session.headers["User-Agent"] = random.choice(config.USER_AGENTS)

            resp = self.session.get(url, timeout=config.REQUEST_TIMEOUT)
            resp.raise_for_status()

            if "Sorry, we just need to make sure you're not a robot" in resp.text:
                logger.warning(f"[Amazon] CAPTCHA triggered for {url}")
                result.error = "CAPTCHA block"
                return result

            soup = BeautifulSoup(resp.text, "lxml")

            # Product name
            name_el = soup.find("span", {"id": "productTitle"})
            if name_el:
                result.name = name_el.get_text(strip=True)

            # Current price — Amazon has multiple price element patterns
            price_selectors = [
                ("span", {"class": "a-price-whole"}),
                ("span", {"id": "priceblock_ourprice"}),
                ("span", {"id": "priceblock_dealprice"}),
                ("span", {"class": "a-offscreen"}),
            ]

            for tag, attrs in price_selectors:
                price_el = soup.find(tag, attrs)
                if price_el:
                    price_text = price_el.get_text(strip=True)
                    price = self._parse_usd(price_text)
                    if price > 0:
                        result.price = price
                        break

            # Original price (strikethrough)
            orig_el = soup.find("span", {"class": "a-text-price"})
            if orig_el:
                orig_text = orig_el.get_text(strip=True)
                orig_price = self._parse_usd(orig_text)
                if orig_price > result.price:
                    result.original_price = orig_price
                    result.discount_percentage = round(
                        (1 - result.price / orig_price) * 100, 1
                    )

            # Rating
            rating_el = soup.find("span", {"data-hook": "rating-out-of-text"})
            if not rating_el:
                rating_el = soup.find("i", {"data-hook": "average-star-rating"})
            if rating_el:
                rating_text = rating_el.get_text(strip=True)
                m = re.search(r'(\d+\.?\d*)', rating_text)
                if m:
                    result.rating = float(m.group(1))

            # Review count
            review_el = soup.find("span", {"id": "acrCustomerReviewText"})
            if review_el:
                result.review_count = self._safe_int(review_el.get_text(strip=True))

            # Availability / Stock
            avail_el = soup.find("div", {"id": "availability"})
            if avail_el:
                avail_text = avail_el.get_text(strip=True).lower()
                if "in stock" in avail_text:
                    result.stock = 1
                elif "out of stock" in avail_text:
                    result.stock = 0

            # Seller
            seller_el = soup.find("a", {"id": "sellerProfileTriggerId"})
            if seller_el:
                result.seller_name = seller_el.get_text(strip=True)

            # Image
            img_el = soup.find("img", {"id": "landingImage"})
            if img_el:
                result.image_url = img_el.get("data-old-hires") or img_el.get("src")

            # Product ID from URL
            m = re.search(r'/dp/([A-Z0-9]{10})', url)
            if m:
                result.product_id_external = m.group(1)

            # Brand
            brand_el = soup.find("a", {"id": "bylineInfo"})
            if brand_el:
                result.brand = brand_el.get_text(strip=True).replace("Brand: ", "").replace("Visit the ", "").replace(" Store", "")

            logger.success(f"[Amazon] Scraped: {result.name[:60]} — ${result.price:.2f}")

        except requests.HTTPError as e:
            result.error = f"HTTP {e.response.status_code}"
            logger.error(f"[Amazon] HTTP error {url}: {e}")
        except Exception as e:
            result.error = str(e)
            logger.error(f"[Amazon] Error scraping {url}: {e}")

        return result

    def search(self, keyword: str, max_results: int = 20) -> list[ProductData]:
        results = []
        page_num = 1

        while len(results) < max_results and page_num <= 3:
            self._human_delay(2.0, 4.0)
            url = self.SEARCH_URL.format(
                keyword=keyword.replace(" ", "+"), page=page_num
            )
            self.session.headers["User-Agent"] = random.choice(config.USER_AGENTS)

            try:
                resp = self.session.get(url, timeout=config.REQUEST_TIMEOUT)
                resp.raise_for_status()
                soup = BeautifulSoup(resp.text, "lxml")

                # Product cards on search results
                cards = soup.find_all("div", {"data-component-type": "s-search-result"})

                for card in cards:
                    if len(results) >= max_results:
                        break

                    try:
                        link_el = card.find("a", {"class": "a-link-normal", "href": True})
                        if not link_el:
                            continue

                        href = link_el["href"]
                        if not href.startswith("http"):
                            href = self.BASE_URL + href

                        price_el = card.find("span", {"class": "a-price-whole"})
                        name_el = card.find("span", {"class": "a-size-medium"}) or \
                                  card.find("h2")

                        price = self._parse_usd(price_el.get_text() if price_el else "0")
                        name = name_el.get_text(strip=True) if name_el else ""

                        if price > 0 and name:
                            # Rating
                            rating_el = card.find("span", {"class": "a-icon-alt"})
                            rating = None
                            if rating_el:
                                m = re.search(r'(\d+\.?\d*)', rating_el.get_text())
                                if m:
                                    rating = float(m.group(1))

                            review_el = card.find("span", {"class": "a-size-base", "dir": "auto"})
                            review_count = self._safe_int(review_el.get_text() if review_el else None)

                            img_el = card.find("img", {"class": "s-image"})
                            image_url = img_el.get("src") if img_el else None

                            pd = ProductData(
                                url=href,
                                marketplace=self.marketplace_name,
                                name=name,
                                price=price,
                                rating=rating,
                                review_count=review_count,
                                image_url=image_url,
                            )
                            results.append(pd)

                    except Exception as e:
                        logger.warning(f"[Amazon] Card parse error: {e}")

                page_num += 1

            except Exception as e:
                logger.error(f"[Amazon] Search error page {page_num}: {e}")
                break

        return results

    def _parse_usd(self, text: str) -> float:
        """Parse USD format: $1,299.99 -> 1299.99"""
        cleaned = re.sub(r'[^\d.]', '', str(text).replace(",", ""))
        try:
            return float(cleaned)
        except ValueError:
            return 0.0
