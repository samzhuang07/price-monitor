"""
Newegg.com 爬虫 - 抓取海外现货价格
URL: https://www.newegg.com
"""

from __future__ import annotations

import logging
import re
from typing import Optional
from urllib.parse import quote_plus

from bs4 import BeautifulSoup

from price_monitor.scraper.sync.base import SyncBaseScraper

logger = logging.getLogger(__name__)


def _parse_usd(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", ""))
    try:
        return float(cleaned)
    except ValueError:
        return None


class NeweggScraper(SyncBaseScraper):
    """Newegg美国新蛋爬虫"""

    platform_name = "newegg"
    base_url = "https://www.newegg.com"

    def search(self, model: str) -> list[dict]:
        """搜索Newegg"""
        query = quote_plus(model)
        url = f"{self.base_url}/p/pl?d={query}"

        resp = self.safe_get(url, headers={
            "Accept-Language": "en-US,en;q=0.9",
        })
        if not resp:
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        results = []

        items = (
            soup.select(".item-cell")
            or soup.select('[class*="item-container"]')
            or soup.select('[class*="product-item"]')
        )

        for item in items[:5]:
            result = self._parse_item(item, model)
            if result and result.get("price", 0) > 0:
                results.append(result)

        logger.info("Newegg: '%s' 找到 %d 条结果", model, len(results))
        return results

    def _parse_item(self, item, model: str) -> Optional[dict]:
        # 标题
        title_el = (
            item.select_one(".item-title")
            or item.select_one('[class*="title"]')
            or item.select_one("a[title]")
        )
        title = (title_el.get("title") or title_el.get_text(strip=True)) if title_el else model

        # 价格
        price_el = (
            item.select_one(".price-current")
            or item.select_one('[class*="price-current"]')
            or item.select_one('[class*="price"]')
        )
        price = _parse_usd(price_el.get_text(strip=True)) if price_el else None

        if not price or price <= 0:
            return None

        # 链接
        link_el = item.select_one("a[href]")
        url = ""
        if link_el:
            href = link_el.get("href", "")
            url = href if href.startswith("http") else f"{self.base_url}{href}"

        # 库存状态
        stock = "unknown"
        stock_el = (
            item.select_one(".item-promo")
            or item.select_one('[class*="promo"]')
            or item.select_one('[class*="stock"]')
        )
        if stock_el:
            stock_text = stock_el.get_text(strip=True).lower()
            if any(w in stock_text for w in ("in stock", "add to cart")):
                stock = "in_stock"
            elif any(w in stock_text for w in ("out of stock", "sold out")):
                stock = "out_of_stock"
            elif "pre" in stock_text:
                stock = "pre_order"

        # 配送
        shipping_el = item.select_one('[class*="shipping"]')
        delivery = shipping_el.get_text(strip=True) if shipping_el else "Standard Shipping"

        return {
            "platform": self.platform_name,
            "price": price,
            "currency": "USD",
            "stock_status": stock,
            "url": url,
            "raw_title": title,
            "moq": 1,
            "delivery_time": delivery,
        }
