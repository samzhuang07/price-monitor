"""Newegg.com scraper – httpx + BeautifulSoup."""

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

BASE_URL = "https://www.newegg.com"


def _parse_price(text: str) -> Optional[float]:
    """Extract numeric price from text like '$1,299.99' or '$1299.99'."""
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", ""))
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_stock(text: str) -> str:
    """Determine stock status from Newegg availability text."""
    t = text.lower().strip()
    if any(w in t for w in ("in stock", "add to cart", "buy now")):
        return "in_stock"
    if any(w in t for w in ("out of stock", "sold out", "not available")):
        return "out_of_stock"
    if "pre" in t or "backorder" in t:
        return "pre_order"
    return "unknown"


@register_scraper
class NeweggScraper(BaseScraper):
    """Scrapes Newegg.com for product prices."""

    platform_name = "newegg"

    async def search(self, model: str) -> list[PriceResult]:
        query = quote_plus(model)
        url = f"{BASE_URL}/p/pl?d={query}"

        resp = await self.client.get(url)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "lxml")

        items = soup.select(".item-cell")
        if not items:
            items = soup.select('[class*="item-container"]')

        results = []
        for item in items[:3]:  # Top 3 matches
            result = self._parse_item(item, model)
            if result and result.price > 0:
                results.append(result)

        return results

    def _parse_item(self, item, model: str) -> Optional[PriceResult]:
        title_el = (
            item.select_one(".item-title")
            or item.select_one('[class*="item-title"]')
            or item.select_one("a[title]")
        )
        title = title_el.get("title") or title_el.get_text(strip=True) if title_el else ""

        price_el = (
            item.select_one(".price-current")
            or item.select_one('[class*="price-current"]')
            or item.select_one('[class*="price"]')
        )
        price_text = price_el.get_text(strip=True) if price_el else ""
        price = _parse_price(price_text)

        if not price or price <= 0:
            return None

        link_el = item.select_one("a[href]")
        url = ""
        if link_el:
            href = link_el["href"]
            url = href if href.startswith("http") else f"{BASE_URL}{href}"

        stock_el = (
            item.select_one(".item-promo")
            or item.select_one('[class*="promo"]')
            or item.select_one('[class*="stock"]')
        )
        stock_text = stock_el.get_text(strip=True) if stock_el else "In Stock"
        stock = _parse_stock(stock_text)

        shipping_el = item.select_one('[class*="shipping"]')
        shipping = shipping_el.get_text(strip=True) if shipping_el else None

        return PriceResult(
            product_id=0,  # caller sets this
            platform=self.platform_name,
            price=price,
            currency="USD",
            stock_status=stock,
            shipping_info=shipping,
            url=url,
            raw_title=title,
        )
