import argparse
import json
import time

from config import Config

from market_calendar import (
    japan_time,
    is_trading_day,
    is_morning_window
)

from paper_board_validation import is_market_open
from paper_daily_state import (
    has_carryover,
    select_daily_action
)

from paper_sell_database import init_sell_db
from paper_session_summary import get_session_summary
from paper_session_cleanup import cleanup_session

from scheduled_paper_trading import run_paper_session

from recover_paper_session import (
    run_recovery,
    verify_recovery_database
)

from liquidate_paper_session import run_liquidation

from pipeline_lock import (
    pipeline_lock,
    PipelineBusyError
)


def log(event, data):

    print(
        json.dumps(
            {
                **data,
                "event": event,
                "timestamp": japan_time().isoformat()
            },
            ensure_ascii=False,
            allow_nan=False
        ),
        flush=True
    )


def run_daily(execute=False, interval=5):

    if Config.TRADING_MODE != "PAPER":
        raise RuntimeError("PAPER mode required")

    if type(interval) is not int or interval < 1:
        raise ValueError("Invalid interval")

    if not execute:

        log("DAILY_DRY_RUN", {
            "mode": "PAPER",
            "interval": interval,
            "order_allowed": False
        })

        return 0

    with pipeline_lock():

        init_sell_db()

        verify_recovery_database()

        while True:

            current = japan_time()

            summary = get_session_summary()

            action = select_daily_action(
                summary,
                trading_day=is_trading_day(current),
                market_open=is_market_open(current),
                morning_window=is_morning_window(current),
                after_close=(
                    current.hour * 60
                    + current.minute >= 930
                ),
                carryover=has_carryover(current)
            )

            log("DAILY_ACTION", {
                "action": action,
                "summary": summary,
                "order_allowed": False
            })

            if action == "WAIT":

                time.sleep(30)

                continue

            if action == "NORMAL":

                code = run_paper_session(
                    execute=True,
                    interval=interval
                )

            elif action == "RECOVER":

                code = run_recovery(
                    execute=True,
                    interval=interval
                )

            elif action == "LIQUIDATE":

                code = run_liquidation(
                    execute=True,
                    interval=interval
                )

            elif action == "CLEANUP":

                result = cleanup_session()

                log("DAILY_CLEANUP", result)

                code = (
                    0
                    if result["summary"]["status"] == "FLAT"
                    else 2
                )

            elif action == "SKIP":

                code = 0

            else:

                raise RuntimeError("Unknown daily action")

            verify_recovery_database()

            final = get_session_summary()

            log("DAILY_END", {
                "exit_code": code,
                "summary": final,
                "order_allowed": False
            })

            if final["status"] != "FLAT":
                return 2

            return code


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

    try:

        code = run_daily(
            execute=args.execute,
            interval=args.interval
        )

    except PipelineBusyError:

        log("DAILY_BUSY", {
            "order_allowed": False
        })

        code = 3

    except KeyboardInterrupt:

        log("DAILY_INTERRUPTED", {
            "order_allowed": False
        })

        code = 130

    raise SystemExit(code)
