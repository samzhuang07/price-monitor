"""
同步爬虫基类 - 提供重试、超时、反爬等通用功能
"""

from __future__ import annotations

import logging
import random
import time
from abc import ABC, abstractmethod
from typing import Optional

import requests
from fake_useragent import UserAgent

logger = logging.getLogger(__name__)

# 默认请求头
DEFAULT_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Cache-Control": "max-age=0",
}

try:
    _ua = UserAgent()
except Exception:
    _ua = None


def random_ua() -> str:
    """随机获取 User-Agent"""
    if _ua:
        return _ua.random
    # 备用UA列表
    uas = [
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    ]
    return random.choice(uas)


class SyncBaseScraper(ABC):
    """同步爬虫抽象基类 - 所有平台爬虫继承此类"""

    platform_name: str = ""  # 子类必须定义
    base_url: str = ""
    requests_per_second: float = 0.5  # 每秒请求数限制

    def __init__(self, config=None):
        self.config = config or {}
        self.timeout = self.config.get("timeout", 30) if isinstance(self.config, dict) else getattr(self.config, "timeout", 30)
        self.max_retries = 3
        self.session = requests.Session()
        self._last_request_time = 0.0

    def _rate_limit(self):
        """请求频率控制 - 随机延迟 1-5 秒"""
        elapsed = time.time() - self._last_request_time
        delay = random.uniform(1.0, 3.0)
        if elapsed < delay:
            time.sleep(delay - elapsed)
        self._last_request_time = time.time()

    def _get_headers(self, extra: Optional[dict] = None) -> dict:
        """构建请求头，包含随机UA"""
        headers = DEFAULT_HEADERS.copy()
        headers["User-Agent"] = random_ua()
        if extra:
            headers.update(extra)
        return headers

    def safe_get(self, url: str, headers: Optional[dict] = None, **kwargs) -> Optional[requests.Response]:
        """
        带重试和超时的安全 GET 请求
        失败重试最多3次，使用指数退避策略
        """
        self._rate_limit()
        merged_headers = self._get_headers(headers)

        for attempt in range(self.max_retries):
            try:
                resp = self.session.get(
                    url,
                    headers=merged_headers,
                    timeout=self.timeout,
                    **kwargs,
                )
                resp.raise_for_status()
                return resp
            except requests.Timeout:
                logger.warning("%s: 请求超时 (第%d次)", self.platform_name, attempt + 1)
            except requests.HTTPError as e:
                logger.warning("%s: HTTP错误 %s (第%d次)", self.platform_name, e, attempt + 1)
                if e.response is not None and e.response.status_code in (403, 429):
                    time.sleep(5 * (attempt + 1))  # 反爬时延长等待
            except Exception as e:
                logger.warning("%s: 请求异常 %s (第%d次)", self.platform_name, e, attempt + 1)

            if attempt < self.max_retries - 1:
                time.sleep(2 ** attempt + random.random() * 2)

        logger.error("%s: 所有重试均失败", self.platform_name)
        return None

    @abstractmethod
    def search(self, model: str) -> list[dict]:
        """
        搜索产品型号，返回价格结果列表
        每个结果包含: platform, price, currency, stock_status, url, raw_title, moq, delivery_time
        """
        ...

    def close(self):
        """清理资源"""
        self.session.close()
