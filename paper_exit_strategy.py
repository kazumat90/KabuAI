from paper_database import to_minor


def evaluate_exit(
    current_price,
    stop_price,
    target_price,
    end_of_day=False
):

    if end_of_day:

        return {
            "exit": True,
            "reason": "END_OF_DAY"
        }

    if current_price is None:

        return {
            "exit": False,
            "reason": "NO_QUOTE"
        }

    price = to_minor(current_price)
    stop = to_minor(stop_price)
    target = to_minor(target_price)

    if not 0 < stop < target:
        raise ValueError("Invalid exit prices")

    if price <= 0:
        raise ValueError("Invalid current price")

    if price <= stop:

        return {
            "exit": True,
            "reason": "STOP_LOSS"
        }

    if price >= target:

        return {
            "exit": True,
            "reason": "TAKE_PROFIT"
        }

    return {
        "exit": False,
        "reason": "HOLD"
    }
