import pandas as pd

from risk_config import RiskConfig as C
from risk_manager import positive
from market_calendar import japan_time, is_trading_day


class MarketValidationError(Exception):
    pass


def validate_age(value, current, maximum):

    try:

        timestamp = pd.Timestamp(value)

        if pd.isna(timestamp):
            raise ValueError()

        if timestamp.tzinfo is None:
            raise ValueError()

        timestamp = timestamp.tz_convert("Asia/Tokyo")

    except (ValueError, TypeError, OverflowError):

        raise MarketValidationError(
            "Invalid timestamp"
        ) from None

    if timestamp.date() != current.date():

        raise MarketValidationError(
            "Trading date mismatch"
        )

    age = (current - timestamp).total_seconds()

    if not 0 <= age <= maximum:

        raise MarketValidationError(
            f"Stale or future timestamp: {age:.1f}s"
        )

    return age


def validate_market(
    stock,
    info,
    board,
    ai_finished_at,
    current=None
):

    current = japan_time(current)

    if not is_trading_day(current):

        raise MarketValidationError(
            "Exchange closed"
        )

    minutes = current.hour * 60 + current.minute

    if not (
        540 <= minutes < 690
        or 750 <= minutes < 930
    ):

        raise MarketValidationError(
            "Outside trading session"
        )

    symbol = stock["symbol"]

    if (
        str(info.get("Symbol")) != symbol
        or str(board.get("Symbol")) != symbol
    ):

        raise MarketValidationError(
            "Symbol mismatch"
        )

    if board.get("Exchange") != 1 or info.get("Exchange") != 1:

        raise MarketValidationError(
            "Invalid exchange"
        )

    if board.get("SecurityType") != 1:

        raise MarketValidationError(
            "Invalid security type"
        )

    if board.get("CurrentPriceStatus") != 1:

        raise MarketValidationError(
            "Unsupported current price status"
        )

    if info.get("PriceRangeGroup") not in (
        "10000", "10003"
    ):

        raise MarketValidationError(
            "Unsupported price range group"
        )


    unit = info.get("TradingUnit")

    if (
        not positive(unit)
        or int(unit) != unit
    ):

        raise MarketValidationError(
            "Invalid trading unit"
        )

    price = board.get("CurrentPrice")

    old_price = stock.get("current_price")

    if not positive(price) or not positive(old_price):

        raise MarketValidationError(
            "Invalid stock price"
        )

    price_age = validate_age(
        board.get("CurrentPriceTime"),
        current,
        C.MAX_QUOTE_AGE_SECONDS
    )

    ai_age = validate_age(
        ai_finished_at,
        current,
        C.MAX_AI_AGE_SECONDS
    )

    technical_age = validate_age(
        stock["intraday"].get("candle_time"),
        current,
        C.MAX_TECHNICAL_AGE_SECONDS
    )

    buy = board.get("Buy1") or {}
    sell = board.get("Sell1") or {}

    if (
        buy.get("Sign") != "0101"
        or sell.get("Sign") != "0101"
        or board.get("BidSign") != "0101"
        or board.get("AskSign") != "0101"
    ):

        raise MarketValidationError(
            "Non-normal quote"
        )


    bid = buy.get("Price")
    ask = sell.get("Price")

    if not positive(bid) or not positive(ask):

        raise MarketValidationError(
            "Missing best quote"
        )

    if ask <= bid:

        raise MarketValidationError(
            "Crossed or locked quotes"
        )

    bid_age = validate_age(
        buy.get("Time"),
        current,
        C.MAX_QUOTE_AGE_SECONDS
    )

    ask_age = validate_age(
        sell.get("Time"),
        current,
        C.MAX_QUOTE_AGE_SECONDS
    )

    spread = ask - bid

    midpoint = (ask + bid) / 2

    spread_ratio = spread / midpoint

    if spread_ratio > C.MAX_SPREAD_RATIO:

        raise MarketValidationError(
            "Spread too wide"
        )

    price_change_ratio = (
        ask / old_price - 1
    )

    if abs(price_change_ratio) > C.MAX_PRICE_CHANGE_RATIO:

        raise MarketValidationError(
            "Price changed since AI analysis"
        )

    volume = board.get("TradingVolume")

    if (
        not positive(volume)
        or volume < C.MIN_TRADING_VOLUME
    ):

        raise MarketValidationError(
            "Insufficient trading volume"
        )

    ask_quantity = sell.get("Qty")

    if (
        not positive(ask_quantity)
        or ask_quantity < unit
    ):

        raise MarketValidationError(
            "Insufficient ask quantity"
        )

    return {
        "symbol": symbol,
        "checked_at": current.isoformat(),
        "current_price": price,
        "bid": bid,
        "ask": ask,
        "ask_quantity": ask_quantity,
        "trading_unit": int(unit),
        "trading_volume": volume,
        "spread": spread,
        "spread_ratio": spread_ratio,
        "price_change_ratio": price_change_ratio,
        "price_age_seconds": price_age,
        "bid_age_seconds": bid_age,
        "ask_age_seconds": ask_age,
        "ai_age_seconds": ai_age,
        "technical_age_seconds": technical_age
    }

