from decimal import Decimal, ROUND_FLOOR

from paper_exposure_risk import (
    require_integer,
    calculate_position_risk,
    calculate_pending_risk,
    ExposureRiskError
)

from risk_config import RiskConfig as C


def calculate_portfolio_risk(
    cash_balance,
    reserved_cash,
    daily_realized_loss,
    positions,
    pending_orders
):

    require_integer(cash_balance, "cash balance")

    require_integer(reserved_cash, "reserved cash")

    require_integer(
        daily_realized_loss,
        "daily realized loss"
    )

    if reserved_cash > cash_balance:

        raise ExposureRiskError(
            "Reserved cash exceeds cash balance"
        )

    position_results = []

    pending_results = []

    symbols = set()

    market_value = 0
    acquisition_cost = 0
    open_risk = 0
    pending_risk = 0
    expected_reserved = 0

    stop_breached = False

    for position in positions:

        symbol = position["symbol"]

        if not isinstance(symbol, str) or not symbol:
            raise ExposureRiskError("Invalid symbol")

        if symbol in symbols:
            raise ExposureRiskError(
                "Duplicate position"
            )

        result = calculate_position_risk(
            position["quantity"],
            position["acquisition_cost"],
            position["current_price"],
            position["stop_price"]
        )

        result["symbol"] = symbol

        position_results.append(result)

        symbols.add(symbol)

        market_value += result["market_value"]

        acquisition_cost += result[
            "acquisition_cost"
        ]

        open_risk += result["position_risk"]

        stop_breached |= result["stop_breached"]

    order_ids = set()

    for order in pending_orders:

        order_id = require_integer(
            order["order_id"],
            "order ID",
            1
        )

        if order_id in order_ids:

            raise ExposureRiskError(
                "Duplicate pending order"
            )

        order_ids.add(order_id)

        symbol = order["symbol"]

        if not isinstance(symbol, str) or not symbol:
            raise ExposureRiskError("Invalid symbol")

        result = calculate_pending_risk(
            order["remaining_quantity"],
            order["limit_price"],
            order["stop_price"]
        )

        result["symbol"] = symbol

        result["order_id"] = order_id

        pending_results.append(result)

        symbols.add(symbol)

        pending_risk += result["pending_risk"]

        expected_reserved += result["reserved_cash"]

    if expected_reserved != reserved_cash:

        raise ExposureRiskError(
            "Pending reservation mismatch"
        )

    market_equity = cash_balance + market_value

    if market_equity <= 0:

        raise ExposureRiskError(
            "Invalid market equity"
        )

    book_equity = cash_balance + acquisition_cost

    committed_exposure = (
        max(market_value, acquisition_cost)
        + reserved_cash
    )

    risk_used = (
        daily_realized_loss
        + open_risk
        + pending_risk
    )

    # Do not increase risk limits using
    # unrealized gains.

    risk_equity = min(
        market_equity,
        book_equity
    )

    daily_limit = int(
        (
            Decimal(risk_equity)
            * Decimal(str(C.MAX_DAILY_RISK_RATIO))
        ).to_integral_value(
            rounding=ROUND_FLOOR
        )
    )

    remaining_risk = max(
        0,
        daily_limit - risk_used
    )

    reasons = []

    if stop_breached:
        reasons.append("Stop price breached")

    if remaining_risk <= 0:
        reasons.append("Daily risk limit reached")

    if len(symbols) >= C.MAX_POSITIONS:
        reasons.append("Position limit reached")

    if cash_balance == reserved_cash:
        reasons.append("No available cash")

    if (
        Decimal(committed_exposure)
        >= Decimal(risk_equity)
        * Decimal(str(C.MAX_EXPOSURE_RATIO))
    ):
        reasons.append("Exposure limit reached")

    return {
        "cash_balance": cash_balance,
        "reserved_cash": reserved_cash,
        "available_cash": (
            cash_balance - reserved_cash
        ),
        "market_value": market_value,
        "market_equity": market_equity,
        "book_equity": book_equity,
        "risk_equity": risk_equity,
        "unrealized_pnl": (
            market_value - acquisition_cost
        ),
        "committed_exposure": committed_exposure,
        "daily_realized_loss": daily_realized_loss,
        "open_position_risk": open_risk,
        "pending_order_risk": pending_risk,
        "daily_risk_used": risk_used,
        "daily_risk_limit": daily_limit,
        "remaining_daily_risk": remaining_risk,
        "occupied_symbol_count": len(symbols),
        "occupied_symbols": sorted(symbols),
        "stop_breached": stop_breached,
        "new_buy_risk_eligible": not reasons,
        "blocking_reasons": reasons,
        "positions": position_results,
        "pending_orders": pending_results,
        "order_allowed": False
    }
