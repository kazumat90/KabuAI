from market_calendar import japan_time, is_trading_day
from market_validator import validate_age, MarketValidationError
from paper_database import to_minor
from risk_config import RiskConfig


def is_market_open(current=None):

    current = japan_time(current)

    minutes = current.hour * 60 + current.minute

    return (
        is_trading_day(current)
        and (
            540 <= minutes < 690
            or 750 <= minutes < 930
        )
    )


def validate_board(symbol, board, current=None):

    current = japan_time(current)

    if not is_market_open(current):
        raise MarketValidationError("Market closed")

    if (
        board.get("Symbol") != symbol
        or board.get("Exchange") != 1
        or board.get("SecurityType") != 1
    ):
        raise MarketValidationError("Invalid board identity")

    bid = board.get("Buy1") or {}
    ask = board.get("Sell1") or {}

    for level in (bid, ask):

        if level.get("Sign") != "0101":
            raise MarketValidationError("Non-normal quote")

        validate_age(
            level.get("Time"),
            current,
            RiskConfig.MAX_QUOTE_AGE_SECONDS
        )

        if to_minor(level.get("Price")) <= 0:
            raise MarketValidationError("Invalid quote price")

    if to_minor(bid["Price"]) >= to_minor(ask["Price"]):
        raise MarketValidationError("Crossed or locked board")

    return current
