"""Alibaba.com scraper – Playwright primary (heavy JS rendering)."""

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

BASE_URL = "https://www.alibaba.com"


def _parse_price(text: str) -> Optional[float]:
    """Parse price like '$1,299.99', 'US $100.00 - 200.00', or '¥8,500.00'."""
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", "").replace("US$", "").replace("US $", ""))
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_stock(text: str) -> str:
    t = text.lower().strip()
    if any(w in t for w in ("in stock", "ready to ship", "available", "有货")):
        return "in_stock"
    if any(w in t for w in ("out of stock", "sold out", "缺货")):
        return "out_of_stock"
    return "unknown"


@register_scraper
class AlibabaScraper(BaseScraper):
    """Scrapes Alibaba.com (阿里巴巴国际站) for wholesale component prices."""

    platform_name = "alibaba"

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
            url = f"{BASE_URL}/trade/search?searchText={query}&indexArea=product_en"

            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(3000)  # Allow search results to load

            results = []

            # Alibaba search result cards
            items = await page.query_selector_all('[class*="search-card"]')
            if not items:
                items = await page.query_selector_all('[class*="product-item"]')
            if not items:
                items = await page.query_selector_all('.organic-list-offer-inner')

            for item in items[:5]:
                result = await self._parse_item(page, item, model)
                if result and result.price > 0:
                    results.append(result)

            return results
        finally:
            await page.close()

    async def _parse_item(self, page, item, model: str) -> Optional[PriceResult]:
        # Title
        title_el = await item.query_selector('[class*="title"]')
        title = (await title_el.inner_text()).strip() if title_el else ""

        # Price
        price = None
        price_el = await item.query_selector('[class*="price"]')
        if price_el:
            price_text = (await price_el.inner_text()).strip()
            # Alibaba often shows range "US $100.00 - 200.00" — take the lower bound
            if " - " in price_text:
                price_text = price_text.split(" - ")[0]
            price = _parse_price(price_text)

        if not price or price <= 0:
            return None

        # Link
        link_el = await item.query_selector('a[href]')
        url = ""
        if link_el:
            href = await link_el.get_attribute("href")
            if href:
                url = href if href.startswith("http") else f"{BASE_URL}{href}"

        # Min order / supply ability as proxy for stock
        moq_el = await item.query_selector('[class*="moq"]')
        shipping = None
        if moq_el:
            shipping = (await moq_el.inner_text()).strip()

        # Alibaba usually shows items that are available for order
        stock = "in_stock"

        return PriceResult(
            product_id=0,
            platform=self.platform_name,
            price=price,
            currency="USD",
            stock_status=stock,
            shipping_info=shipping,
            url=url,
            raw_title=title,
        )

    async def close(self) -> None:
        if self._pw:
            await self._pw.close()
            self._pw = None
