"""Amazon.com scraper – Playwright primary, httpx fallback."""

from __future__ import annotations

import logging
import re
from typing import Optional
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from price_monitor.config import Settings
from price_monitor.models import PriceResult
from price_monitor.scraper.base import BaseScraper
from price_monitor.scraper import register_scraper
from price_monitor.scraper.utils import PlaywrightManager

logger = logging.getLogger(__name__)

BASE_URL = "https://www.amazon.com"


def _parse_price(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", ""))
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_stock(text: str) -> str:
    t = text.lower().strip()
    if any(w in t for w in ("in stock", "add to cart", "buy now")):
        return "in_stock"
    if any(w in t for w in ("out of stock", "currently unavailable", "sold out")):
        return "out_of_stock"
    if "pre-order" in t or "preorder" in t:
        return "pre_order"
    if "only" in t and "left" in t:
        return "limited"
    return "unknown"


@register_scraper
class AmazonScraper(BaseScraper):
    """Scrapes Amazon.com with Playwright (anti-bot) primary, httpx fallback."""

    platform_name = "amazon"

    def __init__(self, config: Settings, http_client: httpx.AsyncClient):
        super().__init__(config, http_client)
        self._pw: Optional[PlaywrightManager] = None

    async def _get_pw(self) -> PlaywrightManager:
        if self._pw is None:
            self._pw = PlaywrightManager(headless=self.config.scraper.headless)
        return self._pw

    async def search(self, model: str) -> list[PriceResult]:
        # Try Playwright first (primary for Amazon)
        if self.config.scraper.playwright_fallback:
            try:
                return await self._search_playwright(model)
            except Exception as exc:
                logger.warning("Amazon Playwright search failed: %s. Falling back to httpx.", exc)

        return await self._search_httpx(model)

    async def _search_playwright(self, model: str) -> list[PriceResult]:
        pw = await self._get_pw()
        page = await pw.get_page()
        try:
            query = quote_plus(model)
            url = f"{BASE_URL}/s?k={query}"
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(2000)  # Let dynamic content render

            results = []
            items = await page.query_selector_all('[data-component-type="s-search-result"]')
            if not items:
                items = await page.query_selector_all('.s-result-item[data-asin]')

            for item in items[:5]:
                result = await self._parse_playwright_item(item, model)
                if result and result.price > 0:
                    results.append(result)

            return results
        finally:
            await page.close()

    async def _parse_playwright_item(self, item, model: str) -> Optional[PriceResult]:
        title_el = await item.query_selector("h2 a span")
        if not title_el:
            title_el = await item.query_selector('[class*="title"]')
        title = await title_el.inner_text() if title_el else ""
        title = title.strip()

        # Price: try whole price first, then fractional
        price_whole = await item.query_selector(".a-price-whole")
        price_fraction = await item.query_selector(".a-price-fraction")
        price = None
        if price_whole:
            whole_text = (await price_whole.inner_text()).strip()
            frac_text = (await price_fraction.inner_text()).strip() if price_fraction else "00"
            price = _parse_price(f"{whole_text}.{frac_text}")

        if not price:
            price_el = await item.query_selector('[class*="price"]')
            if price_el:
                price = _parse_price(await price_el.inner_text())

        if not price or price <= 0:
            return None

        link_el = await item.query_selector("h2 a")
        url = ""
        if link_el:
            href = await link_el.get_attribute("href")
            if href:
                url = href if href.startswith("http") else f"{BASE_URL}{href}"

        # Stock status from availability element
        stock = "unknown"
        availability = await item.query_selector('[class*="availability"]')
        if availability:
            stock = _parse_stock(await availability.inner_text())

        return PriceResult(
            product_id=0,
            platform=self.platform_name,
            price=price,
            currency="USD",
            stock_status=stock,
            url=url,
            raw_title=title,
        )

    async def _search_httpx(self, model: str) -> list[PriceResult]:
        query = quote_plus(model)
        url = f"{BASE_URL}/s?k={query}"

        resp = await self.client.get(
            url,
            headers={
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "lxml")
        results = []

        items = soup.select('[data-component-type="s-search-result"]')
        if not items:
            items = soup.select('.s-result-item[data-asin]')

        for item in items[:5]:
            result = self._parse_httpx_item(item, model)
            if result and result.price > 0:
                results.append(result)

        return results

    def _parse_httpx_item(self, item, model: str) -> Optional[PriceResult]:
        title_el = item.select_one("h2 a span") or item.select_one('[class*="title"]')
        title = title_el.get_text(strip=True) if title_el else ""

        whole = item.select_one(".a-price-whole")
        fraction = item.select_one(".a-price-fraction")
        price = None
        if whole:
            whole_text = whole.get_text(strip=True)
            frac_text = fraction.get_text(strip=True) if fraction else "00"
            price = _parse_price(f"{whole_text}.{frac_text}")

        if not price:
            price_el = item.select_one('[class*="price"]')
            if price_el:
                price = _parse_price(price_el.get_text(strip=True))

        if not price or price <= 0:
            return None

        link_el = item.select_one("h2 a")
        url = ""
        if link_el:
            href = link_el.get("href", "")
            url = href if href.startswith("http") else f"{BASE_URL}{href}"

        availability = item.select_one('[class*="availability"]')
        stock = _parse_stock(availability.get_text(strip=True)) if availability else "unknown"

        return PriceResult(
            product_id=0,
            platform=self.platform_name,
            price=price,
            currency="USD",
            stock_status=stock,
            url=url,
            raw_title=title,
        )

    async def close(self) -> None:
        if self._pw:
            await self._pw.close()
            self._pw = None
