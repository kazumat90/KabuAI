from paper_session_cleanup import cleanup_session
from paper_retry import MonitorRetry
import argparse
from paper_session_summary import get_session_summary
import json
import time

from market_calendar import japan_time, is_trading_day
from paper_board_validation import is_market_open
from paper_monitor import monitor_once
from paper_exit_service import run_exit_strategy, is_exit_window
from paper_position_monitor import monitor_positions_once
from paper_sell_database import init_sell_db
from pipeline_lock import exclusive_operation


@exclusive_operation
def monitor_trading_once():

    if not is_market_open():

        return {
            "status": "MARKET_CLOSED",
            "order_allowed": False
        }

    exits = run_exit_strategy()

    sell = monitor_positions_once()

    if is_exit_window():

        buy = {
            "status": "BUY_DISABLED",
            "fills": []
        }

    else:

        buy = monitor_once()

    return {
        "status": "SUCCESS",
        "exits": exits,
        "buy": buy,
        "sell": sell,
        "order_allowed": False
    }


def run(interval=5, once=False):

    if interval < 1:
        raise ValueError("Invalid interval")

    init_sell_db()

    retry = MonitorRetry()

    while True:

        current = japan_time()

        minutes = current.hour * 60 + current.minute

        if (
            not is_trading_day(current)
            or minutes >= 930
        ):
            result = cleanup_session()

            print(
                json.dumps(
                    result,
                    ensure_ascii=False,
                    allow_nan=False
                ),
                flush=True
            )

            break

        result = retry.execute(monitor_trading_once)

        print(
            json.dumps(
                result,
                ensure_ascii=False,
                allow_nan=False
            ),
            flush=True
        )

        if once:
            break

        if result["status"] == "API_RETRY":

            delay = result["retry_after_seconds"]

        else:

            delay = (
                interval if is_market_open() else 30
            )

        time.sleep(delay)


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=5)

    args = parser.parse_args()

    if not args.execute:
        parser.error("--execute required")

    try:
        run(args.interval, args.once)

    except KeyboardInterrupt:
        print("Trading monitor stopped")
