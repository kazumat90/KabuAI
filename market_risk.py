from copy import deepcopy

from market_validator import (
    validate_market,
    MarketValidationError
)

from risk_manager import evaluate_trade


def evaluate_market_trade(
    stock,
    decision,
    info,
    board,
    ai_finished_at,
    current=None,
    **account
):

    try:

        market = validate_market(
            stock,
            info,
            board,
            ai_finished_at,
            current
        )

    except MarketValidationError as error:

        return {
            "symbol": stock["symbol"],
            "name": stock["name"],
            "mode": "PAPER_MARKET_PLAN",
            "status": "REJECTED",
            "quantity": 0,
            "order_allowed": False,
            "reasons": [str(error)]
        }

    updated = deepcopy(stock)

    updated["current_price"] = market["ask"]

    updated["minimum_cost"] = (
        market["ask"] * market["trading_unit"]
    )

    result = evaluate_trade(
        updated,
        decision,
        **account
    )

    result["mode"] = "PAPER_MARKET_PLAN"

    result["market"] = market

    if result["status"] == "APPROVED":

        if result["quantity"] > market["ask_quantity"]:

            return {
                "symbol": stock["symbol"],
                "name": stock["name"],
                "mode": "PAPER_MARKET_PLAN",
                "status": "REJECTED",
                "quantity": 0,
                "order_allowed": False,
                "market": market,
                "reasons": [
                    "Insufficient ask quantity for plan"
                ]
            }

        result["reasons"] = [
            "Market and risk checks passed"
        ]

    return result
