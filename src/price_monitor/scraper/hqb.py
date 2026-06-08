"""HQB.net (华强北电子网) scraper – httpx + BeautifulSoup."""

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

logger = logging.getLogger(__name__)

BASE_URL = "https://www.hqew.com"
SEARCH_URL = "https://www.hqew.com/search"


def _parse_cny_price(text: str) -> Optional[float]:
    """Extract numeric price from Chinese price text like '¥1,299.99' or '1299.99元'."""
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", "").replace("¥", "").replace("元", ""))
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_stock(text: str) -> str:
    t = text.lower().strip()
    if any(w in t for w in ("现货", "有货", "in stock", "库存")):
        return "in_stock"
    if any(w in t for w in ("缺货", "无货", "out of stock", "暂无")):
        return "out_of_stock"
    return "unknown"


@register_scraper
class HQBScraper(BaseScraper):
    """Scrapes HQB.net (华强北电子网) for component prices."""

    platform_name = "hqb"

    async def search(self, model: str) -> list[PriceResult]:
        query = quote_plus(model)
        url = f"{SEARCH_URL}?q={query}&type=product"

        resp = await self.client.get(
            url,
            headers={
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            },
        )
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "lxml")
        results = []

        # Try multiple selectors to handle layout changes
        items = (
            soup.select(".product-item")
            or soup.select('[class*="product"]')
            or soup.select(".search-result-item")
            or soup.select('[class*="search-result"]')
        )

        for item in items[:5]:
            result = self._parse_item(item, model)
            if result and result.price > 0:
                results.append(result)

        return results

    def _parse_item(self, item, model: str) -> Optional[PriceResult]:
        title_el = (
            item.select_one(".product-title a")
            or item.select_one('[class*="title"] a')
            or item.select_one("a[title]")
        )
        title = (
            title_el.get("title") or title_el.get_text(strip=True)
            if title_el else ""
        )

        price_el = (
            item.select_one(".price")
            or item.select_one('[class*="price"]')
            or item.select_one(".product-price")
        )
        price_text = price_el.get_text(strip=True) if price_el else ""
        price = _parse_cny_price(price_text)

        if not price or price <= 0:
            return None

        link_el = item.select_one("a[href]")
        url = ""
        if link_el:
            href = link_el["href"]
            url = href if href.startswith("http") else f"{BASE_URL}{href}"

        stock_el = (
            item.select_one(".stock")
            or item.select_one('[class*="stock"]')
            or item.select_one('[class*="inventory"]')
        )
        stock_text = stock_el.get_text(strip=True) if stock_el else "现货"
        stock = _parse_stock(stock_text)

        shipping_el = item.select_one('[class*="delivery"]')
        shipping = shipping_el.get_text(strip=True) if shipping_el else None

        return PriceResult(
            product_id=0,
            platform=self.platform_name,
            price=price,
            currency="CNY",
            stock_status=stock,
            shipping_info=shipping,
            url=url,
            raw_title=title,
        )
