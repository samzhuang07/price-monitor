"""CLI entry point — click command group for the price monitor."""

from __future__ import annotations

import asyncio
import logging
import sys
from datetime import datetime
from pathlib import Path

import click

from price_monitor import __version__
from price_monitor.config import (
    Watchlist,
    WatchlistItem,
    get_settings,
    get_watchlist,
    load_settings,
    load_watchlist,
    reload_settings,
    save_watchlist,
)
from price_monitor.database import PriceDatabase
from price_monitor.models import PriceResult, ScrapeSessionStats
from price_monitor.scraper import (
    _import_scrapers,
    create_scrapers,
    get_available_platforms,
)
from price_monitor.scraper.utils import RateLimiter
from price_monitor.utils.logging import setup_logging
from price_monitor.utils.network import create_async_client

logger = logging.getLogger(__name__)


def _run_async(coro):
    """Helper: run an async coroutine from a sync click command."""
    return asyncio.run(coro)


@click.group()
@click.version_option(__version__, prog_name="price-monitor")
@click.pass_context
def cli(ctx: click.Context):
    """Price Monitor — GPU/CPU/HDD/SSD 多平台价格监控系统.

    自动抓取阿里巴巴、华强北、Newegg、京东国际、亚马逊等平台的
    电子元器件价格，生成日报和分析报告。
    """
    ctx.ensure_object(dict)


# ---- Top-level commands ----

@cli.command()
@click.option("--products", "-p", multiple=True, metavar="MODEL",
              help="Only scrape products matching MODEL (substring match)")
@click.option("--platforms", "-P", multiple=True, metavar="PLATFORM",
              help="Only use specific platforms (e.g. newegg, amazon)")
@click.option("--dry-run", is_flag=True, help="Scrape but don't save to database")
@click.option("--verbose", "-v", is_flag=True, help="Show debug logs")
def scrape(products: tuple, platforms: tuple, dry_run: bool, verbose: bool):
    """运行价格抓取，获取所有监控产品的最新价格."""

    settings = reload_settings()
    setup_logging(
        log_level="DEBUG" if verbose else settings.logging.level,
        log_file=settings.logging.file,
        max_bytes=settings.logging.max_bytes,
        backup_count=settings.logging.backup_count,
    )

    _import_scrapers()
    available = get_available_platforms()
    if not available:
        click.echo("错误: 没有可用的平台爬虫。请检查依赖安装。", err=True)
        sys.exit(1)

    chosen_platforms = list(platforms) if platforms else available
    invalid = set(chosen_platforms) - set(available)
    if invalid:
        click.echo(f"错误: 未知平台 {invalid}。可用: {available}", err=True)
        sys.exit(1)

    _run_async(_scrape_impl(products, chosen_platforms, dry_run, settings))


async def _scrape_impl(
    product_filters: tuple,
    platform_names: list[str],
    dry_run: bool,
    settings,
):
    db = PriceDatabase()
    await db.connect()

    try:
        # Sync products from watchlist
        wl = get_watchlist()
        watchlist_dicts = [
            {
                "category": item.category,
                "name": item.name,
                "model": item.model,
                "target_price": item.target_price,
                "priority": item.priority,
                "enabled": item.enabled,
            }
            for item in wl.products
        ]

        # Filter by product if requested
        if product_filters:
            watchlist_dicts = [
                p for p in watchlist_dicts
                if any(f.lower() in p["model"].lower() for f in product_filters)
            ]

        if not watchlist_dicts:
            click.echo("没有匹配的监控产品。")
            return

        product_ids = await db.sync_products(watchlist_dicts)
        products = await db.list_products(enabled_only=True)
        if product_filters:
            filter_lower = [f.lower() for f in product_filters]
            products = [
                p for p in products
                if any(f in p["model"].lower() for f in filter_lower)
            ]

        click.echo(f"\n开始抓取: {len(products)} 个产品 × {len(platform_names)} 个平台\n")

        # Setup
        client = create_async_client(settings)
        scrapers = create_scrapers(platform_names, settings, client)
        rate_limiter = RateLimiter(
            min_delay=settings.rate_limit.min_delay,
            max_delay=settings.rate_limit.max_delay,
            per_domain=settings.rate_limit.per_domain,
        )

        session_id = await db.start_session()
        all_results: list[PriceResult] = []
        stats = ScrapeSessionStats()
        stats.products_count = len(products)

        try:
            from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
            from rich.console import Console

            console = Console()
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
                console=console,
            ) as progress:
                total_tasks = len(products) * len(scrapers)
                task = progress.add_task("抓取进度", total=total_tasks)

                for product in products:
                    for scraper in scrapers:
                        desc = f"[{scraper.platform_name}] {product['model']}"
                        try:
                            await rate_limiter.acquire(scraper.platform_name)
                            results = await scraper.safe_search(product["model"])
                            for r in results:
                                r.product_id = product["id"]
                            all_results.extend(results)
                            stats.total_results += len(results)
                            if results:
                                stats.platforms_ok.append(scraper.platform_name)
                        except Exception as exc:
                            logger.error("Unexpected error: %s", exc)
                            stats.platforms_failed.append(scraper.platform_name)
                            stats.errors.append(str(exc))
                        progress.update(task, advance=1, description=desc)

            # Deduplicate platforms_ok
            stats.platforms_ok = list(set(stats.platforms_ok))
            stats.platforms_failed = list(set(stats.platforms_failed))

            if not dry_run:
                count = await db.insert_prices(all_results)
                click.echo(f"\n已保存 {count} 条价格记录到数据库")
            else:
                click.echo(f"\n[Dry run] 略过数据库保存，共获取 {len(all_results)} 条价格结果")

            await db.complete_session(session_id, stats)

        finally:
            for s in scrapers:
                await s.close()
            await client.aclose()

        click.echo(
            f"抓取完成: 成功平台 {stats.platforms_ok}, "
            f"失败平台 {stats.platforms_failed}"
        )

    finally:
        await db.close()


@cli.command()
@click.option("--output", "-o", type=click.Path(), help="HTML 报告输出路径")
@click.option("--console-only", is_flag=True, help="仅输出终端摘要，不生成 HTML")
def report(output: str | None, console_only: bool):
    """根据最新抓取数据生成价格日报."""

    settings = get_settings()
    setup_logging(level=settings.logging.level, log_file=settings.logging.file)

    _run_async(_report_impl(output, console_only, settings))


async def _report_impl(output: str | None, console_only: bool, settings):
    from price_monitor.report.generator import ReportGenerator

    db = PriceDatabase()
    await db.connect()

    try:
        gen = ReportGenerator(db, settings)

        # Console summary always
        console_output = await gen.generate_console_summary()
        click.echo(console_output)

        if not console_only:
            out_path = Path(output) if output else None
            report_path = await gen.generate(output_path=out_path)
            click.echo(f"HTML 报告已生成: {report_path}")
    finally:
        await db.close()


@cli.command()
@click.option("--output", "-o", type=click.Path(), help="HTML 报告输出路径")
def pipeline(output: str | None):
    """一键运行完整流程：抓取价格 → 生成报告."""

    settings = reload_settings()
    setup_logging(level=settings.logging.level, log_file=settings.logging.file)

    _import_scrapers()

    _run_async(_pipeline_impl(output, settings))


async def _pipeline_impl(output: str | None, settings):
    from price_monitor.report.generator import ReportGenerator

    db = PriceDatabase()
    await db.connect()

    try:
        wl = get_watchlist()
        watchlist_dicts = [
            {
                "category": item.category, "name": item.name, "model": item.model,
                "target_price": item.target_price, "priority": item.priority,
                "enabled": item.enabled,
            }
            for item in wl.products
        ]
        await db.sync_products(watchlist_dicts)
        products = await db.list_products(enabled_only=True)

        client = create_async_client(settings)
        scrapers = create_scrapers(None, settings, client)
        rate_limiter = RateLimiter(
            min_delay=settings.rate_limit.min_delay,
            max_delay=settings.rate_limit.max_delay,
            per_domain=settings.rate_limit.per_domain,
        )

        session_id = await db.start_session()
        all_results: list[PriceResult] = []
        stats = ScrapeSessionStats(products_count=len(products))

        try:
            click.echo(f"\n抓取 {len(products)} 个产品 × {len(scrapers)} 个平台...\n")
            for product in products:
                for scraper in scrapers:
                    try:
                        await rate_limiter.acquire(scraper.platform_name)
                        results = await scraper.safe_search(product["model"])
                        for r in results:
                            r.product_id = product["id"]
                        all_results.extend(results)
                        stats.total_results += len(results)
                        if results:
                            stats.platforms_ok.append(scraper.platform_name)
                        click.echo(
                            f"  [{scraper.platform_name}] {product['model']}: "
                            f"{len(results)} 结果"
                        )
                    except Exception as exc:
                        logger.error("%s: %s", scraper.platform_name, exc)
                        stats.platforms_failed.append(scraper.platform_name)
                        stats.errors.append(str(exc))

            stats.platforms_ok = list(set(stats.platforms_ok))
            stats.platforms_failed = list(set(stats.platforms_failed))

            count = await db.insert_prices(all_results)
            click.echo(f"\n保存 {count} 条价格记录")
            await db.complete_session(session_id, stats)

        finally:
            for s in scrapers:
                await s.close()
            await client.aclose()

        # Generate report
        gen = ReportGenerator(db, settings)
        console_output = await gen.generate_console_summary()
        click.echo(console_output)

        out_path = Path(output) if output else None
        report_path = await gen.generate(session_id=session_id, output_path=out_path)
        click.echo(f"HTML 报告: {report_path}")

    finally:
        await db.close()


@cli.command()
@click.option("--model", "-m", required=True, help="产品型号")
@click.option("--platform", "-P", help="限定平台")
@click.option("--days", "-d", default=30, help="历史天数 (默认30)")
def history(model: str, platform: str | None, days: int):
    """查看某产品的价格历史记录."""

    settings = get_settings()
    setup_logging(level=settings.logging.level, log_file=settings.logging.file)

    _run_async(_history_impl(model, platform, days))


async def _history_impl(model: str, platform: str | None, days: int):
    db = PriceDatabase()
    await db.connect()

    try:
        from rich.console import Console
        from rich.table import Table

        products = await db.list_products(enabled_only=False)
        matched = [p for p in products if model.lower() in p["model"].lower()]

        if not matched:
            click.echo(f"未找到匹配 '{model}' 的产品。")
            return

        product = matched[0]
        console = Console()

        platforms = [platform] if platform else ["newegg", "amazon", "alibaba", "global_jd", "hqb"]
        for plat in platforms:
            history = await db.get_price_history(product["id"], plat, days)
            if not history:
                continue

            click.echo(f"\n[{plat}] {product['name']} ({product['model']})")
            table = Table(show_header=True)
            table.add_column("日期")
            table.add_column("价格")
            table.add_column("库存")

            for h in history:
                table.add_row(
                    h["collected_at"][:10] if h["collected_at"] else "?",
                    f"{'¥' if h.get('currency') == 'CNY' else '$'}{h['price']:.2f}",
                    h.get("stock_status", "?"),
                )

            console.print(table)

    finally:
        await db.close()


# ---- Watchlist management ----

@cli.group()
def watchlist():
    """管理产品监控列表."""


@watchlist.command("list")
def watchlist_list():
    """列出所有监控产品."""
    wl = load_watchlist()
    if not wl.products:
        click.echo("监控列表为空。使用 'watchlist add' 添加产品。")
        return

    from rich.console import Console
    from rich.table import Table

    console = Console()
    table = Table(title="监控产品列表", show_lines=False)
    table.add_column("序号")
    table.add_column("类别")
    table.add_column("名称")
    table.add_column("型号", style="cyan")
    table.add_column("目标价", justify="right")
    table.add_column("优先级", justify="center")
    table.add_column("状态")

    for i, item in enumerate(wl.products):
        priority_color = (
            "red" if item.priority <= 2
            else "yellow" if item.priority <= 4
            else "dim"
        )
        table.add_row(
            str(i),
            item.category,
            item.name,
            item.model,
            f"¥{item.target_price:,.0f}" if item.target_price else "—",
            f"[{priority_color}]{item.priority}[/{priority_color}]",
            "[green]启用[/green]" if item.enabled else "[dim]禁用[/dim]",
        )

    console.print(table)
    click.echo(f"\n共 {len(wl.products)} 个产品")


@watchlist.command("add")
@click.option("--category", "-c", required=True, type=click.Choice(["GPU", "CPU", "HDD", "SSD"]))
@click.option("--name", "-n", required=True, help="产品名称")
@click.option("--model", "-m", required=True, help="搜索型号")
@click.option("--target-price", "-t", type=float, help="目标采购价")
@click.option("--priority", "-p", type=int, default=5, help="优先级 1-10")
def watchlist_add(category: str, name: str, model: str, target_price: float | None,
                  priority: int):
    """添加产品到监控列表."""
    wl = load_watchlist()

    existing = [p for p in wl.products if p.category == category and p.model == model]
    if existing:
        click.echo(f"产品 {category}/{model} 已存在。使用 'watchlist remove' 先删除。")
        return

    item = WatchlistItem(
        category=category,
        name=name,
        model=model,
        target_price=target_price,
        priority=max(1, min(10, priority)),
    )
    wl.products.append(item)
    save_watchlist(wl)
    click.echo(f"已添加: [{category}] {name} ({model})")


@watchlist.command("remove")
@click.argument("index", type=int)
def watchlist_remove(index: int):
    """按序号删除产品 (使用 'watchlist list' 查看序号)."""
    wl = load_watchlist()
    if index < 0 or index >= len(wl.products):
        click.echo(f"无效序号: {index}。有效范围: 0-{len(wl.products) - 1}")
        return

    removed = wl.products.pop(index)
    save_watchlist(wl)
    click.echo(f"已删除: [{removed.category}] {removed.name} ({removed.model})")


@watchlist.command("toggle")
@click.argument("index", type=int)
def watchlist_toggle(index: int):
    """启用/禁用某个监控产品."""
    wl = load_watchlist()
    if index < 0 or index >= len(wl.products):
        click.echo(f"无效序号: {index}。有效范围: 0-{len(wl.products) - 1}")
        return

    item = wl.products[index]
    item.enabled = not item.enabled
    save_watchlist(wl)
    status = "启用" if item.enabled else "禁用"
    click.echo(f"[{item.category}] {item.name}: 已{status}")


@watchlist.command("update-target")
@click.argument("index", type=int)
@click.argument("price", type=float)
def watchlist_update_target(index: int, price: float):
    """更新产品的目标价格."""
    wl = load_watchlist()
    if index < 0 or index >= len(wl.products):
        click.echo(f"无效序号: {index}。有效范围: 0-{len(wl.products) - 1}")
        return

    item = wl.products[index]
    old = item.target_price
    item.target_price = price
    save_watchlist(wl)
    click.echo(f"[{item.category}] {item.name}: 目标价 {old} → {price}")


# ---- Cron / Scheduling ----

@cli.command()
@click.argument("action", type=click.Choice(["install", "remove", "show"]))
def cron(action: str):
    """管理 macOS launchd 定时任务 (install/remove/show)."""
    import platform

    if platform.system() != "Darwin":
        click.echo("cron 命令仅支持 macOS (launchd)。Linux 请手动配置 crontab。")
        return

    plist_name = "com.price-monitor.daily"
    plist_path = Path.home() / f"Library/LaunchAgents/{plist_name}.plist"
    script_path = (Path(__file__).parent.parent.parent / "scripts" / "run_daily.sh").resolve()

    if action == "install":
        if not script_path.exists():
            click.echo(f"脚本不存在: {script_path}")
            return

        plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{plist_name}</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>{script_path}</string>
    </array>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>9</integer>
        <key>Minute</key>
        <integer>0</integer>
    </dict>
    <key>StandardOutPath</key>
    <string>{Path.home()}/Library/Logs/{plist_name}.log</string>
    <key>StandardErrorPath</key>
    <string>{Path.home()}/Library/Logs/{plist_name}.err</string>
    <key>WorkingDirectory</key>
    <string>{Path(__file__).parent.parent.parent.resolve()}</string>
</dict>
</plist>"""
        plist_path.parent.mkdir(parents=True, exist_ok=True)
        plist_path.write_text(plist_content)

        import subprocess
        subprocess.run(["launchctl", "load", str(plist_path)], check=False)
        click.echo(f"定时任务已安装: 每天上午 9:00 运行\n  plist: {plist_path}")

    elif action == "remove":
        import subprocess
        subprocess.run(["launchctl", "unload", str(plist_path)], check=False)
        if plist_path.exists():
            plist_path.unlink()
        click.echo("定时任务已移除")

    elif action == "show":
        import subprocess
        result = subprocess.run(
            ["launchctl", "list", plist_name], capture_output=True, text=True
        )
        click.echo(result.stdout if result.stdout else "未找到定时任务")


# ---- Info commands ----

@cli.command()
def platforms():
    """列出所有支持的平台及爬虫状态."""
    _import_scrapers()
    available = get_available_platforms()
    click.echo("已注册的平台爬虫:")
    for p in available:
        click.echo(f"  - {p}")


def main():
    """Entry point for console_scripts."""
    cli()


if __name__ == "__main__":
    main()
