"""
1688.com 爬虫 - 抓取国内批发价格
URL: https://www.1688.com
同时也尝试抓取 Amazon 作为海外价格参考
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


def _parse_usd(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", ""))
    try:
        return float(cleaned)
    except ValueError:
        return None


class Amazon1688Scraper(SyncBaseScraper):
    """1688批发 + Amazon海外价格爬虫"""

    platform_name = "amazon_1688"
    base_url = "https://www.amazon.com"

    def search(self, model: str) -> list[dict]:
        """搜索1688和Amazon，返回价格结果"""
        results = []

        # 先尝试1688
        r1688 = self._search_1688(model)
        if r1688:
            results.extend(r1688)

        # 再尝试Amazon
        r_amazon = self._search_amazon(model)
        if r_amazon:
            results.extend(r_amazon)

        logger.info("1688/Amazon: '%s' 找到 %d 条结果", model, len(results))
        return results

    def _search_1688(self, model: str) -> list[dict]:
        """搜索1688.com"""
        query = quote_plus(model)
        url = f"https://s.1688.com/selloffer/offer_search.htm?keywords={query}&n=y"

        resp = self.safe_get(url, headers={
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": "https://www.1688.com/",
        })
        if not resp:
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        results = []

        items = (
            soup.select('[class*="offer"]')
            or soup.select('[class*="product"]')
            or soup.select('[class*="item"]')
        )

        for item in items[:3]:
            # 标题
            title_el = (
                item.select_one('[class*="title"] a')
                or item.select_one('a[title]')
            )
            title = (title_el.get("title") or title_el.get_text(strip=True)) if title_el else model

            # 价格
            price_el = (
                item.select_one('[class*="price"]')
                or item.select_one('[class*="Price"]')
                or item.select_one('.sm-offer-priceNum')
            )
            price_text = price_el.get_text(strip=True) if price_el else ""
            price = _parse_cny(price_text)

            if not price or price <= 0:
                continue

            # 链接
            link_el = item.select_one("a[href]")
            url_link = ""
            if link_el:
                href = link_el.get("href", "")
                if href.startswith("//"):
                    url_link = f"https:{href}"
                elif not href.startswith("http"):
                    url_link = f"https://s.1688.com{href}" if href.startswith("/") else href
                else:
                    url_link = href

            # MOQ
            moq = 2  # 1688通常有起批量
            moq_el = item.select_one('[class*="moq"]') or item.select_one('[class*="quantity"]')
            if moq_el:
                nums = re.findall(r"(\d+)", moq_el.get_text(strip=True).replace(",", ""))
                if nums:
                    moq = int(nums[0])

            results.append({
                "platform": "1688",
                "price": price,
                "currency": "CNY",
                "stock_status": "in_stock",
                "url": url_link,
                "raw_title": title,
                "moq": moq,
                "delivery_time": "2-5天",
            })

        return results

    def _search_amazon(self, model: str) -> list[dict]:
        """搜索Amazon美国站"""
        query = quote_plus(model)
        url = f"https://www.amazon.com/s?k={query}"

        resp = self.safe_get(url, headers={
            "Accept-Language": "en-US,en;q=0.9",
        })
        if not resp:
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        results = []

        items = (
            soup.select('[data-component-type="s-search-result"]')
            or soup.select('.s-result-item[data-asin]')
        )

        for item in items[:3]:
            # 标题
            title_el = item.select_one("h2 a span") or item.select_one('[class*="title"]')
            title = title_el.get_text(strip=True) if title_el else model

            # 价格
            whole = item.select_one(".a-price-whole")
            fraction = item.select_one(".a-price-fraction")
            price = None
            if whole:
                w = whole.get_text(strip=True)
                f = fraction.get_text(strip=True) if fraction else "00"
                price = _parse_usd(f"{w}.{f}")

            if not price:
                price_el = item.select_one('[class*="price"]')
                if price_el:
                    price = _parse_usd(price_el.get_text(strip=True))

            if not price or price <= 0:
                continue

            # 链接
            link_el = item.select_one("h2 a")
            url_link = ""
            if link_el:
                href = link_el.get("href", "")
                url_link = href if href.startswith("http") else f"https://www.amazon.com{href}"

            stock = "unknown"
            avail = item.select_one('[class*="availability"]')
            if avail:
                t = avail.get_text(strip=True).lower()
                if "in stock" in t:
                    stock = "in_stock"
                elif "out of stock" in t or "unavailable" in t:
                    stock = "out_of_stock"

            results.append({
                "platform": "amazon",
                "price": price,
                "currency": "USD",
                "stock_status": stock,
                "url": url_link,
                "raw_title": title,
                "moq": 1,
                "delivery_time": "国际快递 7-15天",
            })

        return results
