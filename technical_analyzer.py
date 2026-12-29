import math

import numpy as np
import pandas as pd


class TechnicalError(Exception):
    pass


def wilder_average(series, period=14):

    result = pd.Series(
        np.nan,
        index=series.index,
        dtype=float
    )

    values = series.dropna()

    if len(values) < period:
        return result

    average = float(
        values.iloc[:period].mean()
    )

    result.loc[values.index[period - 1]] = average

    for index, value in values.iloc[period:].items():

        average = (
            average * (period - 1) + value
        ) / period

        result.loc[index] = average

    return result


def calculate_rsi(close, period=14):

    delta = close.diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = wilder_average(gain, period)
    avg_loss = wilder_average(loss, period)

    rs = avg_gain / avg_loss.replace(0, np.nan)

    rsi = 100 - (100 / (1 + rs))

    rsi = rsi.mask(
        (avg_loss == 0) & (avg_gain > 0),
        100
    )

    rsi = rsi.mask(
        (avg_loss == 0) & (avg_gain == 0),
        50
    )

    return rsi


def calculate_atr(df, period=14):

    previous_close = df["close"].shift(1)

    true_range = pd.concat([
        df["high"] - df["low"],
        (df["high"] - previous_close).abs(),
        (df["low"] - previous_close).abs()
    ], axis=1).max(axis=1)

    return wilder_average(
        true_range,
        period
    )


def calculate_indicators(df, interval="1d"):

    periods = {
        "1d": (5, 25, 75),
        "5m": (5, 20, 60)
    }

    if interval not in periods:
        raise TechnicalError("Invalid interval")

    short, medium, long = periods[interval]

    required = [
        "open", "high", "low",
        "close", "volume"
    ]

    if not all(c in df.columns for c in required):
        raise TechnicalError("Missing OHLCV columns")

    if len(df) < long:
        raise TechnicalError(
            f"Insufficient candles: {len(df)}"
        )

    df = df.copy().sort_index()

    if not df.index.is_unique:
        raise TechnicalError("Duplicate timestamps")

    df[required] = df[required].astype(float)

    if not np.isfinite(
        df[required].to_numpy()
    ).all():
        raise TechnicalError("Invalid OHLCV values")

    if (df["close"] <= 0).any():
        raise TechnicalError("Invalid close price")

    close = df["close"]
    volume = df["volume"]

    # Moving averages

    df["sma_short"] = close.rolling(short).mean()
    df["sma_medium"] = close.rolling(medium).mean()
    df["sma_long"] = close.rolling(long).mean()

    # RSI

    df["rsi"] = calculate_rsi(close, 14)

    # MACD

    ema12 = close.ewm(
        span=12,
        adjust=False,
        min_periods=12
    ).mean()

    ema26 = close.ewm(
        span=26,
        adjust=False,
        min_periods=26
    ).mean()

    df["macd"] = ema12 - ema26

    df["macd_signal"] = df["macd"].ewm(
        span=9,
        adjust=False,
        min_periods=9
    ).mean()

    df["macd_histogram"] = (
        df["macd"] - df["macd_signal"]
    )

    # ATR

    df["atr"] = calculate_atr(df, 14)

    df["atr_rate"] = (
        df["atr"] / close * 100
    )

    # Bollinger Bands

    df["bb_middle"] = close.rolling(20).mean()

    std = close.rolling(20).std(ddof=0)

    df["bb_upper"] = df["bb_middle"] + 2 * std
    df["bb_lower"] = df["bb_middle"] - 2 * std

    width = (
        df["bb_upper"] - df["bb_lower"]
    ).replace(0, np.nan)

    df["bb_position"] = (
        (close - df["bb_lower"]) / width
    )

    # Volume

    df["volume_ma20"] = (
        volume.shift(1).rolling(20).mean()
    )

    df["volume_ratio"] = (
        volume /
        df["volume_ma20"].replace(0, np.nan)
    )

    # Price momentum

    df["return_1"] = (
        close.pct_change(1) * 100
    )

    df["return_5"] = (
        close.pct_change(5) * 100
    )

    df["sma_medium_rate"] = (
        close / df["sma_medium"] - 1
    ) * 100

    return df


def finite_value(value):

    try:

        value = float(value)

        if math.isfinite(value):
            return round(value, 6)

    except (TypeError, ValueError):
        pass

    return None


def analyze_history(df, interval="1d"):

    calculated = calculate_indicators(
        df,
        interval
    )

    latest = calculated.iloc[-1]
    previous = calculated.iloc[-2]

    columns = [
        "close",
        "sma_short",
        "sma_medium",
        "sma_long",
        "rsi",
        "macd",
        "macd_signal",
        "macd_histogram",
        "atr",
        "atr_rate",
        "bb_middle",
        "bb_upper",
        "bb_lower",
        "bb_position",
        "volume",
        "volume_ma20",
        "volume_ratio",
        "return_1",
        "return_5",
        "sma_medium_rate"
    ]

    result = {
        key: finite_value(latest[key])
        for key in columns
    }

    result["interval"] = interval
    result["candle_count"] = len(calculated)

    result["candle_time"] = (
        calculated.index[-1].isoformat()
    )

    result["previous_macd_histogram"] = (
        finite_value(previous["macd_histogram"])
    )

    result["bullish_alignment"] = bool(
        latest["sma_short"]
        > latest["sma_medium"]
        > latest["sma_long"]
    )

    result["bearish_alignment"] = bool(
        latest["sma_short"]
        < latest["sma_medium"]
        < latest["sma_long"]
    )

    return result
