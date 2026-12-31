class ExposureRiskError(Exception):
    pass


def require_integer(value, name, minimum=0):

    if type(value) is not int or value < minimum:
        raise ExposureRiskError(
            f"Invalid {name}"
        )

    return value


def calculate_position_risk(
    quantity,
    acquisition_cost,
    current_price,
    stop_price
):

    require_integer(quantity, "quantity", 1)

    require_integer(
        acquisition_cost,
        "acquisition cost",
        1
    )

    require_integer(
        current_price,
        "current price",
        1
    )

    require_integer(
        stop_price,
        "stop price",
        1
    )

    market_value = current_price * quantity

    stop_value = stop_price * quantity

    unrealized_pnl = (
        market_value - acquisition_cost
    )

    cost_based_risk = max(
        0,
        acquisition_cost - stop_value
    )

    market_based_risk = max(
        0,
        market_value - stop_value
    )

    stop_breached = (
        current_price <= stop_price
    )

    return {
        "quantity": quantity,
        "acquisition_cost": acquisition_cost,
        "market_value": market_value,
        "unrealized_pnl": unrealized_pnl,
        "stop_value": stop_value,
        "cost_based_risk": cost_based_risk,
        "market_based_risk": market_based_risk,
        "position_risk": max(
            cost_based_risk,
            market_based_risk
        ),
        "stop_breached": stop_breached
    }


def calculate_pending_risk(
    remaining_quantity,
    limit_price,
    stop_price
):

    require_integer(
        remaining_quantity,
        "remaining quantity",
        1
    )

    require_integer(
        limit_price,
        "limit price",
        1
    )

    require_integer(
        stop_price,
        "stop price",
        1
    )

    if stop_price >= limit_price:

        raise ExposureRiskError(
            "Stop must be below entry"
        )

    return {
        "remaining_quantity": remaining_quantity,

        "reserved_cash": (
            remaining_quantity * limit_price
        ),

        "pending_risk": (
            remaining_quantity
            * (limit_price - stop_price)
        )
    }
