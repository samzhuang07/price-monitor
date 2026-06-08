"""YAML configuration loading with Pydantic validation."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator
from pydantic.types import Literal


# --- Settings models ---

class ProxyConfig(BaseModel):
    http: str = ""
    https: str = ""
    no_proxy: list[str] = Field(default_factory=lambda: ["localhost", "127.0.0.1"])


class RateLimitConfig(BaseModel):
    min_delay: float = 2.0
    max_delay: float = 5.0
    per_domain: bool = True


class RetryConfig(BaseModel):
    max_attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 30.0


class ScraperConfig(BaseModel):
    timeout: int = 30
    playwright_fallback: bool = True
    headless: bool = True
    user_agents: list[str] = Field(default_factory=list)


class ReportConfig(BaseModel):
    output_dir: str = "reports"
    history_days: int = 30
    highlight_drops_pct: float = 5.0
    include_stock_changes: bool = True


class LoggingConfig(BaseModel):
    level: str = "INFO"
    file: str = "logs/price_monitor.log"
    max_bytes: int = 10_485_760
    backup_count: int = 5


class Settings(BaseModel):
    proxy: ProxyConfig = Field(default_factory=ProxyConfig)
    rate_limit: RateLimitConfig = Field(default_factory=RateLimitConfig)
    retry: RetryConfig = Field(default_factory=RetryConfig)
    scraper: ScraperConfig = Field(default_factory=ScraperConfig)
    report: ReportConfig = Field(default_factory=ReportConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)


# --- Watchlist models ---

Category = Literal["GPU", "CPU", "HDD", "SSD"]


class WatchlistItem(BaseModel):
    category: Category
    name: str
    model: str
    target_price: Optional[float] = None
    priority: int = Field(default=5, ge=1, le=10)
    enabled: bool = True

    @field_validator("priority")
    @classmethod
    def clamp_priority(cls, v: int) -> int:
        return max(1, min(10, v))


class Watchlist(BaseModel):
    products: list[WatchlistItem] = Field(default_factory=list)


# --- Loading functions ---

_CONFIG_DIR = Path("config")
_DEFAULT_SETTINGS_PATH = _CONFIG_DIR / "settings.yaml"
_DEFAULT_WATCHLIST_PATH = _CONFIG_DIR / "watchlist.yaml"

_settings: Optional[Settings] = None
_watchlist: Optional[Watchlist] = None


def _resolve_path(path: str | Path | None, default: Path) -> Path:
    if path is None:
        return default
    p = Path(path)
    if not p.is_absolute():
        p = Path.cwd() / p
    return p


def load_settings(path: str | Path | None = None) -> Settings:
    """Load and cache system settings. Loads .env for overrides on first call."""
    global _settings
    path = _resolve_path(path, _DEFAULT_SETTINGS_PATH)
    load_dotenv()

    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    else:
        raw = {}

    _settings = Settings.model_validate(raw)
    return _settings


def get_settings() -> Settings:
    """Return cached settings, loading defaults if not yet loaded."""
    global _settings
    if _settings is None:
        return load_settings()
    return _settings


def reload_settings(path: str | Path | None = None) -> Settings:
    """Force-reload settings (clears cache)."""
    global _settings
    _settings = None
    return load_settings(path)


def load_watchlist(path: str | Path | None = None) -> Watchlist:
    """Load and cache the product watchlist."""
    global _watchlist
    path = _resolve_path(path, _DEFAULT_WATCHLIST_PATH)

    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    else:
        raw = {}

    _watchlist = Watchlist.model_validate(raw)
    return _watchlist


def get_watchlist() -> Watchlist:
    """Return cached watchlist, loading defaults if not yet loaded."""
    global _watchlist
    if _watchlist is None:
        return load_watchlist()
    return _watchlist


def reload_watchlist(path: str | Path | None = None) -> Watchlist:
    """Force-reload watchlist (clears cache)."""
    global _watchlist
    _watchlist = None
    return load_watchlist(path)


def save_watchlist(watchlist: Watchlist, path: str | Path | None = None) -> None:
    """Save the watchlist to YAML, preserving comments is not supported."""
    path = _resolve_path(path, _DEFAULT_WATCHLIST_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = watchlist.model_dump(exclude_none=True)
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
