"""
阿里巴巴国际站爬虫 - 抓取最低报价、MOQ、交期
URL: https://www.alibaba.com
"""

from __future__ import annotations

import logging
import re
from typing import Optional
from urllib.parse import quote_plus

from bs4 import BeautifulSoup

from price_monitor.scraper.sync.base import SyncBaseScraper

logger = logging.getLogger(__name__)


def _parse_price(text: str) -> Optional[float]:
    """解析美元价格，如 '$1,299.99' 或 'US $100.00 - 200.00'"""
    if not text:
        return None
    # 去掉前缀和分隔符
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", "").replace("US$", "").replace("US $", ""))
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_moq(text: str) -> Optional[int]:
    """解析最小起订量"""
    if not text:
        return None
    nums = re.findall(r"(\d+)", text.replace(",", ""))
    return int(nums[0]) if nums else None


class AlibabaScraper(SyncBaseScraper):
    """阿里巴巴国际站爬虫 - 优先抓取"""

    platform_name = "alibaba"
    base_url = "https://www.alibaba.com"

    def search(self, model: str) -> list[dict]:
        """搜索Alibaba.com上的产品价格"""
        query = quote_plus(model)
        url = f"{self.base_url}/trade/search?searchText={query}&indexArea=product_en"

        resp = self.safe_get(url, headers={
            "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8",
        })
        if not resp:
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        results = []

        # 多种可能的选择器
        items = (
            soup.select('[class*="search-card"]')
            or soup.select('[class*="product-item"]')
            or soup.select('.organic-list-offer-inner')
            or soup.select('[class*="offer"]')
        )

        for item in items[:5]:
            result = self._parse_item(item, model)
            if result and result.get("price", 0) > 0:
                results.append(result)

        logger.info("Alibaba: '%s' 找到 %d 条结果", model, len(results))
        return results

    def _parse_item(self, item, model: str) -> Optional[dict]:
        # 标题
        title_el = (
            item.select_one('[class*="title"]')
            or item.select_one('h2 a')
            or item.select_one('[class*="name"]')
        )
        title = title_el.get_text(strip=True) if title_el else model

        # 价格 - 阿里通常显示范围，取最低价
        price = None
        price_el = item.select_one('[class*="price"]') or item.select_one('[class*="Price"]')
        if price_el:
            price_text = price_el.get_text(strip=True)
            if " - " in price_text:
                price_text = price_text.split(" - ")[0]
            price = _parse_price(price_text)

        if not price or price <= 0:
            return None

        # 链接
        link_el = item.select_one("a[href]")
        url = ""
        if link_el:
            href = link_el.get("href", "")
            if href and not href.startswith("http"):
                href = self.base_url + href if href.startswith("/") else href
            url = href

        # MOQ
        moq = None
        moq_el = item.select_one('[class*="moq"]') or item.select_one('[class*="min-order"]')
        if moq_el:
            moq = _parse_moq(moq_el.get_text(strip=True))

        # 交期/发货时间
        delivery = None
        del_el = item.select_one('[class*="delivery"]') or item.select_one('[class*="ship"]')
        if del_el:
            delivery = del_el.get_text(strip=True)

        return {
            "platform": self.platform_name,
            "price": price,
            "currency": "USD",
            "stock_status": "in_stock",  # Alibaba 默认有货
            "url": url,
            "raw_title": title,
            "moq": moq or 1,
            "delivery_time": delivery or "待确认",
        }
