from paper_database import to_minor, from_minor


def value_position(position, board):

    quantity = position["quantity"]

    if type(quantity) is not int or quantity <= 0:
        raise ValueError("Invalid position quantity")

    if board.get("Symbol") != position["symbol"]:
        raise ValueError("Symbol mismatch")

    cost = to_minor(
        position["acquisition_cost"]
    )

    if cost <= 0:
        raise ValueError("Invalid acquisition cost")

    level = board.get("Buy1") or {}

    price = level.get("Price")

    if price is None or level.get("Sign") != "0101":

        return {
            "symbol": position["symbol"],
            "quantity": quantity,
            "valuation_ready": False,
            "market_value": None,
            "unrealized_pnl": None
        }

    price = to_minor(price)

    if price <= 0:
        raise ValueError("Invalid market price")

    market_value = quantity * price

    pnl = market_value - cost

    return {
        "symbol": position["symbol"],
        "name": position.get("symbol_name"),
        "quantity": quantity,
        "valuation_ready": True,
        "average_price": (
            from_minor(cost) / quantity
        ),
        "current_price": from_minor(price),
        "acquisition_cost": from_minor(cost),
        "market_value": from_minor(market_value),
        "unrealized_pnl": from_minor(pnl),
        "unrealized_pnl_rate": round(
            pnl / cost * 100,
            4
        )
    }
