"""Domain data models used throughout the application."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class PriceResult(BaseModel):
    """A single price observation from one platform for one product."""

    product_id: int
    platform: str
    price: float = Field(gt=0)
    currency: str = "USD"
    stock_status: Optional[str] = "unknown"
    shipping_info: Optional[str] = None
    url: Optional[str] = None
    raw_title: Optional[str] = None
    collected_at: datetime = Field(default_factory=datetime.now)


class PlatformPriceSnapshot(BaseModel):
    """Current + historical price info for one product on one platform."""

    platform: str
    current_price: float
    currency: str
    stock_status: str
    url: Optional[str] = None
    previous_price: Optional[float] = None
    price_change_pct: Optional[float] = None
    lowest_30d: Optional[float] = None
    history: list[tuple[str, float]] = Field(default_factory=list)


class ProductSummary(BaseModel):
    """Full report-line for one product across all platforms."""

    product_id: int
    category: str
    name: str
    model: str
    priority: int
    target_price: Optional[float] = None
    platforms: list[PlatformPriceSnapshot] = Field(default_factory=list)
    best_price: Optional[float] = None
    best_platform: Optional[str] = None
    below_target: bool = False
    new_low_30d: bool = False
    stock_changed: bool = False


class ScrapeSessionStats(BaseModel):
    """Summary stats recorded when a scrape session completes."""

    products_count: int = 0
    total_results: int = 0
    platforms_ok: list[str] = Field(default_factory=list)
    platforms_failed: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class DailyAlert(BaseModel):
    """A single alert to highlight in the report."""

    level: str  # "danger" | "warning" | "info"
    category: str
    model: str
    name: str
    message: str
    platform: Optional[str] = None
    current_price: Optional[float] = None
    target_price: Optional[float] = None
