"""
华强北电子网爬虫 - 抓取现货价格、库存数量
URL: https://www.hqew.com
"""

from __future__ import annotations

import logging
import re
from typing import Optional
from urllib.parse import quote_plus

from bs4 import BeautifulSoup

from price_monitor.scraper.sync.base import SyncBaseScraper

logger = logging.getLogger(__name__)


def _parse_cny(text: str) -> Optional[float]:
    """解析人民币价格"""
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", "").replace("¥", "").replace("元", ""))
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_stock_qty(text: str) -> Optional[int]:
    """解析库存数量"""
    if not text:
        return None
    nums = re.findall(r"(\d+)", text.replace(",", ""))
    return int(nums[0]) if nums else None


class HQBScraper(SyncBaseScraper):
    """华强北电子网爬虫"""

    platform_name = "hqb"
    base_url = "https://www.hqew.com"

    def search(self, model: str) -> list[dict]:
        """搜索华强北电子网"""
        query = quote_plus(model)
        url = f"{self.base_url}/search?q={query}&type=product"

        resp = self.safe_get(url, headers={
            "Accept-Language": "zh-CN,zh;q=0.9",
        })
        if not resp:
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        results = []

        # 产品列表容器
        items = (
            soup.select(".product-item")
            or soup.select('[class*="product-list"] li')
            or soup.select('[class*="search-result"]')
            or soup.select('[class*="goods-item"]')
        )

        for item in items[:5]:
            result = self._parse_item(item, model)
            if result and result.get("price", 0) > 0:
                results.append(result)

        logger.info("HQB: '%s' 找到 %d 条结果", model, len(results))
        return results

    def _parse_item(self, item, model: str) -> Optional[dict]:
        # 标题
        title_el = (
            item.select_one(".product-title a")
            or item.select_one('[class*="title"] a')
            or item.select_one("a[title]")
        )
        title = (title_el.get("title") or title_el.get_text(strip=True)) if title_el else model

        # 价格
        price_el = (
            item.select_one(".price")
            or item.select_one('[class*="price"]')
            or item.select_one(".product-price")
        )
        price = _parse_cny(price_el.get_text(strip=True)) if price_el else None

        if not price or price <= 0:
            return None

        # 链接
        link_el = item.select_one("a[href]")
        url = ""
        if link_el:
            href = link_el.get("href", "")
            url = href if href.startswith("http") else f"{self.base_url}{href}"

        # 库存
        stock_qty = None
        stock_el = (
            item.select_one(".stock")
            or item.select_one('[class*="inventory"]')
            or item.select_one('[class*="quantity"]')
        )
        stock_text = ""
        if stock_el:
            stock_text = stock_el.get_text(strip=True)
            stock_qty = _parse_stock_qty(stock_text)

        stock_status = "unknown"
        if stock_qty and stock_qty > 0:
            stock_status = "in_stock"
        elif "缺货" in stock_text or "无货" in stock_text:
            stock_status = "out_of_stock"
        elif "现货" in stock_text or "库存" in stock_text:
            stock_status = "in_stock"

        # 发货信息
        delivery = None
        del_el = item.select_one('[class*="delivery"]') or item.select_one('[class*="ship"]')
        if del_el:
            delivery = del_el.get_text(strip=True)

        return {
            "platform": self.platform_name,
            "price": price,
            "currency": "CNY",
            "stock_status": stock_status,
            "url": url,
            "raw_title": title,
            "moq": 1,
            "delivery_time": delivery or "现货24小时内",
            "stock_quantity": stock_qty,
        }
