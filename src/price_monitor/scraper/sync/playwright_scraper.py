"""
Playwright 驱动的爬虫 - 用于 JS 渲染的网站
支持: Alibaba, JD, Newegg, Amazon, 1688
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from typing import Optional

logger = logging.getLogger(__name__)

PLATFORM_NAMES_CN = {
    "alibaba": "阿里巴巴国际站",
    "hqb": "华强北电子网",
    "global_jd": "京东国际",
    "newegg": "Newegg美国新蛋",
    "1688": "1688批发网",
    "amazon": "Amazon美国站",
}


def _parse_price(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = re.sub(r"[^\d.]", "", text.replace(",", "").replace("¥", "").replace("元", "").replace("US$", "").replace("US $", ""))
    try:
        return float(cleaned)
    except ValueError:
        return None


def _deduplicate(results: list[dict]) -> list[dict]:
    """按价格去重"""
    seen = set()
    out = []
    for r in results:
        key = f"{r['platform']}:{r['price']:.2f}"
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


class PlaywrightScraper:
    """使用 Playwright 进行多平台价格抓取"""

    def __init__(self, headless: bool = True, timeout: int = 30000):
        self.headless = headless
        self.timeout = timeout
        self._browser = None
        self._context = None

    async def _ensure_browser(self):
        if self._context is not None:
            return
        from playwright.async_api import async_playwright
        import tempfile

        self._pw = await async_playwright().start()
        user_data_dir = tempfile.mkdtemp(prefix="pw_stealth_")

        self._context = await self._pw.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            headless=self.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--window-size=1920,1080",
            ],
            viewport={"width": 1920, "height": 1080},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="en-US",
            timezone_id="America/New_York",
        )

    async def _new_stealth_page(self):
        """创建一个应用了 stealth 的新页面"""
        await self._ensure_browser()
        page = await self._context.new_page()
        try:
            from playwright_stealth import stealth_sync
            await stealth_sync(page)
        except ImportError:
            await page.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
                Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
                Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });
                window.chrome = { runtime: {} };
            """)
        return page

    async def close(self):
        if self._context:
            await self._context.close()
        if hasattr(self, '_pw') and self._pw:
            await self._pw.stop()
        self._context = None

    async def search_alibaba(self, model: str) -> list[dict]:
        """阿里巴巴国际站"""
        from urllib.parse import quote_plus
        await self._ensure_browser()
        page = await self._new_stealth_page()
        results = []

        try:
            query = quote_plus(model)
            url = f"https://www.alibaba.com/trade/search?searchText={query}"
            await page.goto(url, wait_until="domcontentloaded", timeout=self.timeout)
            await page.wait_for_timeout(4000)

            # 尝试多种选择器
            for selector in [
                '[class*="search-card"]', '[class*="traffic-card"]',
                '[class*="organic-offer"]', '[class*="offer-item"]',
                '.list-item', '[class*="product-item"]',
            ]:
                items = await page.query_selector_all(selector)
                if items:
                    break

            if not items:
                items = await page.query_selector_all('[class*="card"]')

            count = 0
            for item in items[:5]:
                try:
                    title_el = await item.query_selector('[class*="title"]')
                    title = (await title_el.inner_text()).strip() if title_el else model

                    price_el = await item.query_selector('[class*="price"]')
                    if not price_el:
                        price_el = await item.query_selector('[class*="Price"]')
                    price_text = (await price_el.inner_text()).strip() if price_el else ""
                    # 去掉范围里的高价
                    if " - " in price_text:
                        price_text = price_text.split(" - ")[0]
                    price = _parse_price(price_text)

                    if not price or price <= 0:
                        continue

                    link_el = await item.query_selector('a[href]')
                    url_link = ""
                    if link_el:
                        href = await link_el.get_attribute("href") or ""
                        if href.startswith("//"): href = "https:" + href
                        elif href.startswith("/"): href = "https://www.alibaba.com" + href
                        url_link = href

                    moq_el = await item.query_selector('[class*="moq"]')
                    moq = 1
                    if moq_el:
                        moq_text = await moq_el.inner_text()
                        nums = re.findall(r"(\d+)", moq_text.replace(",", ""))
                        if nums: moq = int(nums[0])

                    results.append({
                        "platform": "alibaba", "price": price, "currency": "USD",
                        "stock_status": "in_stock", "url": url_link,
                        "raw_title": title, "moq": moq, "delivery_time": "7-15天",
                    })
                    count += 1
                except Exception as e:
                    logger.debug("Alibaba parse error: %s", e)
                    continue

            logger.info("Alibaba PW: %d results for '%s'", count, model)
        except Exception as e:
            logger.error("Alibaba PW error: %s", e)
        finally:
            await page.close()

        return _deduplicate(results)

    async def search_newegg(self, model: str) -> list[dict]:
        """Newegg 美国"""
        from urllib.parse import quote_plus
        await self._ensure_browser()
        page = await self._new_stealth_page()
        results = []

        try:
            query = quote_plus(model)
            url = f"https://www.newegg.com/p/pl?d={query}"
            await page.goto(url, wait_until="domcontentloaded", timeout=self.timeout)
            await page.wait_for_timeout(3000)

            items = await page.query_selector_all('.item-cell')
            if not items:
                items = await page.query_selector_all('[class*="item-container"]')

            for item in items[:5]:
                try:
                    title_el = await item.query_selector('.item-title') or await item.query_selector('[class*="title"]')
                    title = (await title_el.inner_text()).strip() if title_el else model

                    price_el = await item.query_selector('.price-current') or await item.query_selector('[class*="price-current"]')
                    price_text = (await price_el.inner_text()).strip() if price_el else ""
                    price = _parse_price(price_text)

                    if not price or price <= 0:
                        continue

                    link_el = await item.query_selector('a[href]')
                    url_link = ""
                    if link_el:
                        href = await link_el.get_attribute("href") or ""
                        url_link = "https://www.newegg.com" + href if href.startswith("/") else href

                    stock_el = await item.query_selector('[class*="promo"]') or await item.query_selector('[class*="stock"]')
                    stock = "in_stock"
                    if stock_el:
                        stock_text = (await stock_el.inner_text()).lower()
                        if "out of stock" in stock_text: stock = "out_of_stock"
                        elif "backorder" in stock_text: stock = "pre_order"

                    results.append({
                        "platform": "newegg", "price": price, "currency": "USD",
                        "stock_status": stock, "url": url_link,
                        "raw_title": title, "moq": 1, "delivery_time": "5-7天国际",
                    })
                except Exception as e:
                    logger.debug("Newegg parse error: %s", e)
                    continue

            logger.info("Newegg PW: %d results for '%s'", len(results), model)
        except Exception as e:
            logger.error("Newegg PW error: %s", e)
        finally:
            await page.close()

        return _deduplicate(results)

    async def search_jd(self, model: str) -> list[dict]:
        """京东"""
        from urllib.parse import quote_plus
        await self._ensure_browser()
        page = await self._new_stealth_page()
        results = []

        try:
            query = quote_plus(model)
            url = f"https://search.jd.com/Search?keyword={query}&enc=utf-8"
            await page.goto(url, wait_until="domcontentloaded", timeout=self.timeout)
            await page.wait_for_timeout(4000)

            items = await page.query_selector_all('.gl-item')

            for item in items[:5]:
                try:
                    title_el = await item.query_selector('.p-name em') or await item.query_selector('[class*="name"]')
                    title = (await title_el.inner_text()).strip() if title_el else model

                    price_el = await item.query_selector('.p-price strong') or await item.query_selector('[class*="price"] strong')
                    price_text = (await price_el.inner_text()).strip() if price_el else ""
                    price = _parse_price(price_text)

                    if not price or price <= 0:
                        continue

                    link_el = await item.query_selector('a[href]')
                    url_link = ""
                    if link_el:
                        href = await link_el.get_attribute("href") or ""
                        if href.startswith("//"): url_link = "https:" + href
                        elif href.startswith("/"): url_link = "https://search.jd.com" + href
                        else: url_link = href

                    results.append({
                        "platform": "global_jd", "price": price, "currency": "CNY",
                        "stock_status": "in_stock", "url": url_link,
                        "raw_title": title, "moq": 1, "delivery_time": "京东物流1-3天",
                    })
                except Exception as e:
                    logger.debug("JD parse error: %s", e)
                    continue

            logger.info("JD PW: %d results for '%s'", len(results), model)
        except Exception as e:
            logger.error("JD PW error: %s", e)
        finally:
            await page.close()

        return _deduplicate(results)

    async def search_amazon(self, model: str) -> list[dict]:
        """Amazon 美国站"""
        from urllib.parse import quote_plus
        await self._ensure_browser()
        page = await self._new_stealth_page()
        results = []

        try:
            query = quote_plus(model)
            url = f"https://www.amazon.com/s?k={query}"
            await page.goto(url, wait_until="domcontentloaded", timeout=self.timeout)
            await page.wait_for_timeout(3000)

            items = await page.query_selector_all('[data-component-type="s-search-result"]')
            if not items:
                items = await page.query_selector_all('.s-result-item[data-asin]')

            for item in items[:5]:
                try:
                    title_el = await item.query_selector('h2 a span') or await item.query_selector('[class*="title"]')
                    title = (await title_el.inner_text()).strip() if title_el else model

                    price = None
                    whole_el = await item.query_selector('.a-price-whole')
                    frac_el = await item.query_selector('.a-price-fraction')
                    if whole_el:
                        whole = (await whole_el.inner_text()).strip()
                        frac = (await frac_el.inner_text()).strip() if frac_el else "00"
                        price = _parse_price(f"{whole}.{frac}")

                    if not price:
                        continue

                    link_el = await item.query_selector('h2 a') or await item.query_selector('a[href*="/dp/"]')
                    url_link = ""
                    if link_el:
                        href = await link_el.get_attribute("href") or ""
                        if href.startswith("/"): url_link = "https://www.amazon.com" + href
                        else: url_link = href

                    stock = "in_stock"
                    avail_el = await item.query_selector('[class*="availability"]')
                    if avail_el:
                        at = ((await avail_el.inner_text()) or "").lower()
                        if "out of stock" in at or "unavailable" in at: stock = "out_of_stock"
                        elif "only" in at and "left" in at: stock = "limited"

                    results.append({
                        "platform": "amazon", "price": price, "currency": "USD",
                        "stock_status": stock, "url": url_link,
                        "raw_title": title, "moq": 1, "delivery_time": "国际快递7-15天",
                    })
                except Exception as e:
                    logger.debug("Amazon parse error: %s", e)
                    continue

            logger.info("Amazon PW: %d results for '%s'", len(results), model)
        except Exception as e:
            logger.error("Amazon PW error: %s", e)
        finally:
            await page.close()

        return _deduplicate(results)

    async def search_1688(self, model: str) -> list[dict]:
        """1688.com"""
        from urllib.parse import quote_plus
        await self._ensure_browser()
        page = await self._new_stealth_page()
        results = []

        try:
            query = quote_plus(model)
            url = f"https://s.1688.com/selloffer/offer_search.htm?keywords={query}&n=y"
            await page.goto(url, wait_until="domcontentloaded", timeout=self.timeout)
            await page.wait_for_timeout(3000)

            items = await page.query_selector_all('[class*="offer"]')

            for item in items[:3]:
                try:
                    title_el = await item.query_selector('[class*="title"] a') or await item.query_selector('a[title]')
                    title = ((await title_el.get_attribute("title")) or (await title_el.inner_text())).strip() if title_el else model

                    price_el = await item.query_selector('[class*="price"]') or await item.query_selector('.sm-offer-priceNum')
                    price_text = (await price_el.inner_text()).strip() if price_el else ""
                    price = _parse_price(price_text)

                    if not price or price <= 0:
                        continue

                    link_el = await item.query_selector('a[href]')
                    url_link = ""
                    if link_el:
                        href = await link_el.get_attribute("href") or ""
                        if href.startswith("//"): url_link = "https:" + href
                        elif not href.startswith("http"): url_link = ""
                        else: url_link = href

                    results.append({
                        "platform": "1688", "price": price, "currency": "CNY",
                        "stock_status": "in_stock", "url": url_link,
                        "raw_title": title, "moq": 2, "delivery_time": "2-5天",
                    })
                except Exception as e:
                    logger.debug("1688 parse error: %s", e)
                    continue

            logger.info("1688 PW: %d results for '%s'", len(results), model)
        except Exception as e:
            logger.error("1688 PW error: %s", e)
        finally:
            await page.close()

        return _deduplicate(results)

    async def search_hqb(self, model: str) -> list[dict]:
        """华强北电子网"""
        from urllib.parse import quote_plus
        await self._ensure_browser()
        page = await self._new_stealth_page()
        results = []

        try:
            query = quote_plus(model)
            url = f"https://www.hqew.com/search?q={query}"
            await page.goto(url, wait_until="domcontentloaded", timeout=self.timeout)
            await page.wait_for_timeout(3000)

            items = await page.query_selector_all('[class*="product"]')

            for item in items[:5]:
                try:
                    title_el = await item.query_selector('[class*="title"] a') or await item.query_selector('a[title]')
                    title = ((await title_el.get_attribute("title")) or (await title_el.inner_text())).strip() if title_el else model

                    price_el = await item.query_selector('[class*="price"]')
                    price_text = (await price_el.inner_text()).strip() if price_el else ""
                    price = _parse_price(price_text)

                    if not price or price <= 0:
                        continue

                    link_el = await item.query_selector('a[href]')
                    url_link = ""
                    if link_el:
                        href = await link_el.get_attribute("href") or ""
                        url_link = href if href.startswith("http") else "https://www.hqew.com" + href

                    results.append({
                        "platform": "hqb", "price": price, "currency": "CNY",
                        "stock_status": "in_stock", "url": url_link,
                        "raw_title": title, "moq": 1, "delivery_time": "现货24小时内",
                    })
                except Exception as e:
                    logger.debug("HQB parse error: %s", e)
                    continue

            logger.info("HQB PW: %d results for '%s'", len(results), model)
        except Exception as e:
            logger.error("HQB PW error: %s", e)
        finally:
            await page.close()

        return _deduplicate(results)

    async def search_all(self, model: str) -> list[dict]:
        """搜索所有平台，返回价格结果"""
        results = []

        # 按顺序搜索每个平台
        platforms = [
            ("alibaba", self.search_alibaba),
            ("newegg", self.search_newegg),
            ("global_jd", self.search_jd),
            ("amazon", self.search_amazon),
            ("1688", self.search_1688),
            ("hqb", self.search_hqb),
        ]

        for plat_name, search_fn in platforms:
            try:
                plat_results = await search_fn(model)
                if plat_results:
                    results.extend(plat_results)
                    first = plat_results[0]
                    sym = "¥" if first["currency"] == "CNY" else "$"
                    name = PLATFORM_NAMES_CN.get(plat_name, plat_name)
                    logger.info("  %s: %s%.0f (%d条)", name, sym, first["price"], len(plat_results))
            except Exception as e:
                logger.warning("%s search failed: %s", plat_name, e)

        return results


def scrape_with_playwright(model: str, headless: bool = True, timeout: int = 30000) -> list[dict]:
    """同步包装器 - 运行Playwright搜索并返回结果"""
    scraper = PlaywrightScraper(headless=headless, timeout=timeout)

    async def _run():
        try:
            return await scraper.search_all(model)
        finally:
            await scraper.close()

    try:
        return asyncio.run(_run())
    except Exception as e:
        logger.error("Playwright scrape failed: %s", e)
        return []
