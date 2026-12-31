from paper_database import to_minor, from_minor


def match_order(
    side,
    order_type,
    remaining_quantity,
    trading_unit,
    board,
    limit_price=None,
    stop_price=None
):

    if side not in ("BUY", "SELL"):
        raise ValueError("Invalid side")

    if order_type not in ("LIMIT", "MARKET"):
        raise ValueError("Invalid order type")

    if (
        type(remaining_quantity) is not int
        or remaining_quantity <= 0
        or type(trading_unit) is not int
        or trading_unit <= 0
        or remaining_quantity % trading_unit != 0
    ):
        raise ValueError("Invalid quantity")

    if side == "BUY" and order_type != "LIMIT":
        raise ValueError("BUY requires LIMIT")

    limit = (
        to_minor(limit_price)
        if order_type == "LIMIT"
        else None
    )

    if limit is not None and limit <= 0:
        raise ValueError("Invalid limit price")

    stop = (
        to_minor(stop_price)
        if stop_price is not None
        else None
    )

    if side == "BUY" and (
        stop is None or not 0 < stop < limit
    ):
        raise ValueError("Invalid stop price")

    level = board.get(
        "Sell1" if side == "BUY" else "Buy1"
    )

    def unmatched(reason):

        return {
            "matched": False,
            "reason": reason,
            "fill_quantity": 0,
            "fill_price": None,
            "remaining_quantity": remaining_quantity,
            "gross_amount": 0,
            "order_allowed": False
        }

    if not isinstance(level, dict):
        return unmatched("NO_QUOTE")

    price = level.get("Price")
    quantity = level.get("Qty")

    if price is None or quantity is None:
        return unmatched("NO_QUOTE")

    if (
        type(quantity) not in (int, float)
        or quantity < 0
        or quantity != int(quantity)
    ):
        raise ValueError("Invalid quote quantity")

    if level.get("Sign") != "0101":
        return unmatched("NON_NORMAL_QUOTE")

    price = to_minor(price)

    if price <= 0:
        return unmatched("NO_QUOTE")

    if side == "BUY":

        if price > limit:
            return unmatched("LIMIT_NOT_REACHED")

        if price <= stop:
            return unmatched("STOP_BREACHED")

    elif order_type == "LIMIT":

        if price < limit:
            return unmatched("LIMIT_NOT_REACHED")

    fill_quantity = (
        min(
            remaining_quantity,
            int(quantity)
        )
        // trading_unit
        * trading_unit
    )

    if fill_quantity <= 0:
        return unmatched("INSUFFICIENT_LIQUIDITY")

    return {
        "matched": True,
        "reason": "MATCHED",
        "fill_quantity": fill_quantity,
        "fill_price": from_minor(price),
        "remaining_quantity": (
            remaining_quantity - fill_quantity
        ),
        "gross_amount": from_minor(
            price * fill_quantity
        ),
        "order_allowed": False
    }
