import asyncio
import json
import re
from typing import Optional

from loguru import logger
from playwright.async_api import async_playwright, Page, Browser

from scrapers.base import BaseScraper, ProductData
from config.settings import config


class TokopediaScraper(BaseScraper):
    """
    Tokopedia scraper using Playwright.
    Tokopedia is heavily JS-rendered — Playwright is required.
    Uses stealth mode to bypass basic bot detection.
    """

    marketplace_name = "tokopedia"
    BASE_URL = "https://www.tokopedia.com"
    SEARCH_URL = "https://www.tokopedia.com/search?st=product&q={keyword}&page={page}"

    def __init__(self):
        super().__init__()
        self._browser: Optional[Browser] = None

    async def _get_browser(self) -> Browser:
        if self._browser is None or not self._browser.is_connected():
            playwright = await async_playwright().start()
            self._browser = await playwright.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-blink-features=AutomationControlled",
                    "--disable-dev-shm-usage",
	            "--disable-http2",
                ]
            )
        return self._browser

    async def _get_page(self) -> Page:
        browser = await self._get_browser()
        context = await browser.new_context(
            user_agent=config.USER_AGENTS[0],
            viewport={"width": 1366, "height": 768},
            locale="id-ID",
            timezone_id="Asia/Jakarta",
        )
        # Stealth: hide webdriver flag
        await context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
        """)
        return await context.new_page()

    async def scrape_async(self, url: str) -> ProductData:
        page = await self._get_page()
        result = ProductData(url=url, name="", marketplace=self.marketplace_name, price=0)

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(2000)

            # Wait for price element
            await page.wait_for_selector('[data-testid="pdp_comp-price"]', timeout=10000)

            # Extract product name
            name_el = await page.query_selector('[data-testid="lblPDPDetailProductName"]')
            if name_el:
                result.name = await name_el.inner_text()

            # Extract current price
            price_el = await page.query_selector('[data-testid="pdp_comp-price"] .price')
            if price_el:
                price_text = await price_el.inner_text()
                result.price = self._parse_idr(price_text)

            # Extract original price (if on sale)
            orig_el = await page.query_selector('[data-testid="pdp_comp-price"] .original-price')
            if orig_el:
                orig_text = await orig_el.inner_text()
                result.original_price = self._parse_idr(orig_text)

            # Discount percentage
            disc_el = await page.query_selector('[data-testid="pdp_comp-price"] .discount')
            if disc_el:
                disc_text = await disc_el.inner_text()
                result.discount_percentage = self._safe_float(
                    re.sub(r'[^0-9.]', '', disc_text)
                ) or 0

            # Rating
            rating_el = await page.query_selector('[data-testid="lblPDPDetailProductRatingNumber"]')
            if rating_el:
                result.rating = self._safe_float(await rating_el.inner_text())

            # Review count
            review_el = await page.query_selector('[data-testid="lblPDPDetailProductRatingCounter"]')
            if review_el:
                result.review_count = self._safe_int(await review_el.inner_text())

            # Sold count
            sold_el = await page.query_selector('[data-testid="lblPDPDetailProductSoldCounter"]')
            if sold_el:
                result.sold_count = self._safe_int(await sold_el.inner_text())

            # Seller info
            seller_el = await page.query_selector('[data-testid="pdp_link_shop_name"]')
            if seller_el:
                result.seller_name = await seller_el.inner_text()

            seller_loc_el = await page.query_selector('[data-testid="shopLocation"]')
            if seller_loc_el:
                result.seller_location = await seller_loc_el.inner_text()

            # Image
            img_el = await page.query_selector('[data-testid="PDPImageMain"] img')
            if img_el:
                result.image_url = await img_el.get_attribute("src")

            # Extract product ID from URL
            match = re.search(r'/(\d+)$', url)
            if match:
                result.product_id_external = match.group(1)

            logger.success(f"[Tokopedia] Scraped: {result.name[:60]} — Rp{result.price:,.0f}")

        except Exception as e:
            result.error = str(e)
            logger.error(f"[Tokopedia] Error scraping {url}: {e}")
        finally:
            await page.close()

        return result

    async def search_async(self, keyword: str, max_results: int = 20) -> list[ProductData]:
        results = []
        page_num = 1
        page = await self._get_page()

        try:
            while len(results) < max_results:
                url = self.SEARCH_URL.format(keyword=keyword.replace(" ", "+"), page=page_num)
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(3000)

                # Get product cards
                cards = await page.query_selector_all('[data-testid="master-product-card"]')
                if not cards:
                    break

                for card in cards:
                    if len(results) >= max_results:
                        break
                    try:
                        link = await card.query_selector('a')
                        product_url = await link.get_attribute('href') if link else None
                        if product_url:
                            # Scrape individual product page
                            product_data = await self.scrape_async(product_url)
                            if product_data.is_valid:
                                results.append(product_data)
                    except Exception as e:
                        logger.warning(f"[Tokopedia] Card parse error: {e}")

                page_num += 1
                if page_num > 5:  # Max 5 pages
                    break

        finally:
            await page.close()

        return results

    def scrape(self, url: str) -> ProductData:
        return asyncio.run(self.scrape_async(url))

    def search(self, keyword: str, max_results: int = 20) -> list[ProductData]:
        return asyncio.run(self.search_async(keyword, max_results))

    def _parse_idr(self, text: str) -> float:
        """Parse Indonesian Rupiah format: Rp1.500.000 -> 1500000.0"""
        cleaned = re.sub(r'[Rp\s]', '', text).replace('.', '').replace(',', '.')
        try:
            return float(cleaned)
        except ValueError:
            return 0.0

    async def close(self):
        if self._browser:
            await self._browser.close()
