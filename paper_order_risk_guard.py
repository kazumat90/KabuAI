from decimal import Decimal

from risk_config import RiskConfig as C


class OrderRiskError(Exception):
    pass


def require_integer(value, name, minimum=0):

    if type(value) is not int or value < minimum:

        raise OrderRiskError(
            f"Invalid {name}"
        )

    return value


def evaluate_order_batch(
    equity,
    available_cash,
    current_exposure,
    daily_risk_used,
    occupied_symbols,
    orders
):

    require_integer(equity, "equity", 1)

    require_integer(
        available_cash,
        "available cash"
    )

    require_integer(
        current_exposure,
        "current exposure"
    )

    require_integer(
        daily_risk_used,
        "daily risk used"
    )

    if available_cash > equity:

        raise OrderRiskError(
            "Available cash exceeds equity"
        )

    symbols = set(occupied_symbols)

    total_investment = 0
    total_risk = 0

    reasons = []

    for order in orders:

        symbol = order["symbol"]

        if (
            not isinstance(symbol, str)
            or len(symbol) != 4
            or not symbol.isascii()
            or not symbol.isalnum()
        ):

            raise OrderRiskError(
                "Invalid symbol"
            )

        quantity = require_integer(
            order["quantity"],
            "quantity",
            1
        )

        entry = require_integer(
            order["entry_price"],
            "entry price",
            1
        )

        stop = require_integer(
            order["stop_price"],
            "stop price",
            1
        )

        if stop >= entry:

            raise OrderRiskError(
                "Invalid stop price"
            )

        investment = quantity * entry

        estimated_loss = (
            quantity * (entry - stop)
        )

        if symbol in symbols:

            reasons.append(
                f"{symbol}: Duplicate exposure"
            )

        symbols.add(symbol)

        if (
            Decimal(investment)
            > Decimal(equity)
            * Decimal(str(C.MAX_POSITION_RATIO))
        ):

            reasons.append(
                f"{symbol}: Position ratio exceeded"
            )

        if (
            Decimal(estimated_loss)
            > Decimal(equity)
            * Decimal(str(C.MAX_TRADE_RISK_RATIO))
        ):

            reasons.append(
                f"{symbol}: Trade risk exceeded"
            )

        total_investment += investment
        total_risk += estimated_loss

    projected_exposure = (
        current_exposure + total_investment
    )

    projected_risk = (
        daily_risk_used + total_risk
    )

    if total_investment > available_cash:

        reasons.append(
            "Insufficient available cash"
        )

    if (
        Decimal(projected_exposure)
        > Decimal(equity)
        * Decimal(str(C.MAX_EXPOSURE_RATIO))
    ):

        reasons.append(
            "Total exposure exceeded"
        )

    if (
        Decimal(projected_risk)
        > Decimal(equity)
        * Decimal(str(C.MAX_DAILY_RISK_RATIO))
    ):

        reasons.append(
            "Daily risk limit exceeded"
        )

    if len(symbols) > C.MAX_POSITIONS:

        reasons.append(
            "Position count exceeded"
        )

    return {
        "mode": "PAPER",
        "eligible": not reasons,
        "reasons": reasons,
        "order_count": len(orders),
        "total_investment": total_investment,
        "total_estimated_risk": total_risk,
        "projected_exposure": projected_exposure,
        "projected_daily_risk": projected_risk,
        "remaining_cash": (
            available_cash - total_investment
        ),
        "projected_position_count": len(symbols),
        "order_allowed": False
    }
