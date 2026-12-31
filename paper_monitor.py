import argparse
import json
import time

from database import connect_db
from config import Config
from kabu_api import kabu_api, KabuAPIError
from paper_config import PaperConfig
from paper_board_execution import execute_board_buy
from paper_board_validation import is_market_open
from market_validator import MarketValidationError
from pipeline_lock import exclusive_operation


def get_pending_orders():

    with connect_db() as conn:

        rows = conn.execute("""
            SELECT id, symbol, exchange
            FROM paper_orders
            WHERE account_id = ?
              AND side = 'BUY'
              AND status IN ('PENDING', 'PARTIAL')
            ORDER BY id
        """, (PaperConfig.ACCOUNT_ID,)).fetchall()

        return [dict(row) for row in rows]


@exclusive_operation
def monitor_once():

    if Config.TRADING_MODE != "PAPER":
        raise RuntimeError("PAPER mode required")

    if not is_market_open():

        return {
            "status": "MARKET_CLOSED",
            "fills": []
        }

    orders = get_pending_orders()

    if not orders:

        return {
            "status": "NO_PENDING_ORDERS",
            "fills": []
        }

    kabu_api.authenticate()

    boards = {}
    results = []

    for order in orders:

        symbol = order["symbol"]
        exchange = order["exchange"]

        key = (symbol, exchange)

        if key not in boards:

            boards[key] = kabu_api.get_board(
                symbol,
                exchange
            )

        try:

            result = execute_board_buy(
                order["id"],
                boards[key]
            )

        except MarketValidationError as error:

            result = {
                "matched": False,
                "reason": str(error)
            }

        results.append({
            "order_id": order["id"],
            "symbol": symbol,
            "result": result
        })

    return {
        "status": "SUCCESS",
        "checked_orders": len(orders),
        "fills": [
            row for row in results
            if row["result"].get("matched")
        ],
        "results": results,
        "order_allowed": False
    }


def run_monitor(interval=5, once=False):

    if interval < 1:
        raise ValueError("Interval must be >= 1")

    while True:

        try:

            result = monitor_once()

            print(
                json.dumps(
                    result,
                    ensure_ascii=False,
                    allow_nan=False
                ),
                flush=True
            )

        except KabuAPIError as error:

            print(str(error), flush=True)
            raise

        if once or result["status"] == "MARKET_CLOSED":
            break

        time.sleep(interval)


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=5)

    args = parser.parse_args()

    if not args.execute:
        parser.error("--execute required")

    try:

        run_monitor(
            interval=args.interval,
            once=args.once
        )

    except KeyboardInterrupt:

        print("Monitor stopped")
