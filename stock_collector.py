from pipeline_lock import exclusive_operation

import argparse
import time

from kabu_api import kabu_api, KabuAPIError
from stock_screener import screen_stocks
from stock_analyzer import analyze_stock
from stock_database import init_stock_db, save_stock


@exclusive_operation
def collect_stocks(limit=30):

    if not 1 <= limit <= 30:
        raise ValueError("limit must be 1-30")

    init_stock_db()

    stocks = screen_stocks(limit=limit)

    if not stocks:
        print("No stocks available")
        return []

    kabu_api.authenticate()

    results = []

    for index, stock in enumerate(stocks, 1):

        symbol = stock["symbol"]

        print(
            f'[{index}/{len(stocks)}] '
            f'{symbol} {stock["name"]}',
            flush=True
        )

        try:

            info = kabu_api.get_symbol(symbol, 1)

            time.sleep(0.5)

            board = kabu_api.get_board(symbol, 1)

            if (
                info.get("Exchange") != 1
                or board.get("Exchange") != 1
            ):
                raise KabuAPIError(
                    "Unexpected exchange"
                )

            metrics = analyze_stock(info, board)

            save_stock(
                stock["scan_id"],
                info,
                board,
                stock["score"],
                metrics
            )

            results.append({
                **stock,
                "security_type": board.get(
                    "SecurityType"
                ),
                "price_time": board.get(
                    "CurrentPriceTime"
                ),
                "metrics": metrics
            })

            print(
                "  Cost:", metrics["minimum_cost"],
                " VWAP:", metrics["vwap_rate"],
                " Spread:", metrics["spread_rate"],
                flush=True
            )

        except KabuAPIError as error:

            print(
                "  API ERROR:", str(error),
                flush=True
            )

            print("Collection stopped")
            break

        time.sleep(0.5)

    print("-" * 60)
    print("Requested:", len(stocks))
    print("Collected:", len(results))
    print("Not collected:", len(stocks) - len(results))

    return results


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--limit",
        type=int,
        default=3
    )

    args = parser.parse_args()

    collect_stocks(args.limit)

