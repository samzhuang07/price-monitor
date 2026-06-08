"""Scraper utilities: rate limiter, Playwright manager, HTTP helpers."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Optional

import httpx

logger = logging.getLogger(__name__)


class RateLimiter:
    """Enforces a minimum delay between requests, optionally per-domain."""

    def __init__(self, min_delay: float = 2.0, max_delay: float = 5.0,
                 per_domain: bool = True):
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.per_domain = per_domain
        self._last_request: dict[str, float] = {}
        self._global_last: float = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self, domain: str = "global") -> None:
        """Block until the rate limit interval has passed for `domain`."""
        async with self._lock:
            now = time.monotonic()
            if self.per_domain:
                last = self._last_request.get(domain, 0.0)
            else:
                last = self._global_last

            elapsed = now - last
            required = self.min_delay + random.uniform(0, self.max_delay - self.min_delay)
            if elapsed < required:
                await asyncio.sleep(required - elapsed)

            now = time.monotonic()
            if self.per_domain:
                self._last_request[domain] = now
            else:
                self._global_last = now


class PlaywrightManager:
    """Manages a Playwright browser instance with stealth configuration.

    Lazily initialized — browser only launches when first needed.
    """

    def __init__(self, headless: bool = True):
        self.headless = headless
        self._playwright = None
        self._browser = None
        self._context = None

    async def _ensure_browser(self):
        if self._browser is not None:
            return
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise RuntimeError(
                "Playwright is not installed. "
                "Run: playwright install chromium"
            )

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        )
        self._context = await self._browser.new_context(
            viewport={"width": 1920, "height": 1080},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="en-US",
        )
        # Stealth: remove webdriver detection
        await self._context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => false });
            Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
            Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });
        """)
        logger.info("Playwright browser started (headless=%s)", self.headless)

    async def get_page(self):
        """Return a fresh page from the browser context."""
        await self._ensure_browser()
        return await self._context.new_page()

    async def close(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._browser = None
        self._context = None
        self._playwright = None
        logger.info("Playwright browser closed")
