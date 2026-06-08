"""Report generator — queries database, computes trends, renders HTML + console output."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from jinja2 import Environment, FileSystemLoader

from price_monitor.config import Settings, get_settings
from price_monitor.database import PriceDatabase
from price_monitor.models import DailyAlert
from price_monitor.report.charts import build_chart_config

logger = logging.getLogger(__name__)

TEMPLATE_DIR = Path(__file__).parent / "templates"


class ReportGenerator:
    """Assembles daily reports from scraped price data."""

    def __init__(self, db: PriceDatabase, settings: Optional[Settings] = None):
        self.db = db
        self.settings = settings or get_settings()
        self._jinja = Environment(
            loader=FileSystemLoader(str(TEMPLATE_DIR)),
            autoescape=True,
        )

    async def generate(
        self,
        session_id: Optional[int] = None,
        output_path: Optional[Path] = None,
    ) -> Path:
        """Generate the full HTML report. Returns the output file path."""
        now = datetime.now()

        # 1. Gather data
        products = await self.db.list_products(enabled_only=True)
        product_ids = [p["id"] for p in products]
        latest = await self.db.get_latest_prices(product_ids)

        # 2. Build alerts and category groupings
        alerts = await self._build_alerts(products, latest)
        categories = await self._build_categories(products, latest)
        platforms_all = self._collect_platforms(latest)

        # 3. Render
        template = self._jinja.get_template("daily_report.html.j2")
        html = template.render(
            report_date=now.strftime("%Y-%m-%d"),
            generated_at=now.strftime("%Y-%m-%d %H:%M:%S"),
            total_products=len(products),
            alerts=[a.model_dump() for a in alerts],
            categories=categories,
            platforms_checked=sorted(platforms_all),
            platforms_failed=[],  # Populated by CLI after scraping
            history_days=self.settings.report.history_days,
        )

        # 4. Write
        if output_path is None:
            output_path = Path(self.settings.report.output_dir)
            output_path.mkdir(parents=True, exist_ok=True)
            output_path = output_path / f"daily_report_{now.strftime('%Y-%m-%d')}.html"

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(html, encoding="utf-8")
        logger.info("Report written: %s", output_path)

        # 5. Record in DB
        await self.db.record_report(
            str(output_path), session_id or 0,
            len(products), len(alerts),
        )

        return output_path

    async def _build_alerts(
        self, products: list[dict], latest: dict[int, list[dict]],
    ) -> list[DailyAlert]:
        """Scan all products for actionable alerts."""
        alerts: list[DailyAlert] = []
        history_days = self.settings.report.history_days

        for p in products:
            pid = p["id"]
            prices = latest.get(pid, [])
            if not prices:
                continue

            target = p.get("target_price")
            best = min(prices, key=lambda r: r["price"])
            best_price = best["price"]

            # Alert: below target price
            if target and best_price <= target:
                alerts.append(DailyAlert(
                    level="danger",
                    category=p["category"],
                    model=p["model"],
                    name=p["name"],
                    message=f"当前最低价 ¥{best_price:.0f} 低于目标价 ¥{target:.0f}，建议立即采购！",
                    platform=best["platform"],
                    current_price=best_price,
                    target_price=target,
                ))

            # Alert: new 30-day low
            lowest_30d = await self.db.get_lowest_price_30d(pid)
            if lowest_30d is not None and best_price <= lowest_30d * 0.995:
                alerts.append(DailyAlert(
                    level="info",
                    category=p["category"],
                    model=p["model"],
                    name=p["name"],
                    message=f"创30天新低！当前 ¥{best_price:.0f} (之前最低 ¥{lowest_30d:.0f})",
                    platform=best["platform"],
                    current_price=best_price,
                ))

            # Alert: stock changes
            for r in prices:
                prev = await self.db.get_previous_price(pid, r["platform"])
                if prev and r.get("stock_status") != prev.get("stock_status"):
                    if r.get("stock_status") == "out_of_stock":
                        alerts.append(DailyAlert(
                            level="warning",
                            category=p["category"],
                            model=p["model"],
                            name=p["name"],
                            message=f"{r['platform']} 已售罄！",
                            platform=r["platform"],
                        ))
                    elif prev.get("stock_status") == "out_of_stock" and r.get("stock_status") == "in_stock":
                        alerts.append(DailyAlert(
                            level="info",
                            category=p["category"],
                            model=p["model"],
                            name=p["name"],
                            message=f"{r['platform']} 已补货，可以购买",
                            platform=r["platform"],
                        ))

        return alerts

    async def _build_categories(
        self, products: list[dict], latest: dict[int, list[dict]],
    ) -> dict[str, list[dict]]:
        """Build category-grouped product summaries for the template."""
        history_days = self.settings.report.history_days
        categories: dict[str, list[dict]] = {}

        for p in products:
            pid = p["id"]
            prices = latest.get(pid, [])
            row = {
                "product_id": pid,
                "category": p["category"],
                "name": p["name"],
                "model": p["model"],
                "priority": p["priority"],
                "target_price": p.get("target_price"),
                "best_price": None,
                "best_platform": None,
                "below_target": False,
                "max_change_pct": None,
                "lowest_30d": None,
                "worst_stock": "unknown",
                "stock_summary": "",
                "chart_config": None,
            }

            if prices:
                best = min(prices, key=lambda r: r["price"])
                row["best_price"] = best["price"]
                row["best_platform"] = best["platform"]
                target = p.get("target_price")
                if target:
                    row["below_target"] = best["price"] <= target

                # Stock summary
                stocks = [r.get("stock_status", "unknown") for r in prices]
                if "in_stock" in stocks:
                    row["stock_summary"] = "有货"
                    row["worst_stock"] = "in_stock"
                elif "limited" in stocks:
                    row["stock_summary"] = "限量"
                    row["worst_stock"] = "limited"
                elif all(s == "out_of_stock" for s in stocks):
                    row["stock_summary"] = "缺货"
                    row["worst_stock"] = "out_of_stock"
                else:
                    row["stock_summary"] = "未知"
                    row["worst_stock"] = "unknown"

                # Max price change across platforms
                changes = []
                for r in prices:
                    prev = await self.db.get_previous_price(pid, r["platform"])
                    if prev and prev.get("price"):
                        pct = (r["price"] - prev["price"]) / prev["price"] * 100
                        changes.append(pct)
                if changes:
                    row["max_change_pct"] = max(changes, key=abs)

                # 30-day low
                row["lowest_30d"] = await self.db.get_lowest_price_30d(pid)

                # Chart config
                platform_series = {}
                platforms_seen = set()
                for r in prices:
                    plat = r["platform"]
                    platforms_seen.add(plat)
                for plat in sorted(platforms_seen):
                    history = await self.db.get_price_history(pid, plat, history_days)
                    platform_series[plat] = [
                        (h["collected_at"], h["price"]) for h in history
                    ]
                if platform_series:
                    row["chart_config"] = build_chart_config(
                        p["name"], platform_series, row["target_price"]
                    )

            categories.setdefault(p["category"], []).append(row)

        return categories

    async def generate_console_summary(self) -> str:
        """Return a Rich-table console summary of the latest data."""
        from rich.console import Console
        from rich.table import Table
        from rich.panel import Panel
        from io import StringIO

        products = await self.db.list_products(enabled_only=True)
        product_ids = [p["id"] for p in products]
        latest = await self.db.get_latest_prices(product_ids)
        alerts = await self._build_alerts(products, latest)

        output = StringIO()
        console = Console(file=output, width=140, force_terminal=True)

        console.print()
        console.print(
            Panel.fit(
                f"[bold]价格监控日报[/bold] — {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                border_style="blue",
            )
        )

        if alerts:
            console.print("\n[bold red]告警信息:[/bold red]")
            for a in alerts:
                icon = {"danger": "🔴", "warning": "🟡", "info": "🔵"}.get(a.level, "⚪")
                console.print(f"  {icon} [{a.level}][{a.category}] {a.message}")

        table = Table(title="产品价格概览", show_lines=False)
        table.add_column("类别", style="dim")
        table.add_column("产品")
        table.add_column("型号", style="cyan")
        table.add_column("目标价", justify="right")
        table.add_column("最优价", justify="right")
        table.add_column("平台")
        table.add_column("库存")
        table.add_column("趋势")

        for p in products:
            pid = p["id"]
            prices = latest.get(pid, [])
            if not prices:
                table.add_row(
                    p["category"], p["name"], p["model"],
                    f"¥{p['target_price']:.0f}" if p.get("target_price") else "—",
                    "—", "—", "—", "—",
                )
                continue

            best = min(prices, key=lambda r: r["price"])
            target = p.get("target_price")
            best_str = f"[bold green]¥{best['price']:.0f}[/bold green]" if (
                target and best["price"] <= target
            ) else f"¥{best['price']:.0f}"

            stocks = [r.get("stock_status", "?") for r in prices]
            stock_str = "有货" if "in_stock" in stocks else ("缺货" if all(
                s == "out_of_stock" for s in stocks) else "—")

            table.add_row(
                p["category"], p["name"], p["model"],
                f"¥{target:.0f}" if target else "—",
                best_str,
                best["platform"],
                stock_str,
                self._trend_icon(prices, pid),
            )

        console.print(table)
        console.print(f"\n[dim]共 {len(products)} 个产品，{len(alerts)} 条告警[/dim]\n")

        return output.getvalue()

    def _trend_icon(self, prices: list[dict], pid: int) -> str:
        """Simple trend indicator (synchronous approximation)."""
        platforms = set(r["platform"] for r in prices)
        if not platforms:
            return "—"
        # Without async DB call here, just show platform count
        return f"{len(platforms)}平台"
