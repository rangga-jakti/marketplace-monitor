import asyncio
import json
import re
from typing import Optional

from loguru import logger
from playwright.async_api import async_playwright, Page, Browser, Route

from scrapers.base import BaseScraper, ProductData
from config.settings import config


class ShopeeScraper(BaseScraper):
    """
    Shopee scraper using Playwright + API interception.
    Shopee's frontend makes API calls we can intercept for cleaner data.
    Fallback to DOM parsing if API interception fails.
    """

    marketplace_name = "shopee"
    BASE_URL = "https://shopee.co.id"
    SEARCH_API = "https://shopee.co.id/api/v4/search/search_items"
    PRODUCT_API = "https://shopee.co.id/api/v4/item/get"

    def __init__(self):
        super().__init__()
        self._browser: Optional[Browser] = None
        self._intercepted_data = {}

    async def _get_browser(self) -> Browser:
        if self._browser is None or not self._browser.is_connected():
            playwright = await async_playwright().start()
            self._browser = await playwright.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-blink-features=AutomationControlled",
                ]
            )
        return self._browser

    async def _intercept_api(self, route: Route):
        """Intercept Shopee's API calls to get raw product data."""
        url = route.request.url
        response = await route.fetch()

        if "api/v4/item/get" in url or "api/v4/pdp/get_pc" in url:
            try:
                body = await response.json()
                self._intercepted_data["product"] = body
            except Exception:
                pass

        await route.fulfill(response=response)

    async def scrape_async(self, url: str) -> ProductData:
        browser = await self._get_browser()
        context = await browser.new_context(
            user_agent=config.USER_AGENTS[1],
            viewport={"width": 1440, "height": 900},
            locale="id-ID",
            timezone_id="Asia/Jakarta",
            extra_http_headers={
                "Accept": "application/json, text/plain, */*",
                "Referer": "https://shopee.co.id/",
            }
        )

        await context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
        """)

        page = await context.new_page()
        self._intercepted_data = {}

        result = ProductData(url=url, name="", marketplace=self.marketplace_name, price=0)

        try:
            # Enable API interception
            await page.route("**api/v4/**", self._intercept_api)

            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(3000)

            # Try to parse intercepted API data first (cleaner)
            if "product" in self._intercepted_data:
                result = self._parse_api_data(url, self._intercepted_data["product"])
            else:
                # Fallback: DOM parsing
                result = await self._parse_dom(page, url)

            logger.success(f"[Shopee] Scraped: {result.name[:60]} — Rp{result.price:,.0f}")

        except Exception as e:
            result.error = str(e)
            logger.error(f"[Shopee] Error scraping {url}: {e}")
        finally:
            await page.close()
            await context.close()

        return result

    def _parse_api_data(self, url: str, data: dict) -> ProductData:
        """Parse Shopee API response into ProductData."""
        item = data.get("data", {}).get("item", data.get("item", {}))

        price_raw = item.get("price", 0)
        price = price_raw / 100000 if price_raw > 100000 else price_raw

        orig_price_raw = item.get("price_before_discount", 0) or item.get("raw_discount", 0)
        orig_price = orig_price_raw / 100000 if orig_price_raw > 100000 else orig_price_raw

        return ProductData(
            url=url,
            marketplace=self.marketplace_name,
            name=item.get("name", ""),
            price=price,
            original_price=orig_price if orig_price > price else None,
            discount_percentage=item.get("discount", 0) or 0,
            stock=item.get("stock", None),
            rating=item.get("item_rating", {}).get("rating_star", None),
            review_count=item.get("item_rating", {}).get("rating_count", [0])[0] if isinstance(
                item.get("item_rating", {}).get("rating_count"), list) else item.get("item_rating", {}).get("rating_count"),
            sold_count=item.get("historical_sold", None) or item.get("sold", None),
            seller_name=item.get("shop_name", None),
            seller_location=item.get("shop_location", None),
            image_url=f"https://cf.shopee.co.id/file/{item['image']}" if item.get("image") else None,
            brand=item.get("brand", None),
            product_id_external=str(item.get("itemid", "")),
        )

    async def _parse_dom(self, page: Page, url: str) -> ProductData:
        """DOM fallback parser."""
        result = ProductData(url=url, name="", marketplace=self.marketplace_name, price=0)

        name_el = await page.query_selector(".product-briefing .qaNIZv")
        if name_el:
            result.name = await name_el.inner_text()

        price_el = await page.query_selector(".product-briefing .pqTWkA")
        if price_el:
            price_text = await price_el.inner_text()
            result.price = self._parse_idr(price_text)

        rating_el = await page.query_selector(".product-rating-overview__label")
        if rating_el:
            result.rating = self._safe_float(await rating_el.inner_text())

        return result

    async def search_async(self, keyword: str, max_results: int = 20) -> list[ProductData]:
        """Use Shopee's API directly for search — much faster than scraping."""
        import httpx

        results = []
        params = {
            "by": "relevancy",
            "keyword": keyword,
            "limit": min(max_results, 50),
            "newest": 0,
            "order": "desc",
            "page_type": "search",
            "scenario": "PAGE_GLOBAL_SEARCH",
            "version": 2,
        }

        headers = {
            "User-Agent": config.USER_AGENTS[0],
            "Referer": f"https://shopee.co.id/search?keyword={keyword}",
            "X-API-SOURCE": "pc",
        }

        async with httpx.AsyncClient() as client:
            try:
                resp = await client.get(self.SEARCH_API, params=params, headers=headers, timeout=15)
                data = resp.json()

                items = data.get("items", [])
                for item_data in items[:max_results]:
                    item = item_data.get("item_basic", {})
                    if not item:
                        continue

                    price_raw = item.get("price", 0)
                    price = price_raw / 100000 if price_raw > 100000 else price_raw

                    shop_id = item.get("shopid", "")
                    item_id = item.get("itemid", "")
                    product_url = f"https://shopee.co.id/product/{shop_id}/{item_id}"

                    pd = ProductData(
                        url=product_url,
                        marketplace=self.marketplace_name,
                        name=item.get("name", ""),
                        price=price,
                        rating=item.get("item_rating", {}).get("rating_star"),
                        review_count=item.get("item_rating", {}).get("rcount_with_context"),
                        sold_count=item.get("sold"),
                        seller_name=item.get("shop_name"),
                        seller_location=item.get("shop_location"),
                        image_url=f"https://cf.shopee.co.id/file/{item.get('image', '')}" if item.get("image") else None,
                        product_id_external=str(item_id),
                    )
                    if pd.is_valid:
                        results.append(pd)

            except Exception as e:
                logger.error(f"[Shopee] Search API error: {e}")

        return results

    def scrape(self, url: str) -> ProductData:
        return asyncio.run(self.scrape_async(url))

    def search(self, keyword: str, max_results: int = 20) -> list[ProductData]:
        return asyncio.run(self.search_async(keyword, max_results))

    def _parse_idr(self, text: str) -> float:
        cleaned = re.sub(r'[Rp\s\.]', '', text).replace(',', '.')
        try:
            return float(cleaned)
        except ValueError:
            return 0.0

    async def close(self):
        if self._browser:
            await self._browser.close()
