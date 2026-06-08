"""HTTP client factory and networking utilities."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Optional

import httpx
from fake_useragent import UserAgent

from price_monitor.config import Settings

_user_agent_cache: list[str] = []


def _get_user_agents() -> list[str]:
    """Return a list of realistic user-agent strings, cached after first call."""
    global _user_agent_cache
    if not _user_agent_cache:
        try:
            ua = UserAgent()
            _user_agent_cache = [ua.chrome, ua.firefox, ua.safari, ua.edge]
        except Exception:
            _user_agent_cache = [
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36",
            ]
    return _user_agent_cache


def random_user_agent() -> str:
    """Return a random user-agent string."""
    uas = _get_user_agents()
    return random.choice(uas)


def create_async_client(settings: Settings) -> httpx.AsyncClient:
    """Build an httpx.AsyncClient with proxy, timeout, limits, and UA rotation."""

    proxy: Optional[str] = None
    if settings.proxy.https:
        proxy = settings.proxy.https
    elif settings.proxy.http:
        proxy = settings.proxy.http

    limits = httpx.Limits(
        max_keepalive_connections=20,
        max_connections=30,
        keepalive_expiry=30,
    )

    timeout = httpx.Timeout(
        connect=10.0,
        read=float(settings.scraper.timeout),
        write=10.0,
        pool=30.0,
    )

    return httpx.AsyncClient(
        proxy=proxy,
        limits=limits,
        timeout=timeout,
        follow_redirects=True,
        headers={"User-Agent": random_user_agent()},
    )
