import math
import unicodedata


def valid_number(value):

    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def is_etf(name):

    name = unicodedata.normalize(
        "NFKC", name or ""
    ).upper()

    keywords = (
        "ETF",
        "ETN",
        "上場投信",
        "上場投資信託",
        "NEXT FUNDS"
    )

    return any(
        keyword in name
        for keyword in keywords
    )


def filter_stock(
    stock,
    budget=500000,
    min_price=100,
    max_spread=0.5,
    require_vwap=True,
    exclude_etf=True
):

    reasons = []

    metrics = stock["metrics"]

    price = stock.get("current_price")
    cost = metrics.get("minimum_cost")
    spread = metrics.get("spread_rate")
    vwap = metrics.get("vwap_rate")

    if not valid_number(cost) or cost <= 0:
        reasons.append("購入金額不明")

    elif cost > budget:
        reasons.append("予算超過")

    if not valid_number(price) or price <= 0:
        reasons.append("株価不明")

    elif price < min_price:
        reasons.append("最低株価未満")

    if not valid_number(spread) or spread < 0:
        reasons.append("気配欠損")

    elif spread > max_spread:
        reasons.append("スプレッド超過")

    if require_vwap:

        if not valid_number(vwap):
            reasons.append("VWAP不明")

        elif vwap <= 0:
            reasons.append("VWAP以下")

    if exclude_etf and is_etf(
        stock.get("symbol_name")
    ):
        reasons.append("ETF・ETN推定")

    return {
        **stock,
        "passed": not reasons,
        "reasons": reasons
    }


def filter_stocks(stocks, **settings):

    return [
        filter_stock(stock, **settings)
        for stock in stocks
    ]
