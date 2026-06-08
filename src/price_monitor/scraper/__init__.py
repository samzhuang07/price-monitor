"""Scraper registry — maps platform names to scraper classes."""

from __future__ import annotations

from typing import Optional

import httpx

from price_monitor.config import Settings
from price_monitor.scraper.base import BaseScraper

SCRAPER_REGISTRY: dict[str, type[BaseScraper]] = {}


def register_scraper(cls: type[BaseScraper]) -> type[BaseScraper]:
    """Decorator: register a scraper class by its platform_name class attribute."""
    SCRAPER_REGISTRY[cls.platform_name] = cls
    return cls


def get_available_platforms() -> list[str]:
    """Return list of registered platform names."""
    return list(SCRAPER_REGISTRY.keys())


def create_scrapers(
    platforms: list[str] | None,
    config: Settings,
    client: httpx.AsyncClient,
) -> list[BaseScraper]:
    """Factory: instantiate scrapers for the requested platforms.

    If `platforms` is None or empty, creates all registered scrapers.
    """
    if not platforms:
        platforms = list(SCRAPER_REGISTRY.keys())

    scrapers = []
    for name in platforms:
        cls = SCRAPER_REGISTRY.get(name)
        if cls is None:
            raise ValueError(
                f"Unknown platform '{name}'. Available: {list(SCRAPER_REGISTRY.keys())}"
            )
        scrapers.append(cls(config, client))
    return scrapers


# Import scraper modules so they self-register.
# Each module's @register_scraper fires at import time.
def _import_scrapers() -> None:
    import importlib
    import pkgutil

    import price_monitor.scraper as pkg

    for _, mod_name, _ in pkgutil.iter_modules(pkg.__path__, pkg.__name__ + "."):
        if mod_name.endswith((".base", ".utils")):
            continue
        try:
            importlib.import_module(mod_name)
        except ImportError:
            pass  # Platform scraper may have unmet dependency (e.g., playwright)
