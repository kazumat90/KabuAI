from decimal import (
    Decimal,
    ROUND_FLOOR,
    ROUND_CEILING
)


class TickSizeError(Exception):
    pass


TICK_TABLE = {

    "10000": [
        ("3000", "1"),
        ("5000", "5"),
        ("30000", "10"),
        ("50000", "50"),
        ("300000", "100"),
        ("500000", "500"),
        ("3000000", "1000"),
        ("5000000", "5000"),
        ("30000000", "10000"),
        ("50000000", "50000"),
        ("Infinity", "100000")
    ],

    "10003": [
        ("1000", "0.1"),
        ("3000", "0.5"),
        ("10000", "1"),
        ("30000", "5"),
        ("100000", "10"),
        ("300000", "50"),
        ("1000000", "100"),
        ("3000000", "500"),
        ("10000000", "1000"),
        ("30000000", "5000"),
        ("Infinity", "10000")
    ]
}


def decimal_price(value):

    try:

        price = Decimal(str(value))

    except Exception:

        raise TickSizeError(
            "Invalid price"
        ) from None

    if not price.is_finite() or price <= 0:

        raise TickSizeError(
            "Invalid price"
        )

    return price


def get_tick_size(price, group):

    price = decimal_price(price)

    if group not in TICK_TABLE:

        raise TickSizeError(
            "Unsupported price range group"
        )

    for upper, tick in TICK_TABLE[group]:

        if price <= Decimal(upper):

            return Decimal(tick)

    raise TickSizeError(
        "Tick size not found"
    )


def round_price(price, group, direction):

    price = decimal_price(price)

    if direction == "DOWN":

        rounding = ROUND_FLOOR

    elif direction == "UP":

        rounding = ROUND_CEILING

    else:

        raise TickSizeError(
            "Invalid rounding direction"
        )

    tick = get_tick_size(price, group)

    rounded = (
        (price / tick).to_integral_value(
            rounding=rounding
        ) * tick
    )

    if rounded <= 0:

        raise TickSizeError(
            "Rounded price is invalid"
        )

    if rounded % get_tick_size(rounded, group) != 0:

        raise TickSizeError(
            "Invalid rounded tick"
        )

    return rounded


def is_valid_price(price, group):

    price = decimal_price(price)

    tick = get_tick_size(price, group)

    return price % tick == 0
