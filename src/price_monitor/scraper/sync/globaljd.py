"""
京东国际爬虫 - 抓取零售价格和库存
URL: https://global.jd.com / https://search.jd.com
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
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", "").replace("¥", "").replace("元", ""))
    try:
        return float(cleaned)
    except ValueError:
        return None


class GlobalJDScraper(SyncBaseScraper):
    """京东国际/京东爬虫"""

    platform_name = "global_jd"
    base_url = "https://search.jd.com"

    def search(self, model: str) -> list[dict]:
        """搜索京东"""
        query = quote_plus(model)
        # 尝试京东国际
        urls = [
            f"https://global.jd.com/search?keyword={query}",
            f"{self.base_url}/Search?keyword={query}&enc=utf-8",
        ]

        results = []
        for url in urls:
            resp = self.safe_get(url, headers={
                "Accept-Language": "zh-CN,zh;q=0.9",
                "Referer": "https://www.jd.com/",
            })
            if not resp:
                continue

            soup = BeautifulSoup(resp.text, "lxml")
            items = (
                soup.select(".gl-item")
                or soup.select('[class*="goods"]')
                or soup.select('[class*="product"]')
            )

            for item in items[:5]:
                result = self._parse_item(item, model)
                if result and result.get("price", 0) > 0:
                    results.append(result)

            if results:
                break

        logger.info("京东: '%s' 找到 %d 条结果", model, len(results))
        return results

    def _parse_item(self, item, model: str) -> Optional[dict]:
        # 标题
        title_el = (
            item.select_one(".p-name em")
            or item.select_one('[class*="name"]')
            or item.select_one('[class*="title"]')
            or item.select_one("a")
        )
        title = title_el.get_text(strip=True) if title_el else model

        # 价格
        price_el = (
            item.select_one(".p-price strong")
            or item.select_one('[class*="price"] strong')
            or item.select_one('[class*="price"]')
        )
        price_text = price_el.get_text(strip=True) if price_el else ""
        price = _parse_cny(price_text)

        if not price or price <= 0:
            return None

        # 链接
        link_el = item.select_one("a[href]")
        url = ""
        if link_el:
            href = link_el.get("href", "")
            if href.startswith("//"):
                url = f"https:{href}"
            elif href.startswith("/"):
                url = f"https://search.jd.com{href}"
            else:
                url = href

        # 库存
        stock = "unknown"
        stock_el = item.select_one('[class*="stock"]') or item.select_one('[class*="btn"]')
        if stock_el:
            stock_text = stock_el.get_text(strip=True).lower()
            if any(w in stock_text for w in ("有货", "加入购物车", "立即购买")):
                stock = "in_stock"
            elif any(w in stock_text for w in ("无货", "到货通知", "暂不销售")):
                stock = "out_of_stock"

        # 配送
        delivery = None
        del_el = item.select_one('[class*="delivery"]') or item.select_one('[class*="send"]')
        if del_el:
            delivery = del_el.get_text(strip=True)

        return {
            "platform": self.platform_name,
            "price": price,
            "currency": "CNY",
            "stock_status": stock,
            "url": url,
            "raw_title": title,
            "moq": 1,
            "delivery_time": delivery or "京东物流",
        }
