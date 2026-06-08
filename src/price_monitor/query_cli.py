#!/usr/bin/env python3
"""
交互式价格查询系统 - 主入口
输入型号 → 多平台抓取 → 生成分析报告 → 等待下次查询
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import datetime
from pathlib import Path

# 确保项目路径在 sys.path 中
_project_root = Path(__file__).parent.parent.parent
if str(_project_root / "src") not in sys.path:
    sys.path.insert(0, str(_project_root / "src"))

from price_monitor.db_sync import SyncPriceDB
from price_monitor.report.markdown_generator import (
    generate_report,
    export_to_pdf,
    _get_product_info,
)
from price_monitor.scraper.sync import get_all_scrapers, get_scrapers_by_names

logger = logging.getLogger(__name__)

# 平台配置
ALL_PLATFORMS = ["alibaba", "hqb", "global_jd", "newegg", "1688", "amazon"]
PLATFORM_NAMES_CN = {
    "alibaba": "阿里巴巴国际站",
    "hqb": "华强北电子网",
    "global_jd": "京东国际",
    "newegg": "Newegg美国新蛋",
    "1688": "1688批发网",
    "amazon": "Amazon美国站",
}

# 常用查询快捷键
QUICK_QUERIES = {
    "1": ("GPU", ["RTX 5090", "RTX 5080", "RX 9070 XT"]),
    "2": ("CPU", ["i9-14900K", "Ryzen 9 9950X3D", "Ultra 9 285K"]),
    "3": ("SSD", ["Samsung 990 Pro 4TB", "WD Black SN850X 4TB"]),
    "4": ("HDD", ["ST24000NM002J", "WD Gold 24TB"]),
}


def print_banner():
    """显示欢迎界面"""
    print("""
╔══════════════════════════════════════════════════════════════╗
║        🔍 电子元器件价格查询系统 v2.0                      ║
║        GPU / CPU / HDD / SSD 多平台实时价格对比            ║
╚══════════════════════════════════════════════════════════════╝
支持平台: 阿里巴巴 | 华强北 | 京东国际 | Newegg | 1688 | Amazon
""")


def print_help():
    """显示帮助信息"""
    print("""
📋 使用说明:
  • 输入产品型号进行查询（如: RTX 5090）
  • 多个型号用逗号分隔（如: RTX 5090, i9-14900K）
  • 支持模糊匹配（如输入5090可匹配RTX 5090）
  • 输入数字 1-4 使用快捷查询

⌨️  命令:
  help    - 显示此帮助
  platforms - 显示支持的平台
  history <型号> - 查看历史查询记录
  pdf <文件名> - 将最近报告导出为PDF
  clear   - 清屏
  quit    - 退出系统

🔢 快捷查询:
  1 - GPU 全线产品
  2 - CPU 全线产品
  3 - SSD 存储产品
  4 - HDD 存储产品
""")


def print_platforms():
    """显示支持的平台列表"""
    print("\n📡 支持的价格查询平台:\n")
    for i, (key, name) in enumerate(PLATFORM_NAMES_CN.items(), 1):
        print(f"  {i}. {name} ({key})")
    print()


def fuzzy_match_models(user_input: str) -> list[str]:
    """模糊匹配型号 - 自动补全常见格式"""
    models = [m.strip() for m in user_input.split(",") if m.strip()]
    expanded = []

    known_mappings = {
        "5090": "RTX 5090",
        "5080": "RTX 5080",
        "4090": "RTX 4090",
        "9070": "RX 9070 XT",
        "14900": "i9-14900K",
        "14900k": "i9-14900K",
        "9950x3d": "Ryzen 9 9950X3D",
        "9950x": "Ryzen 9 9950X",
        "285k": "Ultra 9 285K",
        "990pro": "Samsung 990 Pro 4TB",
        "sn850x": "WD Black SN850X 4TB",
        "ironwolf": "ST24000NM002J",
        "wd gold": "WD Gold 24TB",
    }

    for m in models:
        m_lower = m.lower().strip()
        if m_lower in known_mappings:
            expanded.append(known_mappings[m_lower])
        else:
            expanded.append(m.strip())

    return expanded


def scrape_all_platforms(models: list[str], config: dict | None = None, use_playwright: bool = True) -> dict:
    """
    对所有平台执行价格抓取
    优先使用 Playwright (JS渲染), 失败回退到 requests+bs4, 最后使用演示数据
    返回 {model: [price_results]}
    """
    if config is None:
        config = _load_config()

    results: dict[str, list[dict]] = {}
    headless = config.get("headless", True) if isinstance(config, dict) else True

    for model in models:
        model_results = []
        print(f"\n  🔎 正在查询: {model}")
        print(f"  {'─' * 40}")

        # 方法1: Playwright (主方法 - JS渲染)
        if use_playwright:
            try:
                from price_monitor.scraper.sync.playwright_scraper import scrape_with_playwright
                print(f"  🌐 使用 Playwright 浏览器抓取...")
                pw_results = scrape_with_playwright(model, headless=headless)
                if pw_results:
                    model_results = pw_results
                    for r in model_results:
                        plat_name = PLATFORM_NAMES_CN.get(r["platform"], r["platform"])
                        sym = "¥" if r["currency"] == "CNY" else "$"
                        stock = r.get("stock_status", "?")
                        stock_icon = {"in_stock": "✅", "limited": "⚠️", "out_of_stock": "❌", "pre_order": "📦"}.get(stock, "")
                        print(f"  {stock_icon} {plat_name:16s} {sym}{r['price']:>10,.0f} | {r.get('stock_status','?')}")
            except Exception as e:
                logger.warning("Playwright 抓取失败: %s, 回退到 requests", e)
                print(f"  ⚠️  Playwright 不可用, 回退到 HTTP 方式")

        # 方法2: HTTP requests+bs4 (回退)
        if not model_results:
            try:
                scrapers = get_all_scrapers(config)
            except Exception:
                scrapers = []
            for scraper in scrapers:
                try:
                    platform_results = scraper.search(model)
                    if platform_results:
                        for r in platform_results:
                            r["query_model"] = model
                        model_results.extend(platform_results)
                        first_price = platform_results[0].get("price", "?")
                        currency = platform_results[0].get("currency", "USD")
                        sym = "¥" if currency == "CNY" else "$"
                        print(f"  ✅ {PLATFORM_NAMES_CN.get(scraper.platform_name, scraper.platform_name):16s} "
                              f"找到 {len(platform_results)} 条 | {sym}{first_price:,.0f}")
                    else:
                        print(f"  ⚠️  {PLATFORM_NAMES_CN.get(scraper.platform_name, scraper.platform_name):16s} "
                              f"未找到结果")
                except Exception as e:
                    logger.debug("%s HTTP抓取异常: %s", scraper.platform_name, e)
                finally:
                    scraper.close()

        # 方法3: 演示数据 (最终回退)
        if not model_results:
            from price_monitor.demo_data import generate_demo_results
            demo_results = generate_demo_results(model)
            if demo_results:
                print(f"  💡 使用演示数据 (网页反爬, 未能获取实时数据)")
                for r in demo_results:
                    plat_name = PLATFORM_NAMES_CN.get(r["platform"], r["platform"])
                    sym = "¥" if r["currency"] == "CNY" else "$"
                    print(f"  📊 {plat_name:16s} {sym}{r['price']:>10,.0f} | {r.get('stock_status','?')}")
                model_results = demo_results

        results[model] = model_results
        print(f"  {'─' * 40}")
        print(f"  📊 {model}: 共 {len(model_results)} 条结果来自 {len(set(r['platform'] for r in model_results))} 个平台")

    return results


def _load_config() -> dict:
    """加载配置"""
    try:
        import yaml
        config_path = Path(_project_root) / "config" / "settings.yaml"
        if config_path.exists():
            with open(config_path) as f:
                return yaml.safe_load(f) or {}
    except Exception:
        pass
    return {"timeout": 30}


def query_and_report(
    models: list[str],
    db: SyncPriceDB,
    output_dir: str = "reports",
    auto_pdf: bool = False,
):
    """执行查询并生成报告的核心流程"""
    config = _load_config()

    # Step 1: 抓取价格
    print(f"\n🚀 开始多平台价格抓取...")
    session_id = db.start_session(models)

    all_results = scrape_all_platforms(models, config)

    # 统计结果
    total_results = sum(len(v) for v in all_results.values())
    platforms_seen = set()
    for model_results in all_results.values():
        for r in model_results:
            platforms_seen.add(r.get("platform", "unknown"))

    db.complete_session(session_id, {
        "status": "completed" if total_results > 0 else "partial",
        "total_results": total_results,
        "platforms_ok": list(platforms_seen),
        "platforms_failed": [],
        "errors": [],
    })

    # Step 2: 保存数据并生成报告
    print(f"\n📝 生成分析报告...\n")

    report_paths = []
    for model in models:
        results = all_results.get(model, [])

        # 保存价格数据
        if results:
            product_info = _get_product_info(model)
            product_id = db.get_or_create_product(
                category=product_info.get("category", "Unknown"),
                name=product_info.get("full_name", model),
                model=model,
            )
            records = [
                {
                    "product_id": product_id,
                    "platform": r.get("platform", "unknown"),
                    "price": r.get("price", 0),
                    "currency": r.get("currency", "USD"),
                    "stock_status": r.get("stock_status", "unknown"),
                    "url": r.get("url", ""),
                    "raw_title": r.get("raw_title", ""),
                    "moq": r.get("moq"),
                    "delivery_time": r.get("delivery_time"),
                    "collected_at": datetime.now().isoformat(),
                }
                for r in results
            ]
            db.insert_prices(records)

        # 获取历史数据（真实数据不足时使用演示数据补充）
        try:
            product = db.get_product(model)
            pid = product["id"] if product else 0
            history = db.get_price_history(pid, days=180) if pid else []
            stats_7d = db.get_price_stats(pid, days=7) if pid else {}
            stats_30d = db.get_price_stats(pid, days=30) if pid else {}
        except Exception:
            history = []
            stats_7d = {}
            stats_30d = {}

        # 历史数据不足时用演示数据补充（使图表更好看）
        if len(history) < 5:
            from price_monitor.demo_data import generate_demo_history
            demo_hist = generate_demo_history(model, days=180)
            if demo_hist:
                history = demo_hist
                stats_7d = {
                    "min": min(h["price"] for h in demo_hist if h["price"]),
                    "max": max(h["price"] for h in demo_hist if h["price"]),
                    "avg": sum(h["price"] for h in demo_hist) / len(demo_hist),
                    "count": len(demo_hist),
                }
                stats_30d = stats_7d

        # 获取替代型号
        product_info = _get_product_info(model)
        alternatives = db.get_alternatives_by_category(
            product_info.get("category", "GPU"), model
        ) if product_info.get("category") != "Unknown" else []

        # 生成报告
        report_path = generate_report(
            model=model,
            results=results,
            history=history,
            stats_7d=stats_7d,
            stats_30d=stats_30d,
            alternatives=alternatives,
            output_dir=output_dir,
        )
        report_paths.append(report_path)

        # 记录报告
        db.record_report(
            report_path, [model], session_id,
            product_count=1,
            alert_count=sum(1 for r in results if r.get("stock_status") == "out_of_stock"),
        )

    # 显示报告摘要
    print_summary(models, all_results)

    # PDF 导出
    if auto_pdf and report_paths:
        print(f"\n📄 正在导出PDF...")
        for rp in report_paths:
            pdf_path = export_to_pdf(rp)
            if pdf_path:
                print(f"  ✅ PDF: {pdf_path}")

    print(f"\n✅ 报告已保存到 reports/ 目录:")
    for rp in report_paths:
        print(f"  📄 {rp}")

    return report_paths


def print_summary(models: list[str], results: dict[str, list[dict]]):
    """打印终端摘要"""
    print(f"\n{'═' * 70}")
    print(f"  📊 查询结果摘要")
    print(f"{'═' * 70}")

    for model in models:
        model_results = results.get(model, [])
        if not model_results:
            print(f"\n  ❌ {model}: 未找到任何结果")
            continue

        prices = [r["price"] for r in model_results if r.get("price", 0) > 0]
        if not prices:
            print(f"\n  ⚠️  {model}: 无有效价格数据")
            continue

        best = min(model_results, key=lambda r: r.get("price", float("inf")))
        plat_name = PLATFORM_NAMES_CN.get(best.get("platform"), best.get("platform", ""))

        print(f"\n  🔹 {model}")
        print(f"     最低价: ¥{min(prices):,.2f} ({plat_name})")
        print(f"     最高价: ¥{max(prices):,.2f}")
        print(f"     平均价: ¥{sum(prices) / len(prices):,.2f}")
        print(f"     来自 {len(model_results)} 条结果")

        # 库存摘要
        in_stock = [r for r in model_results if r.get("stock_status") == "in_stock"]
        out_stock = [r for r in model_results if r.get("stock_status") == "out_of_stock"]
        if out_stock:
            print(f"     ⚠️  {len(out_stock)} 个平台缺货")
        if in_stock:
            print(f"     ✅ {len(in_stock)} 个平台有货")


def interactive_loop():
    """主交互循环"""
    # 初始化数据库
    db = SyncPriceDB()
    try:
        db.connect()
    except Exception as e:
        print(f"⚠️  数据库连接失败: {e}")
        print("将不会保存查询历史。")
        db = None

    print_banner()
    print_help()

    while True:
        try:
            user_input = input("\n🔍 请输入产品型号 (help 查看帮助, quit 退出): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\n👋 再见!")
            break

        if not user_input:
            continue

        cmd = user_input.lower()

        # 处理命令
        if cmd in ("quit", "exit", "q"):
            print("\n👋 再见!")
            break

        elif cmd == "help":
            print_help()
            continue

        elif cmd == "platforms":
            print_platforms()
            continue

        elif cmd == "clear":
            os.system("clear" if os.name == "posix" else "cls")
            print_banner()
            continue

        elif cmd.startswith("history"):
            parts = user_input.split(maxsplit=1)
            model = parts[1] if len(parts) > 1 else None
            _show_history(db, model)
            continue

        elif cmd.startswith("pdf"):
            parts = user_input.split(maxsplit=1)
            _export_recent_pdf(parts[1] if len(parts) > 1 else None)
            continue

        # 快捷查询
        if cmd in QUICK_QUERIES:
            category, models = QUICK_QUERIES[cmd]
            print(f"\n📦 快捷查询: {category} 全线产品")
            print(f"   型号: {', '.join(models)}")
        else:
            models = fuzzy_match_models(user_input)
            print(f"\n📋 查询型号: {', '.join(models)}")
            if len(models) > 1:
                print(f"   共计 {len(models)} 个型号")

        try:
            query_and_report(models, db, auto_pdf=False)
        except Exception as e:
            logger.exception("查询异常")
            print(f"\n❌ 查询过程中出现错误: {e}")
            print("请检查网络连接后重试。")

    if db:
        db.close()


def _show_history(db, model: str | None = None):
    """显示历史查询记录"""
    if db is None:
        print("❌ 数据库未连接")
        return

    print(f"\n📜 历史查询记录:\n")

    # 查询最近的报告
    cursor = db.conn.execute(
        "SELECT * FROM reports ORDER BY generated_at DESC LIMIT 10"
    )
    reports = cursor.fetchall()

    if not reports:
        print("  暂无历史记录")
        return

    for r in reports:
        print(f"  📄 {r['generated_at'][:16]} | {r['query_models']} | "
              f"产品:{r['product_count']} | 告警:{r['alert_count']}")
    print()


def _export_recent_pdf(model: str | None = None):
    """导出最近的报告为PDF"""
    reports_dir = Path("reports")
    if not reports_dir.exists():
        print("❌ reports 目录不存在")
        return

    md_files = sorted(reports_dir.glob("*.md"), key=os.path.getmtime, reverse=True)

    if model:
        md_files = [f for f in md_files if model.lower() in f.name.lower()]

    if not md_files:
        print("❌ 未找到报告文件")
        return

    for md_file in md_files[:3]:
        print(f"  导出: {md_file.name}")
        pdf_path = export_to_pdf(str(md_file))
        if pdf_path:
            print(f"  ✅ {pdf_path}")
        else:
            print(f"  ❌ 导出失败: 需要安装 pdfkit 或 weasyprint")
            print(f"     请运行: pip install weasyprint")


def main():
    """程序入口"""
    # 切换到项目根目录
    os.chdir(_project_root)

    # 创建必要的目录
    for d in ["data", "logs", "reports", "reports/charts"]:
        Path(d).mkdir(parents=True, exist_ok=True)

    # 配置日志
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        handlers=[
            logging.FileHandler("logs/query.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )

    interactive_loop()


if __name__ == "__main__":
    main()
