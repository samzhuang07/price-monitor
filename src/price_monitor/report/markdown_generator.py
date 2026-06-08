"""
Markdown格式报告生成器 - 包含价格对比表、趋势图、库存分析和采购建议
使用 matplotlib 生成价格趋势图并嵌入 Markdown 报告
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# 平台颜色配置
PLATFORM_COLORS = {
    "alibaba":    "#e63946",
    "hqb":        "#2a9d8f",
    "global_jd":  "#c41e3a",
    "newegg":     "#e85d04",
    "1688":       "#f77f00",
    "amazon":     "#ff9900",
}

PLATFORM_NAMES = {
    "alibaba":    "阿里巴巴国际站",
    "hqb":        "华强北电子网",
    "global_jd":  "京东国际",
    "newegg":     "Newegg美国新蛋",
    "1688":       "1688批发网",
    "amazon":     "Amazon美国站",
}

# 产品类别和参数信息
PRODUCT_INFO = {
    "RTX 5090": {
        "category": "GPU",
        "full_name": "NVIDIA GeForce RTX 5090",
        "release": "2025年1月",
        "specs": "32GB GDDR7, 21760 CUDA核心, PCIe 5.0, 575W TDP",
    },
    "RTX 5080": {
        "category": "GPU",
        "full_name": "NVIDIA GeForce RTX 5080",
        "release": "2025年1月",
        "specs": "16GB GDDR7, 10752 CUDA核心, PCIe 5.0, 360W TDP",
    },
    "RX 9070 XT": {
        "category": "GPU",
        "full_name": "AMD Radeon RX 9070 XT",
        "release": "2025年3月",
        "specs": "16GB GDDR6, 4096流处理器, PCIe 5.0, 300W TDP",
    },
    "i9-14900K": {
        "category": "CPU",
        "full_name": "Intel Core i9-14900K",
        "release": "2023年10月",
        "specs": "24核32线程 (8P+16E), LGA1700, 125W TDP, DDR5",
    },
    "Ryzen 9 9950X3D": {
        "category": "CPU",
        "full_name": "AMD Ryzen 9 9950X3D",
        "release": "2025年Q1",
        "specs": "16核32线程, 3D V-Cache, AM5, 120W TDP, DDR5",
    },
    "Ultra 9 285K": {
        "category": "CPU",
        "full_name": "Intel Core Ultra 9 285K",
        "release": "2024年10月",
        "specs": "24核24线程, LGA1851, 125W TDP, DDR5",
    },
}


def _get_product_info(model: str) -> dict:
    """获取产品基本信息（模糊匹配）"""
    model_upper = model.upper()
    for key, info in PRODUCT_INFO.items():
        if key.upper() in model_upper or model_upper in key.upper():
            return info
    # 返回通用信息
    return {
        "category": "Unknown",
        "full_name": model,
        "release": "未知",
        "specs": f"型号: {model}",
    }


def _get_currency_symbol(currency: str) -> str:
    return "¥" if currency == "CNY" else "$"


def generate_report(
    model: str,
    results: list[dict],
    history: list[dict],
    stats_7d: dict,
    stats_30d: dict,
    alternatives: list[dict],
    output_dir: str = "reports",
) -> str:
    """
    生成完整的 Markdown 分析报告

    参数:
        model: 查询的型号
        results: 当前价格结果列表
        history: 历史价格数据
        stats_7d: 7天价格统计
        stats_30d: 30天价格统计
        alternatives: 替代型号推荐
        output_dir: 报告输出目录

    返回: 报告文件路径
    """
    now = datetime.now()
    product_info = _get_product_info(model)

    # 按平台整理结果
    by_platform = {}
    for r in results:
        plat = r.get("platform", "unknown")
        by_platform.setdefault(plat, []).append(r)

    # 计算价格统计
    prices = [r["price"] for r in results if r.get("price", 0) > 0]
    if not prices:
        prices = [0]

    min_price = min(prices)
    max_price = max(prices)
    avg_price = sum(prices) / len(prices)

    # 找到最优价格（最低）
    best = min(results, key=lambda r: r.get("price", float("inf"))) if results else {}

    # --- 生成图表 ---
    chart_path = _generate_price_chart(model, history, by_platform, output_dir)
    trend_chart_path = _generate_trend_chart(model, history, stats_7d, stats_30d, output_dir)

    # --- 构建 Markdown ---
    lines = []
    lines.append(f"# 电子产品价格分析报告\n")
    lines.append(f"**报告日期**: {now.strftime('%Y年%m月%d日')}  ")
    lines.append(f"**生成时间**: {now.strftime('%H:%M:%S')}  ")
    lines.append(f"**查询型号**: {model}\n")
    lines.append("---\n")

    # 1. 产品基本信息
    lines.append("## 1. 产品基本信息\n")
    lines.append(f"| 属性 | 信息 |")
    lines.append(f"|------|------|")
    lines.append(f"| **型号全称** | {product_info['full_name']} |")
    lines.append(f"| **产品类别** | {product_info['category']} |")
    lines.append(f"| **发布时间** | {product_info['release']} |")
    lines.append(f"| **主要参数** | {product_info['specs']} |")
    lines.append("")

    # 2. 今日价格概览
    lines.append("## 2. 今日价格概览\n")
    lines.append(f"| 指标 | 数值 |")
    lines.append(f"|------|------|")
    lines.append(f"| **最低价格** | <span style='color:green'>**¥{min_price:,.2f}**</span> ({best.get('platform', 'N/A')}) |")
    lines.append(f"| **最高价格** | <span style='color:red'>**¥{max_price:,.2f}**</span> |")
    lines.append(f"| **平均价格** | **¥{avg_price:,.2f}** |")
    lines.append(f"| **查询平台数** | {len(results)} 条结果 |")
    lines.append(f"| **数据时间** | {now.strftime('%Y-%m-%d %H:%M')} |")
    lines.append("")

    # 3. 详细价格对比表
    lines.append("## 3. 详细价格对比表\n")
    lines.append("| 平台 | 价格 | 币种 | 库存状态 | MOQ | 交期 |")
    lines.append("|------|------|------|----------|-----|------|")

    for r in sorted(results, key=lambda x: x.get("price", float("inf"))):
        plat_name = PLATFORM_NAMES.get(r.get("platform"), r.get("platform", ""))
        price = r.get("price", 0)
        currency = r.get("currency", "USD")
        sym = _get_currency_symbol(currency)
        stock = r.get("stock_status", "unknown")
        stock_icon = {"in_stock": "✅有货", "limited": "⚠️限量", "out_of_stock": "❌缺货", "pre_order": "📦预定"}.get(stock, "❓未知")
        moq = r.get("moq", 1)
        delivery = r.get("delivery_time", "—")

        # 最低价绿色，最高价红色
        if price == min_price and len(prices) > 1:
            price_str = f"**<span style='color:green'>{sym}{price:,.2f}</span>** 🔥最低"
        elif price == max_price and len(prices) > 1:
            price_str = f"<span style='color:red'>{sym}{price:,.2f}</span>"
        else:
            price_str = f"{sym}{price:,.2f}"

        lines.append(f"| {plat_name} | {price_str} | {currency} | {stock_icon} | {moq} | {delivery} |")

    lines.append("")

    # 平台链接
    lines.append("**购买链接**:\n")
    for r in results:
        if r.get("url"):
            plat_name = PLATFORM_NAMES.get(r.get("platform"), r.get("platform", ""))
            lines.append(f"- [{plat_name}]({r['url']}) - {_get_currency_symbol(r.get('currency', 'USD'))}{r.get('price', 0):,.2f}")
    lines.append("")

    # 4. 价格趋势图
    lines.append("## 4. 历史价格趋势\n")

    if chart_path and os.path.exists(chart_path):
        rel_path = os.path.relpath(chart_path, output_dir)
        lines.append(f"### 近180天价格走势\n")
        lines.append(f"![价格走势图]({rel_path})\n")

    if trend_chart_path and os.path.exists(trend_chart_path):
        rel_path = os.path.relpath(trend_chart_path, output_dir)
        lines.append(f"### 近30天价格变化\n")
        lines.append(f"![30天趋势]({rel_path})\n")

    # 5. 价格波动分析
    lines.append("## 5. 价格波动分析\n")

    if stats_7d.get("count", 0) > 0:
        lines.append(f"### 近7天统计\n")
        lines.append(f"| 指标 | 数值 |")
        lines.append(f"|------|------|")
        lines.append(f"| 最低价 | ¥{stats_7d.get('min', 0):,.2f} |")
        lines.append(f"| 最高价 | ¥{stats_7d.get('max', 0):,.2f} |")
        lines.append(f"| 平均价 | ¥{stats_7d.get('avg', 0):,.2f} |")
        lines.append(f"| 数据点 | {stats_7d.get('count', 0)} 条 |")
        lines.append("")

        # 计算7天涨跌
        if stats_7d.get("min") and min_price:
            change_7d = (min_price - stats_7d["min"]) / stats_7d["min"] * 100
            if abs(change_7d) < 0.1:
                lines.append(f"**7天价格变化**: 基本持平 📊\n")
            elif change_7d > 0:
                lines.append(f"**7天价格变化**: <span style='color:red'>上涨 +{change_7d:.1f}%</span> 📈 — 建议关注市场供需变化\n")
            else:
                lines.append(f"**7天价格变化**: <span style='color:green'>下跌 {change_7d:.1f}%</span> 📉 — 价格呈下降趋势\n")

    if stats_30d.get("count", 0) > 0:
        lines.append(f"### 近30天统计\n")
        lines.append(f"| 指标 | 数值 |")
        lines.append(f"|------|------|")
        lines.append(f"| 最低价 | ¥{stats_30d.get('min', 0):,.2f} |")
        lines.append(f"| 最高价 | ¥{stats_30d.get('max', 0):,.2f} |")
        lines.append(f"| 平均价 | ¥{stats_30d.get('avg', 0):,.2f} |")
        lines.append(f"| 数据点 | {stats_30d.get('count', 0)} 条 |")

        if stats_30d.get("min") and min_price:
            change_30d = (min_price - stats_30d["min"]) / stats_30d["min"] * 100
            if abs(change_30d) < 0.1:
                lines.append(f"\n**30天价格变化**: 基本持平 📊")
            elif change_30d > 0:
                lines.append(f"\n**30天价格变化**: <span style='color:red'>上涨 +{change_30d:.1f}%</span> 📈")
            else:
                lines.append(f"\n**30天价格变化**: <span style='color:green'>下跌 {change_30d:.1f}%</span> 📉")

    lines.append("")

    # 6. 库存分析
    lines.append("## 6. 库存分析\n")
    in_stock = [r for r in results if r.get("stock_status") == "in_stock"]
    out_stock = [r for r in results if r.get("stock_status") == "out_of_stock"]
    limited = [r for r in results if r.get("stock_status") == "limited"]

    lines.append(f"- **有货平台**: {len(in_stock)} 个")
    lines.append(f"- **缺货平台**: {len(out_stock)} 个")
    lines.append(f"- **限量供应**: {len(limited)} 个")
    lines.append("")

    if len(out_stock) >= len(results) * 0.5:
        lines.append("> ⚠️ **缺货风险警告**: 超过50%的平台显示缺货，该型号可能存在供应紧张问题。建议：\n")
        lines.append("> 1. 尽快在有货平台下单\n")
        lines.append("> 2. 关注替代型号（见下文推荐）\n")
        lines.append("> 3. 与供应商确认补货时间\n")
    elif len(out_stock) == 0:
        lines.append("> ✅ **库存充足**: 所有平台均有库存，供应正常。\n")
    else:
        lines.append("> 📊 **库存正常**: 大部分平台有库存，部分平台缺货属于正常波动。\n")

    # 7. 采购建议
    lines.append("## 7. 采购建议\n")

    # 基于价格和趋势给出明确建议
    if stats_30d.get("min") and min_price:
        pct_from_low = (min_price - stats_30d["min"]) / stats_30d["min"] * 100
        if pct_from_low <= 3:
            advice = "**✅ 建议：立即买入**\n\n当前价格接近30天最低点，是较好的入手时机。建议优先在有货且价格最低的平台下单。\n"
        elif pct_from_low <= 8:
            advice = "**🟡 建议：可以考虑买入**\n\n当前价格略高于30天最低点，但仍处于合理区间。如果库存充足可以继续观望，如果急需建议在有货平台入手。\n"
        else:
            advice = "**🔴 建议：等待降价**\n\n当前价格明显高于30天最低点，建议等待价格回落。可以设置价格提醒，关注以下平台的价格变化。\n"
    elif len(out_stock) >= 2:
        advice = "**⚠️ 建议：关注补货**\n\n多个平台缺货，建议在有货平台尽快下单或寻找替代型号。\n"
    else:
        advice = "**📊 建议：保持观望**\n\n数据不足以做出明确判断，建议继续关注价格走势。\n"

    lines.append(advice)

    # 具体建议
    lines.append("### 具体操作建议\n")
    if in_stock:
        best_in_stock = min(in_stock, key=lambda r: r.get("price", float("inf")))
        plat_name = PLATFORM_NAMES.get(best_in_stock.get("platform"), best_in_stock.get("platform", ""))
        lines.append(f"1. **最优采购渠道**: {plat_name}，当前价格 ¥{best_in_stock.get('price', 0):,.2f}")
    lines.append(f"2. **价格预警线**: 设置 ¥{min_price * 0.95:,.0f} 为抄底价格提醒")
    lines.append(f"3. **建议采购量**: 根据MOQ和需求确定，优先满足短期需求")
    lines.append("")

    # 8. 替代型号推荐
    lines.append("## 8. 替代型号推荐\n")
    if alternatives:
        lines.append("如果当前型号价格过高或库存紧张，可以考虑以下替代型号：\n")
        lines.append("| 型号 | 性能比 | 价格比 | 说明 |")
        lines.append("|------|--------|--------|------|")
        for alt in alternatives:
            perf = alt.get("performance_pct", 95)
            price_ratio = alt.get("price_ratio", 1.0)
            perf_icon = "⬆️" if perf >= 100 else "⬇️"
            price_icon = "💰" if price_ratio < 1 else "💲"
            lines.append(
                f"| **{alt.get('alt_name', alt.get('alt_model', ''))}** "
                f"({alt.get('alt_model', '')}) | "
                f"{perf_icon} {perf}% | "
                f"{price_icon} {price_ratio:.1%} | "
                f"{alt.get('notes', '')} |"
            )
    else:
        lines.append("暂无合适的替代型号推荐。\n")

    lines.append("")

    # 页脚
    lines.append("---\n")
    lines.append(f"*报告由 Price Monitor 自动生成 | {now.strftime('%Y-%m-%d %H:%M:%S')} | 数据来源于公开平台，仅供参考*\n")

    # --- 保存报告 ---
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    safe_model = model.replace("/", "_").replace(" ", "_")
    report_filename = f"{safe_model}_{now.strftime('%Y%m%d')}.md"
    report_path = output_dir / report_filename

    report_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info("报告已保存: %s", report_path)

    return str(report_path)


def _generate_price_chart(
    model: str,
    history: list[dict],
    current: dict[str, list[dict]],
    output_dir: str,
) -> Optional[str]:
    """生成价格走势图（所有平台对比）"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    from matplotlib import rcParams

    # 中文字体设置
    rcParams["font.sans-serif"] = ["Arial Unicode MS", "SimHei", "DejaVu Sans"]
    rcParams["axes.unicode_minus"] = False

    if not history and not current:
        return None

    fig, ax = plt.subplots(figsize=(12, 6))

    # 按平台分组历史数据
    hist_by_plat = {}
    for h in history:
        plat = h.get("platform", "unknown")
        hist_by_plat.setdefault(plat, []).append(h)

    # 按平台分组当前数据
    for plat, items in current.items():
        for item in items:
            hist_by_plat.setdefault(plat, []).append({
                "collected_at": datetime.now().isoformat(),
                "price": item.get("price", 0),
            })

    # 绘制每个平台的价格线
    for plat, records in hist_by_plat.items():
        if not records:
            continue
        records.sort(key=lambda r: r.get("collected_at", ""))
        dates = []
        prices = []
        for r in records:
            try:
                ts = r.get("collected_at", "")
                if ts:
                    dates.append(datetime.fromisoformat(ts.replace("Z", "+00:00").split("+")[0]))
                    prices.append(float(r.get("price", 0)))
            except (ValueError, TypeError):
                continue

        if dates and prices:
            color = PLATFORM_COLORS.get(plat, "#457b9d")
            name = PLATFORM_NAMES.get(plat, plat)
            ax.plot(dates, prices, marker="o", markersize=4, linewidth=2,
                    color=color, label=name, alpha=0.85)

    # 标注最低价和最高价
    if hist_by_plat:
        all_prices = []
        all_dates = []
        for plat, records in hist_by_plat.items():
            for r in records:
                try:
                    ts = r.get("collected_at", "")
                    price = float(r.get("price", 0))
                    if ts and price > 0:
                        all_dates.append(datetime.fromisoformat(ts.replace("Z", "+00:00").split("+")[0]))
                        all_prices.append(price)
                except (ValueError, TypeError):
                    continue

        if all_prices:
            min_idx = all_prices.index(min(all_prices))
            max_idx = all_prices.index(max(all_prices))
            ax.annotate(f"最低 ¥{all_prices[min_idx]:,.0f}",
                        (all_dates[min_idx], all_prices[min_idx]),
                        textcoords="offset points", xytext=(0, -20),
                        ha="center", fontsize=9, color="green",
                        arrowprops=dict(arrowstyle="->", color="green"))

    ax.set_title(f"{model} 价格走势图 (近180天)", fontsize=14, fontweight="bold")
    ax.set_xlabel("日期", fontsize=11)
    ax.set_ylabel("价格", fontsize=11)
    ax.legend(loc="upper left", fontsize=9)
    ax.grid(True, alpha=0.3)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    fig.autofmt_xdate()

    plt.tight_layout()

    chart_dir = Path(output_dir) / "charts"
    chart_dir.mkdir(parents=True, exist_ok=True)
    chart_path = chart_dir / f"{model.replace('/', '_').replace(' ', '_')}_price_trend.png"
    fig.savefig(str(chart_path), dpi=150, bbox_inches="tight")
    plt.close(fig)

    return str(chart_path)


def _generate_trend_chart(
    model: str,
    history: list[dict],
    stats_7d: dict,
    stats_30d: dict,
    output_dir: str,
) -> Optional[str]:
    """生成30天价格变化趋势图（带统计标注）"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    from matplotlib import rcParams

    rcParams["font.sans-serif"] = ["Arial Unicode MS", "SimHei", "DejaVu Sans"]
    rcParams["axes.unicode_minus"] = False

    if not history:
        return None

    fig, ax = plt.subplots(figsize=(12, 4))

    # 取最近30天的数据
    cutoff = datetime.now() - timedelta(days=30)
    recent_history = []
    for h in history:
        try:
            ts = h.get("collected_at", "")
            if ts:
                dt = datetime.fromisoformat(ts.replace("Z", "+00:00").split("+")[0])
                if dt >= cutoff:
                    recent_history.append(h)
        except (ValueError, TypeError):
            continue

    if not recent_history:
        return None

    dates = []
    prices = []
    for h in sorted(recent_history, key=lambda r: r.get("collected_at", "")):
        try:
            ts = h.get("collected_at", "")
            if ts:
                dates.append(datetime.fromisoformat(ts.replace("Z", "+00:00").split("+")[0]))
                prices.append(float(h.get("price", 0)))
        except (ValueError, TypeError):
            continue

    if dates and prices:
        ax.plot(dates, prices, marker=".", markersize=3, linewidth=2,
                color="#2a9d8f", alpha=0.8)
        ax.fill_between(dates, prices, alpha=0.1, color="#2a9d8f")

        # 标注统计线
        if stats_30d.get("min"):
            ax.axhline(y=stats_30d["min"], color="green", linestyle="--",
                       linewidth=1, alpha=0.6, label=f"30天最低 ¥{stats_30d['min']:,.0f}")
        if stats_30d.get("max"):
            ax.axhline(y=stats_30d["max"], color="red", linestyle="--",
                       linewidth=1, alpha=0.6, label=f"30天最高 ¥{stats_30d['max']:,.0f}")
        if stats_30d.get("avg"):
            ax.axhline(y=stats_30d["avg"], color="orange", linestyle=":",
                       linewidth=1, alpha=0.6, label=f"30天均价 ¥{stats_30d['avg']:,.0f}")

    ax.set_title(f"{model} 近30天价格变化", fontsize=13, fontweight="bold")
    ax.set_xlabel("日期", fontsize=10)
    ax.set_ylabel("价格", fontsize=10)
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(True, alpha=0.3)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
    fig.autofmt_xdate()

    plt.tight_layout()

    chart_dir = Path(output_dir) / "charts"
    chart_dir.mkdir(parents=True, exist_ok=True)
    chart_path = chart_dir / f"{model.replace('/', '_').replace(' ', '_')}_30d_trend.png"
    fig.savefig(str(chart_path), dpi=150, bbox_inches="tight")
    plt.close(fig)

    return str(chart_path)


def export_to_pdf(md_path: str, output_path: Optional[str] = None) -> Optional[str]:
    """
    将 Markdown 报告导出为 PDF
    使用 markdown + weasyprint 或 pdfkit
    """
    md_path = Path(md_path)
    if not md_path.exists():
        logger.error("报告文件不存在: %s", md_path)
        return None

    if output_path is None:
        output_path = str(md_path.with_suffix(".pdf"))

    try:
        import markdown
        md_content = md_path.read_text(encoding="utf-8")

        # 转换为HTML
        html = markdown.markdown(
            md_content,
            extensions=["tables", "fenced_code", "codehilite"],
        )

        html_template = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<style>
body {{ font-family: 'Arial Unicode MS', 'PingFang SC', sans-serif; font-size: 12px;
       max-width: 900px; margin: 0 auto; padding: 20px; color: #333; }}
h1 {{ font-size: 22px; border-bottom: 2px solid #333; padding-bottom: 8px; }}
h2 {{ font-size: 16px; margin-top: 24px; border-bottom: 1px solid #ddd; padding-bottom: 4px; }}
table {{ border-collapse: collapse; width: 100%; margin: 12px 0; }}
th {{ background: #f5f5f5; padding: 8px 10px; text-align: left; border: 1px solid #ddd; }}
td {{ padding: 6px 10px; border: 1px solid #ddd; }}
img {{ max-width: 100%; height: auto; }}
blockquote {{ border-left: 4px solid #e63946; padding: 8px 16px;
              background: #fff5f5; margin: 12px 0; }}
code {{ background: #f5f5f5; padding: 2px 6px; border-radius: 3px; }}
span[style*="color:green"] {{ color: #198754; font-weight: bold; }}
span[style*="color:red"] {{ color: #dc3545; font-weight: bold; }}
</style>
</head>
<body>{html}</body>
</html>"""

        # 尝试使用 pdfkit
        try:
            import pdfkit
            pdfkit.from_string(html_template, output_path, options={
                "encoding": "UTF-8",
                "enable-local-file-access": "",
                "margin-top": "15mm",
                "margin-bottom": "15mm",
            })
            logger.info("PDF已导出: %s", output_path)
            return output_path
        except (ImportError, OSError):
            pass

        # pdfkit 不可用时使用 weasyprint
        try:
            from weasyprint import HTML
            HTML(string=html_template).write_pdf(output_path)
            logger.info("PDF已导出: %s", output_path)
            return output_path
        except ImportError:
            logger.warning("PDF导出需要安装 pdfkit 或 weasyprint。"
                           "请运行: pip install pdfkit 或 pip install weasyprint")
            return None

    except Exception as e:
        logger.error("PDF导出失败: %s", e)
        return None
