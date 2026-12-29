import re

import numpy as np
import pandas as pd
import yfinance as yf


class HistoryError(Exception):
    pass


class YahooHistoryProvider:

    SOURCE = "YAHOO_FINANCE"

    REQUIRED_COLUMNS = [
        "Open",
        "High",
        "Low",
        "Close",
        "Volume"
    ]

    def fetch(self, symbol, interval="1d"):

        symbol = str(symbol).strip().upper()

        if not re.fullmatch(r"[0-9A-Z]{4}", symbol):
            raise HistoryError("Invalid symbol")

        periods = {
            "1d": "6mo",
            "5m": "5d"
        }

        if interval not in periods:
            raise HistoryError("Invalid interval")

        try:

            ticker = yf.Ticker(symbol + ".T")

            df = ticker.history(
                period=periods[interval],
                interval=interval,
                auto_adjust=False,
                actions=True,
                timeout=15,
                raise_errors=True
            )

        except Exception as error:

            raise HistoryError(
                f"{symbol} {interval}: {type(error).__name__}"
            ) from None

        if df.empty:
            raise HistoryError("Empty history")

        if not all(
            col in df.columns
            for col in self.REQUIRED_COLUMNS
        ):
            raise HistoryError("Missing OHLCV columns")

        df = df.copy()

        if not isinstance(df.index, pd.DatetimeIndex):
            raise HistoryError("Invalid datetime index")

        if df.index.tz is None:
            raise HistoryError("Missing timezone")

        df.index = df.index.tz_convert("Asia/Tokyo")

        df = df[~df.index.duplicated(keep="last")]
        df = df.sort_index()

        for col in self.REQUIRED_COLUMNS:

            df[col] = pd.to_numeric(
                df[col],
                errors="coerce"
            )

        df = df.replace(
            [np.inf, -np.inf],
            np.nan
        )

        df = df.dropna(
            subset=self.REQUIRED_COLUMNS
        )

        valid = (
            (df["Open"] > 0)
            & (df["High"] > 0)
            & (df["Low"] > 0)
            & (df["Close"] > 0)
            & (df["Volume"] >= 0)
            & (df["High"] >= df["Low"])
            & (df["High"] >= df["Open"])
            & (df["High"] >= df["Close"])
            & (df["Low"] <= df["Open"])
            & (df["Low"] <= df["Close"])
        )

        df = df.loc[valid]

        current = pd.Timestamp.now(
            tz="Asia/Tokyo"
        )

        if interval == "5m":

            df = df.loc[
                df.index + pd.Timedelta(minutes=5)
                <= current
            ]

        elif interval == "1d":

            close_times = (
                df.index.normalize()
                + pd.Timedelta(hours=15, minutes=30)
            )

            df = df.loc[close_times <= current]

        if df.empty:
            raise HistoryError("No valid completed candles")

        return df


history_provider = YahooHistoryProvider()
