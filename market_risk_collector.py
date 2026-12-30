import time

from kabu_api import kabu_api
from risk_config import RiskConfig as C

from market_execution_guard import (
    validate_market_source
)

from market_validator import (
    validate_age,
    MarketValidationError
)

from market_risk import evaluate_market_trade


def reject_stock(stock, reason):

    return {
        "symbol": stock["symbol"],
        "name": stock["name"],
        "mode": "PAPER_MARKET_PLAN",
        "status": "REJECTED",
        "quantity": 0,
        "order_allowed": False,
        "reasons": [str(reason)]
    }


def evaluate_latest_market(
    stock,
    decision,
    ai,
    pipeline,
    **account
):

    current = validate_market_source(
        ai,
        pipeline
    )

    confidence = decision.get("confidence")

    if (
        decision.get("decision") != "BUY"
        or decision.get("symbol") != stock["symbol"]
        or type(confidence) is not int
        or not C.MIN_AI_CONFIDENCE <= confidence <= 100
    ):

        return reject_stock(
            stock,
            "Invalid or insufficient AI decision"
        )

    try:

        validate_age(
            stock["intraday"]["candle_time"],
            current,
            C.MAX_TECHNICAL_AGE_SECONDS
        )

    except MarketValidationError as error:

        return reject_stock(stock, error)

    symbol = stock["symbol"]

    kabu_api.authenticate()

    validate_market_source(ai, pipeline)

    info = kabu_api.get_symbol(
        symbol,
        exchange=1
    )

    time.sleep(0.5)

    validate_market_source(ai, pipeline)

    board = kabu_api.get_board(
        symbol,
        exchange=1
    )

    current = validate_market_source(
        ai,
        pipeline
    )

    result = evaluate_market_trade(
        stock=stock,
        decision=decision,
        info=info,
        board=board,
        ai_finished_at=ai["finished_at"],
        current=current,
        **account
    )

    result["market_source"] = {
        "symbol_info": info,
        "board": board,
        "evaluated_at": current.isoformat()
    }

    return result
