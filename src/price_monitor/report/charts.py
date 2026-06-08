"""Build Chart.js dataset structures for price history visualizations."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

PLATFORM_COLORS = {
    "newegg":    {"border": "#e85d04", "bg": "rgba(232,93,4,0.1)"},
    "amazon":    {"border": "#ff9900", "bg": "rgba(255,153,0,0.1)"},
    "alibaba":   {"border": "#e63946", "bg": "rgba(230,57,70,0.1)"},
    "global_jd": {"border": "#c41e3a", "bg": "rgba(196,30,58,0.1)"},
    "hqb":       {"border": "#2a9d8f", "bg": "rgba(42,157,143,0.1)"},
    "default":   {"border": "#457b9d", "bg": "rgba(69,123,157,0.1)"},
}


def build_chart_config(
    product_name: str,
    platform_series: dict[str, list[tuple[str, float]]],
    target_price: Optional[float] = None,
) -> str:
    """Return a JSON string with Chart.js config for one product's price chart."""

    datasets = []
    for platform, history in platform_series.items():
        if not history:
            continue
        colors = PLATFORM_COLORS.get(platform, PLATFORM_COLORS["default"])
        datasets.append({
            "label": platform,
            "data": [{"x": h[0], "y": h[1]} for h in history],
            "borderColor": colors["border"],
            "backgroundColor": colors["bg"],
            "borderWidth": 2,
            "pointRadius": 3,
            "pointHoverRadius": 6,
            "tension": 0.3,
            "fill": False,
        })

    # All unique dates across all platforms for x-axis labels
    all_dates: set[str] = set()
    for history in platform_series.values():
        for h in history:
            all_dates.add(h[0])
    labels = sorted(all_dates)

    config = {
        "type": "line",
        "data": {"labels": labels, "datasets": datasets},
        "options": {
            "responsive": True,
            "maintainAspectRatio": False,
            "interaction": {
                "mode": "index",
                "intersect": False,
            },
            "plugins": {
                "title": {
                    "display": True,
                    "text": product_name,
                    "font": {"size": 14},
                },
                "tooltip": {
                    "callbacks": {
                        "label": "function(ctx){return ctx.dataset.label + ': $' + ctx.parsed.y.toLocaleString();}",
                    },
                },
            },
            "scales": {
                "x": {
                    "type": "time",
                    "time": {"unit": "day", "tooltipFormat": "yyyy-MM-dd"},
                    "title": {"display": True, "text": "Date"},
                },
                "y": {
                    "title": {"display": True, "text": "Price"},
                    "beginAtZero": False,
                },
            },
        },
    }

    if target_price:
        config["data"]["datasets"].append({
            "label": "Target Price",
            "data": [{"x": d, "y": target_price} for d in labels],
            "borderColor": "#2ecc71",
            "borderDash": [8, 4],
            "borderWidth": 2,
            "pointRadius": 0,
            "fill": False,
        })

    return json.dumps(config)
