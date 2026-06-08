"""
同步爬虫模块 - 使用 requests + BeautifulSoup
支持平台: alibaba, hqb, global_jd, newegg, amazon_1688
"""

from price_monitor.scraper.sync.base import SyncBaseScraper
from price_monitor.scraper.sync.alibaba import AlibabaScraper
from price_monitor.scraper.sync.hqb import HQBScraper
from price_monitor.scraper.sync.globaljd import GlobalJDScraper
from price_monitor.scraper.sync.newegg import NeweggScraper
from price_monitor.scraper.sync.amazon_1688 import Amazon1688Scraper

# 爬虫注册表
SCRAPER_REGISTRY: dict[str, type[SyncBaseScraper]] = {}

def _build_registry():
    """自动注册所有爬虫类"""
    for cls in [
        AlibabaScraper, HQBScraper, GlobalJDScraper,
        NeweggScraper, Amazon1688Scraper,
    ]:
        SCRAPER_REGISTRY[cls.platform_name] = cls

_build_registry()

def get_all_scrapers(config) -> list[SyncBaseScraper]:
    """创建所有平台爬虫实例"""
    return [
        AlibabaScraper(config),
        HQBScraper(config),
        GlobalJDScraper(config),
        NeweggScraper(config),
        Amazon1688Scraper(config),
    ]

def get_scrapers_by_names(names: list[str], config) -> list[SyncBaseScraper]:
    """按名称创建爬虫实例"""
    scrapers = []
    for name in names:
        cls = SCRAPER_REGISTRY.get(name)
        if cls:
            scrapers.append(cls(config))
    return scrapers
