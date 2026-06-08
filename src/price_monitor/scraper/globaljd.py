"""JD.com International (京东国际) scraper – Playwright primary."""

from __future__ import annotations

import logging
import re
from typing import Optional
from urllib.parse import quote_plus

import httpx

from price_monitor.config import Settings
from price_monitor.models import PriceResult
from price_monitor.scraper.base import BaseScraper
from price_monitor.scraper import register_scraper
from price_monitor.scraper.utils import PlaywrightManager

logger = logging.getLogger(__name__)

BASE_URL = "https://global.jd.com"
SEARCH_URL = "https://search.jd.com"


def _parse_cny_price(text: str) -> Optional[float]:
    """Parse Chinese yuan price like '¥8,299.00' or '8299.00'."""
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", "").replace("¥", "").replace("元", ""))
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_stock(text: str) -> str:
    t = text.lower().strip()
    if any(w in t for w in ("有货", "现货", "in stock", "可配")):
        return "in_stock"
    if any(w in t for w in ("无货", "缺货", "out of stock", "暂不销售")):
        return "out_of_stock"
    if any(w in t for w in ("预定", "pre-order", "在途")):
        return "pre_order"
    return "unknown"


@register_scraper
class GlobalJDScraper(BaseScraper):
    """Scrapes JD.com International (京东国际) for electronics prices."""

    platform_name = "global_jd"

    def __init__(self, config: Settings, http_client: httpx.AsyncClient):
        super().__init__(config, http_client)
        self._pw: Optional[PlaywrightManager] = None

    async def _get_pw(self) -> PlaywrightManager:
        if self._pw is None:
            self._pw = PlaywrightManager(headless=self.config.scraper.headless)
        return self._pw

    async def search(self, model: str) -> list[PriceResult]:
        pw = await self._get_pw()
        page = await pw.get_page()
        try:
            query = quote_plus(model)
            # JD international search
            url = f"{BASE_URL}/search?keyword={query}"

            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(3000)

            # Try global JD first
            results = await self._scrape_page(page, model)

            # Fall back to main JD search if no results
            if not results:
                url_cn = f"{SEARCH_URL}/Search?keyword={query}&enc=utf-8"
                await page.goto(url_cn, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(3000)
                results = await self._scrape_page(page, model)

            return results
        finally:
            await page.close()

    async def _scrape_page(self, page, model: str) -> list[PriceResult]:
        results = []

        items = await page.query_selector_all('.gl-item')
        if not items:
            items = await page.query_selector_all('[class*="goods"]')

        for item in items[:5]:
            result = await self._parse_item(item, model)
            if result and result.price > 0:
                results.append(result)

        return results

    async def _parse_item(self, item, model: str) -> Optional[PriceResult]:
        # Title
        title_el = (
            await item.query_selector('.p-name em')
            or await item.query_selector('[class*="name"]')
            or await item.query_selector('[class*="title"]')
        )
        title = (await title_el.inner_text()).strip() if title_el else ""

        # Price
        price_el = await item.query_selector('.p-price strong')
        if not price_el:
            price_el = await item.query_selector('[class*="price"]')
        price_text = (await price_el.inner_text()).strip() if price_el else ""
        price = _parse_cny_price(price_text)

        if not price or price <= 0:
            return None

        # Link
        link_el = await item.query_selector('a[href]')
        url = ""
        if link_el:
            href = await link_el.get_attribute("href")
            if href:
                if href.startswith("//"):
                    url = f"https:{href}"
                elif href.startswith("http"):
                    url = href
                else:
                    url = f"https://search.jd.com{href}" if href.startswith("/") else href

        # Stock
        stock = "unknown"
        stock_el = await item.query_selector('[class*="stock"]')
        if stock_el:
            stock = _parse_stock(await stock_el.inner_text())

        return PriceResult(
            product_id=0,
            platform=self.platform_name,
            price=price,
            currency="CNY",
            stock_status=stock,
            url=url,
            raw_title=title,
        )

    async def close(self) -> None:
        if self._pw:
            await self._pw.close()
            self._pw = None
