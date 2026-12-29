import math


def positive(value):

    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    ):
        return float(value)

    return None


def percentage(value, base):

    value = positive(value)
    base = positive(base)

    if value is None or base is None:
        return None

    return round(
        (value / base - 1) * 100,
        4
    )


def analyze_stock(info, board):

    price = positive(board.get("CurrentPrice"))
    previous = positive(board.get("PreviousClose"))
    opening = positive(board.get("OpeningPrice"))
    high = positive(board.get("HighPrice"))
    low = positive(board.get("LowPrice"))
    vwap = positive(board.get("VWAP"))
    unit = positive(info.get("TradingUnit"))

    buy_price = positive(
        (board.get("Buy1") or {}).get("Price")
    )

    sell_price = positive(
        (board.get("Sell1") or {}).get("Price")
    )

    minimum_cost = None
    spread = None
    spread_rate = None
    range_rate = None
    price_position = None

    if price is not None and unit is not None:

        minimum_cost = round(price * unit, 2)

    if (
        buy_price is not None
        and sell_price is not None
        and sell_price >= buy_price
    ):

        spread = round(
            sell_price - buy_price, 4
        )

        midpoint = (sell_price + buy_price) / 2

        spread_rate = round(
            spread / midpoint * 100,
            4
        )

    if (
        high is not None
        and low is not None
        and high >= low
    ):

        if previous is not None:

            range_rate = round(
                (high - low) / previous * 100,
                4
            )

        if (
            price is not None
            and high > low
            and low <= price <= high
        ):

            price_position = round(
                (price - low) / (high - low) * 100,
                4
            )

    return {
        "minimum_cost": minimum_cost,
        "previous_close_rate": percentage(
            price, previous
        ),
        "opening_rate": percentage(
            price, opening
        ),
        "vwap_rate": percentage(
            price, vwap
        ),
        "high_rate": percentage(
            price, high
        ),
        "range_rate": range_rate,
        "price_position": price_position,
        "buy_price": buy_price,
        "sell_price": sell_price,
        "spread": spread,
        "spread_rate": spread_rate
    }
