import math

from decimal import Decimal

from tick_size import (
    round_price,
    is_valid_price,
    TickSizeError
)

from risk_config import RiskConfig as C


class RiskError(Exception):
    pass


def positive(value):

    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and value > 0
    )


def nonnegative(value):

    return (
        type(value) in (int, float)
        and math.isfinite(value)
        and value >= 0
    )


def evaluate_trade(
    stock,
    decision,
    equity,
    available_cash,
    current_exposure=0,
    daily_risk_used=0,
    position_count=0, price_range_group=None
):

    if C.MODE != "PAPER":

        raise RiskError("PAPER mode required")

    symbol = stock["symbol"]

    result = {
        "symbol": symbol,
        "name": stock["name"],
        "mode": "HISTORICAL_PLAN",
        "status": "REJECTED",
        "quantity": 0,
        "order_allowed": False,
        "reasons": []
    }

    def reject(reason):

        result["reasons"].append(reason)

        return result

    if decision.get("symbol") != symbol:

        return reject("Symbol mismatch")

    if decision.get("decision") != "BUY":

        return reject("AI decision is not BUY")

    confidence = decision.get("confidence")

    if (
        type(confidence) is not int
        or not C.MIN_AI_CONFIDENCE <= confidence <= 100
    ):

        return reject("Insufficient AI confidence")

    if not positive(equity):

        return reject("Invalid equity")

    if not all(
        nonnegative(value)
        for value in (
            available_cash,
            current_exposure,
            daily_risk_used
        )
    ):

        return reject("Invalid account values")

    if (
        type(position_count) is not int
        or position_count < 0
    ):

        return reject("Invalid position count")

    if position_count >= C.MAX_POSITIONS:

        return reject("Position limit reached")

    price = stock.get("current_price")

    minimum_cost = stock.get("minimum_cost")

    atr = stock.get("intraday", {}).get("atr")

    if not positive(price):

        return reject("Invalid price")

    if not positive(minimum_cost):

        return reject("Invalid minimum cost")

    if not positive(atr):

        return reject("Invalid ATR")

    raw_unit = minimum_cost / price

    if not math.isfinite(raw_unit):

        return reject("Invalid trading unit")

    unit = round(raw_unit)

    if (
        unit <= 0
        or not math.isclose(
            raw_unit,
            unit,
            rel_tol=0,
            abs_tol=0.000001
        )
    ):

        return reject("Invalid trading unit")

    stop_distance = max(
        atr * C.ATR_MULTIPLIER,
        price * C.MIN_STOP_RATIO
    )

    stop_ratio = stop_distance / price

    if stop_ratio > C.MAX_STOP_RATIO:

        return reject("Stop distance too large")

    stop_price = price - stop_distance

    target_price = (
        price
        + stop_distance * C.RISK_REWARD_RATIO
    )

    if price_range_group is not None:

        try:

            if not is_valid_price(
                price,
                price_range_group
            ):

                return reject("Invalid entry tick")

            entry = Decimal(str(price))

            distance = max(
                Decimal(str(atr))
                * Decimal(str(C.ATR_MULTIPLIER)),
                entry
                * Decimal(str(C.MIN_STOP_RATIO))
            )

            stop = round_price(
                entry - distance,
                price_range_group,
                "DOWN"
            )

            distance = entry - stop

            target = round_price(
                entry + distance
                * Decimal(str(C.RISK_REWARD_RATIO)),
                price_range_group,
                "UP"
            )

            stop_price = float(stop)
            target_price = float(target)
            stop_distance = float(distance)
            stop_ratio = stop_distance / price

        except TickSizeError as error:

            return reject(str(error))

        if stop_ratio > C.MAX_STOP_RATIO:

            return reject(
                "Rounded stop distance too large"
            )


    if stop_price <= 0:

        return reject("Invalid stop price")

    remaining_exposure = max(
        0,
        equity * C.MAX_EXPOSURE_RATIO
        - current_exposure
    )

    capital_limit = min(
        available_cash,
        equity * C.MAX_POSITION_RATIO,
        remaining_exposure
    )

    remaining_daily_risk = max(
        0,
        equity * C.MAX_DAILY_RISK_RATIO
        - daily_risk_used
    )

    risk_limit = min(
        equity * C.MAX_TRADE_RISK_RATIO,
        remaining_daily_risk
    )

    quantity_by_capital = (
        math.floor(
            capital_limit / price / unit
        ) * unit
    )

    quantity_by_risk = (
        math.floor(
            risk_limit / stop_distance / unit
        ) * unit
    )

    quantity = min(
        quantity_by_capital,
        quantity_by_risk
    )

    if quantity < unit:

        return reject(
            "Insufficient capital or risk budget"
        )

    investment = price * quantity

    estimated_loss = stop_distance * quantity

    estimated_profit = (
        target_price - price
    ) * quantity

    result.update({
        "status": "APPROVED",
        "entry_price": price,
        "trading_unit": unit,
        "quantity": quantity,
        "investment": investment,
        "atr": atr,
        "stop_distance": stop_distance,
        "stop_price": stop_price,
        "target_price": target_price,
        "stop_ratio": stop_ratio,
        "estimated_loss": estimated_loss,
        "estimated_profit": estimated_profit,
        "risk_reward_ratio": (
            estimated_profit / estimated_loss
        ),
        "confidence": confidence,
        "reasons": [
            "Historical capital and risk checks passed"
        ]
    })

    return result

