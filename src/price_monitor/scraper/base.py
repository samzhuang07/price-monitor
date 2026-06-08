"""Abstract base scraper with retry, timeout, and error handling."""

from __future__ import annotations

import asyncio
import logging
import random
from abc import ABC, abstractmethod
from typing import Optional

import httpx

from price_monitor.config import Settings
from price_monitor.models import PriceResult

logger = logging.getLogger(__name__)


class BaseScraper(ABC):
    """Every platform scraper inherits from this.

    Subclasses implement `search()`. The base class provides `safe_search()`
    which wraps `search()` with: rate limiting, retry with exponential backoff,
    timeout enforcement, and graceful error capture.
    """

    def __init__(self, config: Settings, http_client: httpx.AsyncClient):
        self.config = config
        self.client = http_client

    platform_name: str = ""  # Set by subclass (e.g. 'newegg', 'amazon')

    @abstractmethod
    async def search(self, model: str) -> list[PriceResult]:
        """Search the platform for `model`. Must be implemented per-platform.

        Returns a list of PriceResult — usually one primary result,
        possibly multiple variants. Raise exceptions on failure;
        safe_search() handles retry and error capture.
        """
        ...

    async def safe_search(self, model: str) -> list[PriceResult]:
        """Wrap search() with retry, timeout, and error handling.

        Never raises — returns empty list on persistent failure.
        """
        retry_cfg = self.config.retry
        last_error: Optional[Exception] = None

        for attempt in range(retry_cfg.max_attempts):
            try:
                results = await asyncio.wait_for(
                    self.search(model),
                    timeout=self.config.scraper.timeout + 10,
                )
                if results:
                    logger.info(
                        "%s: found %d result(s) for '%s'",
                        self.platform_name, len(results), model,
                    )
                return results

            except asyncio.TimeoutError:
                last_error = TimeoutError(
                    f"{self.platform_name} search('{model}') timed out"
                )
                logger.warning("%s (attempt %d/%d)", last_error, attempt + 1,
                               retry_cfg.max_attempts)

            except Exception as exc:
                last_error = exc
                logger.warning(
                    "%s search('{model}') error (attempt %d/%d): %s",
                    self.platform_name, attempt + 1,
                    retry_cfg.max_attempts, exc,
                )

            if attempt < retry_cfg.max_attempts - 1:
                delay = retry_cfg.base_delay * (2 ** attempt)
                delay = min(delay, retry_cfg.max_delay)
                jitter = random.uniform(0, delay * 0.3)
                await asyncio.sleep(delay + jitter)

        logger.error(
            "%s: all %d attempts failed for '%s'. Last error: %s",
            self.platform_name, retry_cfg.max_attempts, model, last_error,
        )
        return []

    async def close(self) -> None:
        """Cleanup hook. Override if scraper holds external resources."""
        pass
