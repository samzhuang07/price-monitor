"""SQLite database layer – schema, CRUD, and report queries."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import aiosqlite

from price_monitor.models import PriceResult, ScrapeSessionStats

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS products (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    category      TEXT NOT NULL CHECK(category IN ('GPU','CPU','HDD','SSD')),
    name          TEXT NOT NULL,
    model         TEXT NOT NULL,
    target_price  REAL,
    priority      INTEGER NOT NULL DEFAULT 5,
    enabled       INTEGER NOT NULL DEFAULT 1,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(category, model)
);

CREATE TABLE IF NOT EXISTS price_records (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id     INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    platform       TEXT NOT NULL,
    price          REAL NOT NULL CHECK(price > 0),
    currency       TEXT NOT NULL DEFAULT 'USD',
    stock_status   TEXT CHECK(stock_status IN
        ('in_stock','out_of_stock','limited','unknown','pre_order')),
    shipping_info  TEXT,
    url            TEXT,
    raw_title      TEXT,
    collected_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_prices_product_platform
    ON price_records(product_id, platform);
CREATE INDEX IF NOT EXISTS idx_prices_collected
    ON price_records(collected_at);
CREATE INDEX IF NOT EXISTS idx_prices_lookup
    ON price_records(platform, product_id, collected_at DESC);

CREATE TABLE IF NOT EXISTS scrape_sessions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at     TIMESTAMP,
    status           TEXT DEFAULT 'running'
                     CHECK(status IN ('running','completed','partial','failed')),
    products_count   INTEGER DEFAULT 0,
    total_results    INTEGER DEFAULT 0,
    platforms_ok     TEXT,
    platforms_failed TEXT,
    errors           TEXT
);

CREATE TABLE IF NOT EXISTS reports (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path      TEXT NOT NULL,
    generated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    session_id     INTEGER REFERENCES scrape_sessions(id),
    product_count  INTEGER,
    alert_count    INTEGER
);
"""


class PriceDatabase:
    """Async SQLite database for price history and product tracking."""

    def __init__(self, db_path: str | Path = "data/price_history.db"):
        self.db_path = Path(db_path)
        self._conn: Optional[aiosqlite.Connection] = None

    async def connect(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(str(self.db_path))
        self._conn.row_factory = aiosqlite.Row
        await self._conn.executescript(SCHEMA_SQL)
        # Run migrations
        cursor = await self._conn.execute("SELECT MAX(version) FROM schema_version")
        row = await cursor.fetchone()
        current_version = row[0] if row and row[0] else 0
        if current_version < SCHEMA_VERSION:
            await self._conn.execute(
                "INSERT OR REPLACE INTO schema_version (version) VALUES (?)",
                (SCHEMA_VERSION,),
            )
        await self._conn.commit()
        logger.info("Database connected: %s (schema v%d)", self.db_path, SCHEMA_VERSION)

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database not connected. Call await db.connect() first.")
        return self._conn

    # --- Products ---

    async def sync_products(
        self, products: list[dict], commit: bool = True
    ) -> list[int]:
        """Upsert products from watchlist data. Returns list of product IDs."""
        ids = []
        for p in products:
            cursor = await self.conn.execute(
                """INSERT INTO products (category, name, model, target_price, priority, enabled)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(category, model) DO UPDATE SET
                     name=excluded.name,
                     target_price=excluded.target_price,
                     priority=excluded.priority,
                     enabled=excluded.enabled,
                     updated_at=CURRENT_TIMESTAMP""",
                (
                    p["category"], p["name"], p["model"],
                    p.get("target_price"), p.get("priority", 5),
                    1 if p.get("enabled", True) else 0,
                ),
            )
            await cursor.execute(
                "SELECT id FROM products WHERE category=? AND model=?",
                (p["category"], p["model"]),
            )
            row = await cursor.fetchone()
            if row:
                ids.append(row[0])
        if commit:
            await self.conn.commit()
        return ids

    async def list_products(self, enabled_only: bool = True) -> list[dict]:
        query = "SELECT * FROM products"
        if enabled_only:
            query += " WHERE enabled = 1"
        query += " ORDER BY priority ASC, category, name"
        cursor = await self.conn.execute(query)
        return [dict(row) for row in await cursor.fetchall()]

    async def get_product(self, product_id: int) -> Optional[dict]:
        cursor = await self.conn.execute(
            "SELECT * FROM products WHERE id = ?", (product_id,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def add_product(self, data: dict) -> int:
        cursor = await self.conn.execute(
            """INSERT INTO products (category, name, model, target_price, priority, enabled)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                data["category"], data["name"], data["model"],
                data.get("target_price"), data.get("priority", 5),
                1 if data.get("enabled", True) else 0,
            ),
        )
        await self.conn.commit()
        return cursor.lastrowid

    async def update_product(self, product_id: int, data: dict) -> None:
        fields = []
        values = []
        for key in ("category", "name", "model", "target_price", "priority", "enabled"):
            if key in data:
                fields.append(f"{key}=?")
                values.append(data[key])
        if not fields:
            return
        fields.append("updated_at=CURRENT_TIMESTAMP")
        values.append(product_id)
        await self.conn.execute(
            f"UPDATE products SET {', '.join(fields)} WHERE id=?", values
        )
        await self.conn.commit()

    async def remove_product(self, product_id: int) -> None:
        await self.conn.execute("DELETE FROM products WHERE id=?", (product_id,))
        await self.conn.commit()

    # --- Price Records ---

    async def insert_prices(self, results: list[PriceResult]) -> int:
        count = 0
        for r in results:
            await self.conn.execute(
                """INSERT INTO price_records
                   (product_id, platform, price, currency, stock_status,
                    shipping_info, url, raw_title, collected_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    r.product_id, r.platform, r.price, r.currency,
                    r.stock_status, r.shipping_info, r.url, r.raw_title,
                    r.collected_at.isoformat(),
                ),
            )
            count += 1
        await self.conn.commit()
        return count

    async def get_latest_prices(
        self, product_ids: list[int]
    ) -> dict[int, list[dict]]:
        """Return {product_id: [latest price record per platform]}."""
        if not product_ids:
            return {}
        placeholders = ",".join("?" * len(product_ids))
        cursor = await self.conn.execute(
            f"""SELECT pr.* FROM price_records pr
                INNER JOIN (
                    SELECT product_id, platform,
                           MAX(collected_at) AS max_ts
                    FROM price_records
                    WHERE product_id IN ({placeholders})
                    GROUP BY product_id, platform
                ) latest
                ON pr.product_id = latest.product_id
                   AND pr.platform = latest.platform
                   AND pr.collected_at = latest.max_ts
                ORDER BY pr.product_id, pr.platform""",
            tuple(product_ids),
        )
        rows = await cursor.fetchall()
        result: dict[int, list[dict]] = {}
        for r in rows:
            d = dict(r)
            pid = d["product_id"]
            result.setdefault(pid, []).append(d)
        return result

    async def get_price_history(
        self, product_id: int, platform: str, days: int = 30
    ) -> list[dict]:
        since = (datetime.now() - timedelta(days=days)).isoformat()
        cursor = await self.conn.execute(
            """SELECT collected_at, price, stock_status, currency
               FROM price_records
               WHERE product_id=? AND platform=? AND collected_at >= ?
               ORDER BY collected_at ASC""",
            (product_id, platform, since),
        )
        return [dict(row) for row in await cursor.fetchall()]

    async def get_lowest_price_30d(self, product_id: int) -> Optional[float]:
        since = (datetime.now() - timedelta(days=30)).isoformat()
        cursor = await self.conn.execute(
            """SELECT MIN(price) FROM price_records
               WHERE product_id=? AND collected_at >= ?""",
            (product_id, since),
        )
        row = await cursor.fetchone()
        return row[0] if row and row[0] else None

    async def get_previous_price(
        self, product_id: int, platform: str
    ) -> Optional[dict]:
        """Get the second-most-recent price record for change comparison."""
        cursor = await self.conn.execute(
            """SELECT price, collected_at FROM price_records
               WHERE product_id=? AND platform=?
               ORDER BY collected_at DESC LIMIT 1 OFFSET 1""",
            (product_id, platform),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    # --- Sessions ---

    async def start_session(self) -> int:
        cursor = await self.conn.execute(
            "INSERT INTO scrape_sessions (status) VALUES ('running')"
        )
        await self.conn.commit()
        return cursor.lastrowid

    async def complete_session(self, session_id: int, stats: ScrapeSessionStats) -> None:
        await self.conn.execute(
            """UPDATE scrape_sessions SET
               completed_at=CURRENT_TIMESTAMP, status=?,
               products_count=?, total_results=?,
               platforms_ok=?, platforms_failed=?, errors=?
               WHERE id=?""",
            (
                stats.status if hasattr(stats, 'status') else
                ("partial" if stats.errors else "completed"),
                stats.products_count, stats.total_results,
                json.dumps(stats.platforms_ok),
                json.dumps(stats.platforms_failed),
                json.dumps(stats.errors),
                session_id,
            ),
        )
        await self.conn.commit()

    # --- Reports ---

    async def record_report(
        self, file_path: str, session_id: int,
        product_count: int, alert_count: int,
    ) -> int:
        cursor = await self.conn.execute(
            """INSERT INTO reports (file_path, session_id, product_count, alert_count)
               VALUES (?, ?, ?, ?)""",
            (file_path, session_id, product_count, alert_count),
        )
        await self.conn.commit()
        return cursor.lastrowid

    async def list_reports(self, limit: int = 10) -> list[dict]:
        cursor = await self.conn.execute(
            "SELECT * FROM reports ORDER BY generated_at DESC LIMIT ?", (limit,)
        )
        return [dict(row) for row in await cursor.fetchall()]
