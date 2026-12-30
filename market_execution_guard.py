from config import Config
from risk_config import RiskConfig as C

from market_calendar import (
    japan_time,
    is_morning_window
)

from market_validator import validate_age

from pipeline_database import get_latest_pipeline
from ai_database import get_latest_ai_run


class MarketExecutionError(Exception):
    pass


def validate_market_source(ai, pipeline):

    if (
        C.MODE != "PAPER"
        or Config.TRADING_MODE != "PAPER"
    ):

        raise MarketExecutionError(
            "PAPER mode required"
        )

    if not Config.KABU_API_ENABLED:

        raise MarketExecutionError(
            "API communication disabled"
        )

    current = japan_time()

    if not is_morning_window(current):

        raise MarketExecutionError(
            "Outside morning execution window"
        )

    if pipeline["result"].get(
        "execution_mode"
    ) != "LIVE":

        raise MarketExecutionError(
            "LIVE pipeline required"
        )

    latest_pipeline = get_latest_pipeline()

    if (
        latest_pipeline is None
        or latest_pipeline["status"] != "SUCCESS"
        or latest_pipeline["id"] != pipeline["id"]
    ):

        raise MarketExecutionError(
            "Source pipeline is not latest"
        )

    latest_ai = get_latest_ai_run()

    if (
        latest_ai is None
        or latest_ai["status"] != "SUCCESS"
        or latest_ai["id"] != ai["id"]
    ):

        raise MarketExecutionError(
            "Source AI run is not latest"
        )

    validate_age(
        ai["finished_at"],
        current,
        C.MAX_AI_AGE_SECONDS
    )

    validate_age(
        pipeline["finished_at"],
        current,
        C.MAX_TECHNICAL_AGE_SECONDS
    )

    return current
