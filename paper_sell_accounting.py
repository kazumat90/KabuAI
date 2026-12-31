class SellAccountingError(Exception):
    pass


MAX_INTEGER = 9223372036854775807


def require_integer(value, name, minimum=0):

    if (
        type(value) is not int
        or value < minimum
        or value > MAX_INTEGER
    ):

        raise SellAccountingError(
            f"Invalid {name}"
        )

    return value


def calculate_sell_accounting(
    position_quantity,
    acquisition_cost,
    sell_quantity,
    sell_price,
    fee=0
):

    require_integer(
        position_quantity,
        "position quantity",
        1
    )

    require_integer(
        acquisition_cost,
        "acquisition cost",
        1
    )

    require_integer(
        sell_quantity,
        "sell quantity",
        1
    )

    require_integer(
        sell_price,
        "sell price",
        1
    )

    require_integer(
        fee,
        "fee"
    )

    if sell_quantity > position_quantity:

        raise SellAccountingError(
            "Sell quantity exceeds position"
        )

    if sell_quantity == position_quantity:

        allocated_cost = acquisition_cost

    else:

        allocated_cost = (
            acquisition_cost * sell_quantity
            // position_quantity
        )

    remaining_quantity = (
        position_quantity - sell_quantity
    )

    remaining_cost = (
        acquisition_cost - allocated_cost
    )

    if allocated_cost <= 0:

        raise SellAccountingError(
            "Invalid allocated acquisition cost"
        )

    if remaining_quantity > 0 and remaining_cost <= 0:

        raise SellAccountingError(
            "Invalid remaining acquisition cost"
        )

    gross_amount = sell_price * sell_quantity

    require_integer(
        gross_amount,
        "gross amount",
        1
    )

    if fee > gross_amount:

        raise SellAccountingError(
            "Fee exceeds proceeds"
        )

    cash_delta = gross_amount - fee

    realized_pnl = (
        cash_delta - allocated_cost
    )

    return {
        "sell_quantity": sell_quantity,
        "sell_price": sell_price,
        "gross_amount": gross_amount,
        "fee": fee,
        "allocated_cost": allocated_cost,
        "cash_delta": cash_delta,
        "realized_pnl": realized_pnl,
        "remaining_quantity": remaining_quantity,
        "remaining_cost": remaining_cost
    }
