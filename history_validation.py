import pandas as pd

from market_calendar import (
    previous_trading_day,
    japan_time
)


class HistoryValidationError(Exception):
    pass


def validate_history(
    daily,
    intraday,
    price_time,
    fetched_at
):

    price_time = japan_time(price_time)
    cutoff = japan_time(fetched_at)

    if daily.empty or intraday.empty:

        raise HistoryValidationError(
            "Empty history"
        )

    daily = daily.loc[
        daily.index.normalize()
        + pd.Timedelta(hours=15, minutes=30)
        <= cutoff
    ].copy()

    intraday = intraday.loc[
        intraday.index
        + pd.Timedelta(minutes=5)
        <= cutoff
    ].copy()

    if len(daily) < 75:

        raise HistoryValidationError(
            "Insufficient daily candles"
        )

    if len(intraday) < 60:

        raise HistoryValidationError(
            "Insufficient intraday candles"
        )

    expected_day = previous_trading_day(
        cutoff
    )

    if daily.index[-1].date() != expected_day:

        raise HistoryValidationError(
            "Previous session daily candle missing"
        )

    today = intraday.loc[
        intraday.index.date == cutoff.date()
    ]

    if today.empty:

        raise HistoryValidationError(
            "Today's intraday candles missing"
        )

    gap = (
        price_time
        - today.index[-1]
        - pd.Timedelta(minutes=5)
    ).total_seconds()

    if not 0 <= gap <= 900:

        raise HistoryValidationError(
            "Intraday candle time mismatch"
        )

    for df in [daily, intraday]:

        if "Stock Splits" not in df.columns:

            raise HistoryValidationError(
                "Missing split information"
            )

        if df["Stock Splits"].isna().any():

            raise HistoryValidationError(
                "Invalid split information"
            )

        if (df["Stock Splits"] != 0).any():

            raise HistoryValidationError(
                "Stock split detected"
            )

    return daily, intraday
