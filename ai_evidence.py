import math


def valid(value):

    return (
        type(value) in (int, float)
        and math.isfinite(value)
    )


def build_evidence(stock):

    evidence = {}

    for key, label in (
        ("daily", "日足"),
        ("intraday", "5分足")
    ):

        data = stock[key]

        def add(code, message):

            evidence[f"{key.upper()}_{code}"] = (
                f"{label}：{message}"
            )

        rsi = data.get("rsi")

        if valid(rsi):

            if rsi >= 70:
                add("RSI_HIGH", f"RSI過熱圏 {rsi:.1f}")

            elif rsi >= 50:
                add("RSI_POSITIVE", f"RSI 50以上 {rsi:.1f}")

            elif rsi <= 30:
                add("RSI_LOW", f"RSI売られ過ぎ圏 {rsi:.1f}")

            else:
                add("RSI_WEAK", f"RSI 50未満 {rsi:.1f}")

        histogram = data.get("macd_histogram")

        previous = data.get(
            "previous_macd_histogram"
        )

        if valid(histogram):

            if histogram > 0:
                add("MACD_POSITIVE", "MACDヒストグラム正")

            elif histogram < 0:
                add("MACD_NEGATIVE", "MACDヒストグラム負")

        if valid(histogram) and valid(previous):

            if histogram > previous:
                add("MACD_RISING", "MACDヒストグラム上昇")

            elif histogram < previous:
                add("MACD_FALLING", "MACDヒストグラム低下")

        if data.get("bullish_alignment") is True:

            add("BULLISH", "移動平均線の上昇配列")

        if data.get("bearish_alignment") is True:

            add("BEARISH", "移動平均線の下降配列")

        volume = data.get("volume_ratio")

        if valid(volume):

            if volume >= 1.5:

                add(
                    "VOLUME_HIGH",
                    f"出来高が平均の{volume:.2f}倍"
                )

            elif volume < 0.5:

                add(
                    "VOLUME_LOW",
                    f"出来高が平均の{volume:.2f}倍"
                )

        change = data.get("return_5")

        if valid(change):

            if change > 0:

                add(
                    "MOMENTUM_UP",
                    f"直近5本の騰落率 +{change:.2f}%"
                )

            elif change < 0:

                add(
                    "MOMENTUM_DOWN",
                    f"直近5本の騰落率 {change:.2f}%"
                )

    score = stock["total_score"]

    if valid(score):

        evidence["TOTAL_SCORE"] = (
            f"総合スコア {score:.2f}"
        )

    return evidence
