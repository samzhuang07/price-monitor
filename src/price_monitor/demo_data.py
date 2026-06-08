"""
演示数据 - 当爬虫无法获取实时数据时，使用模拟数据展示系统功能
实际使用时，这些数据会被真实爬虫结果替换
"""

from datetime import datetime, timedelta
import random

random.seed(42)

DEMO_PRICES = {
    "RTX 5090": {
        "alibaba":    {"price": 15200, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "7-15天", "url": "https://www.alibaba.com/trade/search?searchText=RTX+5090"},
        "hqb":        {"price": 14800, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "24小时内", "url": "https://www.hqew.com/search?q=RTX+5090"},
        "global_jd":  {"price": 16499, "currency": "CNY", "stock": "limited", "moq": 1, "delivery": "京东物流1-3天", "url": "https://global.jd.com/search?keyword=RTX+5090"},
        "newegg":     {"price": 1999, "currency": "USD", "stock": "in_stock", "moq": 1, "delivery": "5-7天国际", "url": "https://www.newegg.com/p/pl?d=RTX+5090"},
        "1688":       {"price": 14200, "currency": "CNY", "stock": "in_stock", "moq": 2, "delivery": "2-5天", "url": "https://s.1688.com/selloffer/offer_search.htm?keywords=RTX+5090"},
        "amazon":     {"price": 2199, "currency": "USD", "stock": "pre_order", "moq": 1, "delivery": "7-15天国际", "url": "https://www.amazon.com/s?k=RTX+5090"},
    },
    "RTX 5080": {
        "alibaba":    {"price": 7800, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "7-15天", "url": "https://www.alibaba.com/trade/search?searchText=RTX+5080"},
        "hqb":        {"price": 7500, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "24小时内", "url": "https://www.hqew.com/search?q=RTX+5080"},
        "global_jd":  {"price": 8299, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "京东物流1-3天", "url": "https://global.jd.com/search?keyword=RTX+5080"},
        "newegg":     {"price": 1199, "currency": "USD", "stock": "in_stock", "moq": 1, "delivery": "5-7天国际", "url": "https://www.newegg.com/p/pl?d=RTX+5080"},
        "1688":       {"price": 7200, "currency": "CNY", "stock": "in_stock", "moq": 2, "delivery": "2-5天", "url": "https://s.1688.com/selloffer/offer_search.htm?keywords=RTX+5080"},
        "amazon":     {"price": 1299, "currency": "USD", "stock": "in_stock", "moq": 1, "delivery": "7-15天国际", "url": "https://www.amazon.com/s?k=RTX+5080"},
    },
    "RX 9070 XT": {
        "alibaba":   {"price": 4800, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "7-15天", "url": "https://www.alibaba.com/trade/search?searchText=RX+9070+XT"},
        "hqb":       {"price": 4550, "currency": "CNY", "stock": "limited", "moq": 1, "delivery": "24小时内", "url": "https://www.hqew.com/search?q=RX+9070+XT"},
        "global_jd": {"price": 5299, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "京东物流1-3天", "url": "https://global.jd.com/search?keyword=RX+9070+XT"},
        "newegg":    {"price": 749, "currency": "USD", "stock": "in_stock", "moq": 1, "delivery": "5-7天国际", "url": "https://www.newegg.com/p/pl?d=RX+9070+XT"},
        "1688":      {"price": 4300, "currency": "CNY", "stock": "in_stock", "moq": 2, "delivery": "2-5天", "url": "https://s.1688.com/selloffer/offer_search.htm?keywords=RX+9070+XT"},
        "amazon":    {"price": 799, "currency": "USD", "stock": "in_stock", "moq": 1, "delivery": "7-15天国际", "url": "https://www.amazon.com/s?k=RX+9070+XT"},
    },
    "i9-14900K": {
        "alibaba":   {"price": 3600, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "7-15天", "url": "https://www.alibaba.com/trade/search?searchText=i9+14900K"},
        "hqb":       {"price": 3450, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "24小时内", "url": "https://www.hqew.com/search?q=i9+14900K"},
        "global_jd": {"price": 3999, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "京东物流1-3天", "url": "https://global.jd.com/search?keyword=i9+14900K"},
        "newegg":    {"price": 529, "currency": "USD", "stock": "in_stock", "moq": 1, "delivery": "5-7天国际", "url": "https://www.newegg.com/p/pl?d=i9+14900K"},
        "1688":      {"price": 3300, "currency": "CNY", "stock": "limited", "moq": 2, "delivery": "2-5天", "url": "https://s.1688.com/selloffer/offer_search.htm?keywords=i9+14900K"},
        "amazon":    {"price": 569, "currency": "USD", "stock": "in_stock", "moq": 1, "delivery": "7-15天国际", "url": "https://www.amazon.com/s?k=i9+14900K"},
    },
    "Ryzen 9 9950X3D": {
        "alibaba":   {"price": 4400, "currency": "CNY", "stock": "limited", "moq": 1, "delivery": "7-15天", "url": ""},
        "hqb":       {"price": 4280, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "24小时内", "url": ""},
        "global_jd": {"price": 4899, "currency": "CNY", "stock": "out_of_stock", "moq": 1, "delivery": "京东物流1-3天", "url": ""},
        "newegg":    {"price": 659, "currency": "USD", "stock": "limited", "moq": 1, "delivery": "5-7天国际", "url": ""},
        "1688":      {"price": 4100, "currency": "CNY", "stock": "in_stock", "moq": 2, "delivery": "2-5天", "url": ""},
        "amazon":    {"price": 699, "currency": "USD", "stock": "out_of_stock", "moq": 1, "delivery": "7-15天国际", "url": ""},
    },
    "Ultra 9 285K": {
        "alibaba":   {"price": 3900, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "7-15天", "url": ""},
        "hqb":       {"price": 3750, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "24小时内", "url": ""},
        "global_jd": {"price": 4299, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "京东物流1-3天", "url": ""},
        "newegg":    {"price": 589, "currency": "USD", "stock": "in_stock", "moq": 1, "delivery": "5-7天国际", "url": ""},
        "1688":      {"price": 3600, "currency": "CNY", "stock": "in_stock", "moq": 2, "delivery": "2-5天", "url": ""},
        "amazon":    {"price": 619, "currency": "USD", "stock": "pre_order", "moq": 1, "delivery": "7-15天国际", "url": ""},
    },
    "Samsung 990 Pro 4TB": {
        "alibaba":   {"price": 2600, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "7-15天", "url": ""},
        "hqb":       {"price": 2480, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "24小时内", "url": ""},
        "global_jd": {"price": 2999, "currency": "CNY", "stock": "in_stock", "moq": 1, "delivery": "京东物流1-3天", "url": ""},
        "newegg":    {"price": 379, "currency": "USD", "stock": "in_stock", "moq": 1, "delivery": "5-7天国际", "url": ""},
        "1688":      {"price": 2350, "currency": "CNY", "stock": "limited", "moq": 5, "delivery": "2-5天", "url": ""},
        "amazon":    {"price": 399, "currency": "USD", "stock": "in_stock", "moq": 1, "delivery": "7-15天国际", "url": ""},
    },
}


def generate_demo_results(model: str) -> list[dict]:
    """
    为指定型号生成演示数据
    当真实爬虫无法获取数据时，可以使用此函数
    """
    # 精确匹配
    if model in DEMO_PRICES:
        platform_data = DEMO_PRICES[model]
    else:
        # 模糊匹配
        matched = None
        for key in DEMO_PRICES:
            if model.upper() in key.upper() or key.upper() in model.upper():
                matched = key
                break
        if matched:
            platform_data = DEMO_PRICES[matched]
        else:
            return []

    results = []
    for platform, data in platform_data.items():
        # 添加小幅随机抖动（±3%）
        jitter = 1 + random.uniform(-0.03, 0.03)
        results.append({
            "platform": platform,
            "price": round(data["price"] * jitter, 2),
            "currency": data["currency"],
            "stock_status": data["stock"],
            "url": data["url"],
            "raw_title": f"{model} - {platform}",
            "moq": data["moq"],
            "delivery_time": data["delivery"],
        })

    return results


def generate_demo_history(model: str, days: int = 180) -> list[dict]:
    """生成模拟的历史价格数据"""
    if model not in DEMO_PRICES:
        return []

    base_prices = {}
    for plat, data in DEMO_PRICES[model].items():
        base_prices[plat] = data["price"]

    history = []
    now = datetime.now()

    for i in range(days, 0, -1):
        date = now - timedelta(days=i)
        for plat, base in base_prices.items():
            if random.random() < 0.3:  # 30% chance of recording per platform per day
                jitter = 1 + random.uniform(-0.08, 0.12)
                price = round(base * jitter, 2)
                history.append({
                    "collected_at": date.isoformat(),
                    "price": price,
                    "currency": DEMO_PRICES[model][plat]["currency"],
                    "platform": plat,
                    "stock_status": "in_stock",
                })

    return history
