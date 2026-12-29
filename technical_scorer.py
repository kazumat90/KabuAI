import math


def valid(value):

    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def score_technical(data):

    required = [
        "close",
        "sma_short",
        "sma_medium",
        "sma_long",
        "rsi",
        "macd",
        "macd_histogram",
        "previous_macd_histogram",
        "volume_ratio",
        "return_1",
        "return_5",
        "bb_position"
    ]

    missing = [
        key for key in required
        if not valid(data.get(key))
    ]

    if missing:
        raise ValueError(
            "Missing indicators: " + ", ".join(missing)
        )

    details = {}

    close = data["close"]

    # Moving averages: 30 points

    ma = 0

    if close > data["sma_short"]:
        ma += 10

    if data["sma_short"] > data["sma_medium"]:
        ma += 10

    if data["sma_medium"] > data["sma_long"]:
        ma += 10

    details["moving_average"] = ma

    # RSI: 15 points

    rsi = data["rsi"]

    if not 0 <= rsi <= 100:
        raise ValueError("Invalid RSI")

    if 50 <= rsi <= 65:
        points = 15

    elif 45 <= rsi < 50 or 65 < rsi <= 70:
        points = 10

    elif 35 <= rsi < 45 or 70 < rsi <= 80:
        points = 5

    else:
        points = 0

    details["rsi"] = points

    # MACD: 25 points

    macd = 0

    if data["macd"] > 0:
        macd += 10

    if data["macd_histogram"] > 0:
        macd += 10

    if (
        data["macd_histogram"]
        > data["previous_macd_histogram"]
    ):
        macd += 5

    details["macd"] = macd

    # Volume: 15 points

    ratio = data["volume_ratio"]

    if ratio >= 2:
        points = 15

    elif ratio >= 1.5:
        points = 12

    elif ratio >= 1:
        points = 8

    elif ratio >= 0.5:
        points = 4

    else:
        points = 0

    details["volume"] = points

    # Momentum: 10 points

    momentum = 0

    if data["return_1"] > 0:
        momentum += 5

    if data["return_5"] > 0:
        momentum += 5

    details["momentum"] = momentum

    # Bollinger Bands: 5 points

    position = data["bb_position"]

    if 0.5 <= position <= 0.9:
        points = 5

    elif 0.3 <= position <= 1:
        points = 2

    else:
        points = 0

    details["bollinger"] = points

    return {
        "score": sum(details.values()),
        "details": details
    }


def calculate_total_score(
    ranking_score,
    daily_score,
    intraday_score
):

    scores = [
        ranking_score,
        daily_score,
        intraday_score
    ]

    if not all(
        valid(v) and 0 <= v <= 100
        for v in scores
    ):
        raise ValueError("Invalid score")

    return round(
        ranking_score * 0.30
        + daily_score * 0.30
        + intraday_score * 0.40,
        2
    )
