from pipeline_lock import exclusive_operation

import argparse
import time

from database import get_latest_scan

from stock_database import get_analyzed_stocks
from stock_filter import filter_stocks

from history_provider import (
    history_provider,
    HistoryError
)

from history_database import (
    init_history_db,
    save_candles
)


@exclusive_operation
def collect_history(limit=30):

    if not 1 <= limit <= 30:
        raise ValueError("Invalid limit")

    init_history_db()

    scan = get_latest_scan()

    if not scan or scan["status"] != "SUCCESS":
        raise RuntimeError("No successful scan")

    stocks = get_analyzed_stocks(scan["id"])

    stocks = [
        stock for stock in filter_stocks(stocks)
        if stock["passed"]
    ][:limit]

    results = []

    print("Scan ID:", scan["id"])
    print("Target stocks:", len(stocks))

    for index, stock in enumerate(stocks, 1):

        symbol = stock["symbol"]

        print(
            f"\n[{index}/{len(stocks)}] "
            f"{symbol} {stock['symbol_name']}",
            flush=True
        )

        counts = {}
        errors = {}

        for interval in ["1d", "5m"]:

            try:

                df = history_provider.fetch(
                    symbol,
                    interval
                )

                counts[interval] = save_candles(
                    symbol,
                    interval,
                    df
                )

                print(
                    interval,
                    "Saved:",
                    counts[interval]
                )

            except HistoryError as error:

                errors[interval] = str(error)

                print(
                    interval,
                    "FAILED:",
                    str(error)
                )

            time.sleep(1)

        results.append({
            "symbol": symbol,
            "counts": counts,
            "errors": errors,
            "success": (
                not errors
                and len(counts) == 2
            )
        })

    success = sum(
        row["success"] for row in results
    )

    print("\n" + "-" * 50)
    print("Requested:", len(results))
    print("Success:", success)
    print("Failed:", len(results) - success)

    return results


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--limit",
        type=int,
        default=3
    )

    args = parser.parse_args()

    collect_history(args.limit)

