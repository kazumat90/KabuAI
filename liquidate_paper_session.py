import argparse
import json

from config import Config
from paper_board_validation import is_market_open
from paper_sell_database import init_sell_db
from paper_carryover import prepare_recovery_exits
from paper_trading_monitor import run as run_monitor
from paper_session_summary import get_session_summary
from pipeline_lock import pipeline_lock


def run_liquidation(execute=False, interval=5):

    if Config.TRADING_MODE != "PAPER":
        raise RuntimeError("PAPER mode required")

    if type(interval) is not int or interval < 1:
        raise ValueError("Invalid interval")

    if not execute:

        print(json.dumps({
            "event": "LIQUIDATION_DRY_RUN",
            "mode": "PAPER",
            "order_allowed": False
        }))

        return 0

    if not is_market_open():

        print("Market is closed")

        return 2

    with pipeline_lock():

        init_sell_db()

        result = prepare_recovery_exits()

        print(
            json.dumps(
                result,
                ensure_ascii=False
            ),
            flush=True
        )

        if result["sell_order_count"] > 0:

            run_monitor(
                interval=interval,
                once=False
            )

        summary = get_session_summary()

        print(
            json.dumps(
                summary,
                ensure_ascii=False
            ),
            flush=True
        )

        return (
            0 if summary["status"] == "FLAT"
            else 2
        )


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--execute",
        action="store_true"
    )

    parser.add_argument(
        "--interval",
        type=int,
        default=5
    )

    args = parser.parse_args()

    raise SystemExit(
        run_liquidation(
            execute=args.execute,
            interval=args.interval
        )
    )
