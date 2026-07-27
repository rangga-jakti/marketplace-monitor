"""
Selenium-based scraper — included as an alternative driver.

Use when:
  - Client environment has Selenium already set up
  - Need to record/replay browser interactions (Selenium IDE)
  - Specific sites block Playwright's fingerprint

Default scrapers use Playwright (faster, async, lighter).
Swap in SeleniumDriver by passing driver="selenium" to get_scraper().
"""
import random
import time
from typing import Optional

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from webdriver_manager.chrome import ChromeDriverManager
from loguru import logger

from scrapers.base import BaseScraper, ProductData
from config.settings import config


def _build_driver(headless: bool = True) -> webdriver.Chrome:
    """Build a stealth Chrome driver with anti-detection options."""
    opts = Options()
    if headless:
        opts.add_argument("--headless=new")

    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_argument(f"--user-agent={random.choice(config.USER_AGENTS)}")
    opts.add_argument("--window-size=1366,768")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--lang=id-ID")

    # Hide webdriver flag
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)

    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=opts)

    # Execute CDP command to hide webdriver property
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"}
    )
    return driver


class SeleniumTokopediaScraper(BaseScraper):
    """
    Tokopedia scraper using Selenium — use as alternative to Playwright.
    Identical output format (ProductData), drop-in compatible.
    """
    marketplace_name = "tokopedia"

    def __init__(self, headless: bool = True):
        super().__init__()
        self.headless = headless
        self._driver: Optional[webdriver.Chrome] = None

    def _get_driver(self) -> webdriver.Chrome:
        if self._driver is None:
            self._driver = _build_driver(self.headless)
        return self._driver

    def scrape(self, url: str) -> ProductData:
        driver = self._get_driver()
        result = ProductData(url=url, name="", marketplace=self.marketplace_name, price=0)
        wait = WebDriverWait(driver, 15)

        try:
            driver.get(url)
            time.sleep(random.uniform(2, 4))

            # Product name
            try:
                name_el = wait.until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, '[data-testid="lblPDPDetailProductName"]'))
                )
                result.name = name_el.text.strip()
            except TimeoutException:
                logger.warning("[Selenium/Tokopedia] Name element not found")

            # Price
            try:
                price_el = driver.find_element(By.CSS_SELECTOR, '[data-testid="pdp_comp-price"] .price')
                result.price = self._parse_idr(price_el.text)
            except NoSuchElementException:
                pass

            # Rating
            try:
                rating_el = driver.find_element(By.CSS_SELECTOR, '[data-testid="lblPDPDetailProductRatingNumber"]')
                result.rating = self._safe_float(rating_el.text)
            except NoSuchElementException:
                pass

            # Seller
            try:
                seller_el = driver.find_element(By.CSS_SELECTOR, '[data-testid="pdp_link_shop_name"]')
                result.seller_name = seller_el.text.strip()
            except NoSuchElementException:
                pass

            # Image
            try:
                img_el = driver.find_element(By.CSS_SELECTOR, '[data-testid="PDPImageMain"] img')
                result.image_url = img_el.get_attribute("src")
            except NoSuchElementException:
                pass

            logger.success(f"[Selenium/Tokopedia] Scraped: {result.name[:50]}")

        except Exception as e:
            result.error = str(e)
            logger.error(f"[Selenium/Tokopedia] Error: {e}")

        return result

    def search(self, keyword: str, max_results: int = 20) -> list[ProductData]:
        """Basic search — delegates to existing Tokopedia search logic."""
        from scrapers.tokopedia import TokopediaScraper
        playwright_scraper = TokopediaScraper()
        return playwright_scraper.search(keyword, max_results)

    def _parse_idr(self, text: str) -> float:
        import re
        cleaned = re.sub(r'[Rp\s]', '', text).replace('.', '').replace(',', '.')
        try:
            return float(cleaned)
        except ValueError:
            return 0.0

    def quit(self):
        if self._driver:
            self._driver.quit()
            self._driver = None

    def __del__(self):
        self.quit()
