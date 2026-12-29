import time
import uuid

from history_provider import history_provider
from history_database import (
    init_history_db,
    save_candles
)

from pipeline_lock import exclusive_operation


class HistoryBatchError(Exception):
    pass


@exclusive_operation
def collect_history_batch(stocks):

    init_history_db()

    batch_id = uuid.uuid4().hex

    frames = {}

    for stock in stocks:

        symbol = stock["symbol"]

        if symbol in frames:

            raise HistoryBatchError(
                "Duplicate symbol: " + symbol
            )

        frames[symbol] = {}

        for interval in ["1d", "5m"]:

            print(
                "[HISTORY]",
                batch_id,
                symbol,
                interval,
                flush=True
            )

            df = history_provider.fetch(
                symbol,
                interval
            )

            if df.empty:

                raise HistoryBatchError(
                    "Empty history: "
                    + symbol + " " + interval
                )

            saved = save_candles(
                symbol,
                interval,
                df
            )

            if saved != len(df):

                raise HistoryBatchError(
                    "Save count mismatch"
                )

            frames[symbol][interval] = (
                df.rename(
                    columns={
                        "Open": "open",
                        "High": "high",
                        "Low": "low",
                        "Close": "close",
                        "Volume": "volume"
                    }
                ).copy(deep=True)
            )

            time.sleep(1)

    return {
        "batch_id": batch_id,
        "frames": frames,
        "stock_count": len(frames)
    }
