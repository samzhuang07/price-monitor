"""
同步SQLite数据库操作层 - 使用标准库 sqlite3
用于存储查询历史、价格数据和生成趋势分析
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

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
    moq            INTEGER,
    delivery_time  TEXT,
    collected_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_prices_product_platform
    ON price_records(product_id, platform);
CREATE INDEX IF NOT EXISTS idx_prices_collected
    ON price_records(collected_at);
CREATE INDEX IF NOT EXISTS idx_prices_lookup
    ON price_records(platform, product_id, collected_at DESC);

CREATE TABLE IF NOT EXISTS query_sessions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    query_models     TEXT NOT NULL,
    started_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at     TIMESTAMP,
    status           TEXT DEFAULT 'running',
    total_results    INTEGER DEFAULT 0,
    platforms_ok     TEXT,
    platforms_failed TEXT,
    errors           TEXT
);

CREATE TABLE IF NOT EXISTS reports (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path      TEXT NOT NULL,
    query_models   TEXT,
    generated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    session_id     INTEGER REFERENCES query_sessions(id),
    product_count  INTEGER,
    alert_count    INTEGER
);

-- 替代型号参考数据表
CREATE TABLE IF NOT EXISTS alternative_models (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    category        TEXT NOT NULL,
    model           TEXT NOT NULL,
    alt_model       TEXT NOT NULL,
    alt_name        TEXT NOT NULL,
    performance_pct INTEGER DEFAULT 95,
    price_ratio     REAL DEFAULT 1.0,
    notes           TEXT
);
"""

# 替代型号种子数据
ALT_MODELS_SEED = [
    ("GPU", "RTX 5090", "RTX 5080", "NVIDIA RTX 5080", 85, 0.65, "性能降低约15%，价格降低35%"),
    ("GPU", "RTX 5090", "RTX 4090", "NVIDIA RTX 4090", 80, 0.70, "上一代旗舰，库存充足"),
    ("GPU", "RTX 5090", "RX 9070 XT", "AMD RX 9070 XT", 75, 0.55, "AMD竞品，性价比优秀"),
    ("GPU", "RTX 5080", "RTX 5070 Ti", "NVIDIA RTX 5070 Ti", 80, 0.70, "中高端替代"),
    ("GPU", "RTX 5080", "RX 9070 XT", "AMD RX 9070 XT", 85, 0.75, "性能接近，价格更低"),
    ("GPU", "RTX 5080", "RTX 4090", "NVIDIA RTX 4090", 90, 0.90, "上一代旗舰，性能强劲"),
    ("CPU", "i9-14900K", "i7-14700K", "Intel i7-14700K", 80, 0.65, "8P+12E核，性价比高"),
    ("CPU", "i9-14900K", "Ryzen 9 9950X", "AMD Ryzen 9 9950X", 105, 1.10, "AMD旗舰，多核性能更强"),
    ("CPU", "i9-14900K", "Ultra 9 285K", "Intel Ultra 9 285K", 95, 1.00, "新一代平台"),
    ("CPU", "Ryzen 9 9950X3D", "Ryzen 9 9950X", "AMD Ryzen 9 9950X", 90, 0.85, "非3D缓存版本"),
    ("CPU", "Ryzen 9 9950X3D", "i9-14900K", "Intel i9-14900K", 85, 0.75, "Intel竞品"),
    ("CPU", "Ryzen 9 9950X3D", "Ryzen 7 9800X3D", "AMD Ryzen 7 9800X3D", 75, 0.60, "8核3D缓存版"),
    ("SSD", "Samsung 990 Pro 4TB", "WD Black SN850X 4TB", "WD Black SN850X 4TB", 95, 0.85, "同级别竞品"),
    ("SSD", "Samsung 990 Pro 4TB", "Samsung 990 Pro 2TB", "Samsung 990 Pro 2TB", 100, 0.55, "同系列2TB版"),
    ("SSD", "Samsung 990 Pro 4TB", "Crucial T700 4TB", "Crucial T700 4TB", 90, 0.90, "PCIe 5.0"),
    ("HDD", "ST24000NM002J", "WD Gold 24TB", "WD Gold 24TB", 100, 0.95, "同级别企业盘"),
    ("HDD", "ST24000NM002J", "ST20000NM007D", "Seagate Exos 20TB", 85, 0.80, "20TB企业盘"),
    ("HDD", "ST24000NM002J", "WD Red Pro 24TB", "WD Red Pro 24TB", 90, 0.85, "NAS优化"),
]


class SyncPriceDB:
    """同步SQLite数据库 - 用于价格历史存储和查询"""

    def __init__(self, db_path: str | Path = "data/price_history.db"):
        self.db_path = Path(db_path)
        self._conn: Optional[sqlite3.Connection] = None

    def connect(self) -> None:
        """连接数据库并初始化表结构"""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA_SQL)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")

        # 运行迁移
        cursor = self._conn.execute("SELECT MAX(version) FROM schema_version")
        row = cursor.fetchone()
        current_version = row[0] if row and row[0] else 0
        if current_version < SCHEMA_VERSION:
            self._conn.execute(
                "INSERT OR REPLACE INTO schema_version (version) VALUES (?)",
                (SCHEMA_VERSION,),
            )
            self._conn.commit()

        # 初始化替代型号数据
        self._seed_alternatives()
        logger.info("数据库已连接: %s", self.db_path)

    def _seed_alternatives(self) -> None:
        """初始化替代型号种子数据"""
        count = self._conn.execute(
            "SELECT COUNT(*) FROM alternative_models"
        ).fetchone()[0]
        if count == 0:
            self._conn.executemany(
                """INSERT INTO alternative_models
                   (category, model, alt_model, alt_name, performance_pct, price_ratio, notes)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                ALT_MODELS_SEED,
            )
            self._conn.commit()

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("数据库未连接，请先调用 connect()")
        return self._conn

    # --- 产品管理 ---

    def get_or_create_product(
        self, category: str, name: str, model: str,
        target_price: Optional[float] = None,
    ) -> int:
        """获取或创建产品记录，返回 product_id"""
        cursor = self.conn.execute(
            "SELECT id FROM products WHERE category=? AND model=?",
            (category, model),
        )
        row = cursor.fetchone()
        if row:
            # 更新名称和目标价
            self.conn.execute(
                """UPDATE products SET name=?, target_price=COALESCE(?, target_price),
                   updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                (name, target_price, row[0]),
            )
            self.conn.commit()
            return row[0]

        cursor = self.conn.execute(
            """INSERT INTO products (category, name, model, target_price)
               VALUES (?, ?, ?, ?)""",
            (category, name, model, target_price),
        )
        self.conn.commit()
        return cursor.lastrowid

    def get_product(self, model: str) -> Optional[dict]:
        """按型号模糊查找产品"""
        cursor = self.conn.execute(
            "SELECT * FROM products WHERE model LIKE ? OR name LIKE ? LIMIT 1",
            (f"%{model}%", f"%{model}%"),
        )
        row = cursor.fetchone()
        return dict(row) if row else None

    def list_products(self, category: Optional[str] = None) -> list[dict]:
        """列出产品，可按类别筛选"""
        if category:
            cursor = self.conn.execute(
                "SELECT * FROM products WHERE category=? ORDER BY priority",
                (category,),
            )
        else:
            cursor = self.conn.execute(
                "SELECT * FROM products ORDER BY category, priority"
            )
        return [dict(row) for row in cursor.fetchall()]

    # --- 价格记录 ---

    def insert_prices(self, records: list[dict]) -> int:
        """批量插入价格记录，返回插入数量"""
        count = 0
        for r in records:
            self.conn.execute(
                """INSERT INTO price_records
                   (product_id, platform, price, currency, stock_status,
                    shipping_info, url, raw_title, moq, delivery_time, collected_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    r["product_id"], r["platform"], r["price"],
                    r.get("currency", "USD"), r.get("stock_status", "unknown"),
                    r.get("shipping_info"), r.get("url"), r.get("raw_title"),
                    r.get("moq"), r.get("delivery_time"),
                    r.get("collected_at", datetime.now().isoformat()),
                ),
            )
            count += 1
        self.conn.commit()
        return count

    def get_latest_prices(self, product_id: int) -> dict[str, dict]:
        """获取某产品在各平台的最新价格 {platform: price_record}"""
        cursor = self.conn.execute(
            """SELECT pr.* FROM price_records pr
               INNER JOIN (
                   SELECT platform, MAX(collected_at) AS max_ts
                   FROM price_records WHERE product_id=? GROUP BY platform
               ) latest
               ON pr.platform=latest.platform AND pr.collected_at=latest.max_ts
               WHERE pr.product_id=?""",
            (product_id, product_id),
        )
        result = {}
        for row in cursor.fetchall():
            result[row["platform"]] = dict(row)
        return result

    def get_price_history(
        self, product_id: int, platform: Optional[str] = None, days: int = 180
    ) -> list[dict]:
        """获取价格历史记录"""
        since = (datetime.now() - timedelta(days=days)).isoformat()
        if platform:
            cursor = self.conn.execute(
                """SELECT collected_at, price, currency, platform, stock_status
                   FROM price_records
                   WHERE product_id=? AND platform=? AND collected_at >= ?
                   ORDER BY collected_at ASC""",
                (product_id, platform, since),
            )
        else:
            cursor = self.conn.execute(
                """SELECT collected_at, price, currency, platform, stock_status
                   FROM price_records
                   WHERE product_id=? AND collected_at >= ?
                   ORDER BY collected_at ASC""",
                (product_id, since),
            )
        return [dict(row) for row in cursor.fetchall()]

    def get_lowest_price(self, product_id: int, days: int = 180) -> Optional[float]:
        """获取指定天数内的最低价格"""
        since = (datetime.now() - timedelta(days=days)).isoformat()
        cursor = self.conn.execute(
            """SELECT MIN(price) FROM price_records
               WHERE product_id=? AND collected_at >= ?""",
            (product_id, since),
        )
        row = cursor.fetchone()
        return row[0] if row and row[0] else None

    def get_price_stats(
        self, product_id: int, days: int = 30
    ) -> dict:
        """获取价格统计信息: 最高/最低/平均/标准差"""
        since = (datetime.now() - timedelta(days=days)).isoformat()
        cursor = self.conn.execute(
            """SELECT MIN(price) as min_p, MAX(price) as max_p,
                      AVG(price) as avg_p, COUNT(*) as cnt
               FROM price_records
               WHERE product_id=? AND collected_at >= ?""",
            (product_id, since),
        )
        row = cursor.fetchone()
        if not row or not row["cnt"]:
            return {"min": None, "max": None, "avg": None, "count": 0}
        return {"min": row["min_p"], "max": row["max_p"], "avg": row["avg_p"], "count": row["cnt"]}

    # --- 查询会话 ---

    def start_session(self, models: list[str]) -> int:
        cursor = self.conn.execute(
            "INSERT INTO query_sessions (query_models, status) VALUES (?, 'running')",
            (",".join(models),),
        )
        self.conn.commit()
        return cursor.lastrowid

    def complete_session(self, session_id: int, stats: dict) -> None:
        self.conn.execute(
            """UPDATE query_sessions SET completed_at=CURRENT_TIMESTAMP,
               status=?, total_results=?, platforms_ok=?, platforms_failed=?,
               errors=? WHERE id=?""",
            (
                stats.get("status", "completed"),
                stats.get("total_results", 0),
                json.dumps(stats.get("platforms_ok", [])),
                json.dumps(stats.get("platforms_failed", [])),
                json.dumps(stats.get("errors", [])),
                session_id,
            ),
        )
        self.conn.commit()

    def record_report(
        self, file_path: str, models: list[str],
        session_id: int, product_count: int, alert_count: int,
    ) -> int:
        cursor = self.conn.execute(
            """INSERT INTO reports (file_path, query_models, session_id,
                                    product_count, alert_count)
               VALUES (?, ?, ?, ?, ?)""",
            (file_path, ",".join(models), session_id, product_count, alert_count),
        )
        self.conn.commit()
        return cursor.lastrowid

    # --- 替代型号 ---

    def get_alternatives(self, model: str, limit: int = 3) -> list[dict]:
        """查询某型号的替代产品"""
        cursor = self.conn.execute(
            """SELECT * FROM alternative_models
               WHERE model LIKE ? OR alt_model LIKE ?
               LIMIT ?""",
            (f"%{model}%", f"%{model}%", limit),
        )
        return [dict(row) for row in cursor.fetchall()]

    def get_alternatives_by_category(
        self, category: str, exclude_model: str, limit: int = 5
    ) -> list[dict]:
        """按类别查找替代品"""
        cursor = self.conn.execute(
            """SELECT * FROM alternative_models
               WHERE category=? AND model != ?
               ORDER BY performance_pct DESC
               LIMIT ?""",
            (category, exclude_model, limit),
        )
        return [dict(row) for row in cursor.fetchall()]
