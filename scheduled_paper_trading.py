import argparse
import json

from config import Config
from market_calendar import (
    japan_time,
    is_trading_day,
    is_morning_window
)

from scheduled_pipeline import run_scheduled
from paper_order_service import submit_paper_orders
from paper_sell_database import init_sell_db
from paper_session_summary import get_session_summary
from paper_trading_monitor import run as run_monitor
from pipeline_lock import pipeline_lock


def log(event, data):

    print(
        json.dumps(
            {
                "event": event,
                "timestamp": japan_time().isoformat(),
                **data
            },
            ensure_ascii=False,
            allow_nan=False
        ),
        flush=True
    )


def validate_mode():

    if Config.TRADING_MODE != "PAPER":

        raise RuntimeError(
            "Only PAPER mode is permitted"
        )


def submit_approved_orders(risk_result):

    validate_mode()

    if risk_result["mode"] != "MARKET":
        raise RuntimeError("Invalid risk mode")

    if risk_result["order_allowed"] is not False:
        raise RuntimeError("Order permission violation")

    if not is_morning_window(japan_time()):
        raise RuntimeError("Outside order window")

    approved = risk_result["approved_count"]

    if approved == 0:

        result = {
            "mode": "PAPER",
            "created_count": 0,
            "pending_count": 0,
            "rejected_count": 0,
            "order_allowed": False
        }

        log("NO_APPROVED_ORDERS", result)

        return result

    result = submit_paper_orders(
        risk_result["risk_run_id"]
    )

    if result["mode"] != "PAPER":
        raise RuntimeError("Invalid order mode")

    if result["order_allowed"] is not False:
        raise RuntimeError("Order permission violation")

    if result["created_count"] != approved:
        raise RuntimeError("Order count mismatch")

    if (
        result["pending_count"]
        + result["rejected_count"]
        != result["created_count"]
    ):
        raise RuntimeError("Order status count mismatch")

    log("PAPER_ORDERS", result)

    return result


def run_paper_session(execute=False, interval=5):

    validate_mode()

    if type(interval) is not int or interval < 1:
        raise ValueError("Invalid monitor interval")

    current = japan_time()

    if not is_trading_day(current):

        log("SKIP", {
            "reason": "EXCHANGE_CLOSED"
        })

        return 0

    if not is_morning_window(current):

        log("SKIP", {
            "reason": "OUTSIDE_MORNING_WINDOW"
        })

        return 0

    if not execute:

        log("DRY_RUN", {
            "mode": "PAPER",
            "interval": interval,
            "order_allowed": False
        })

        return 0

    with pipeline_lock():

        init_sell_db()

        initial = get_session_summary()

        log("SESSION_START", initial)

        if initial["status"] != "FLAT":

            raise RuntimeError(
                "Unsettled account requires recovery"
            )

        submission = None

        def callback(risk_result):

            nonlocal submission

            submission = submit_approved_orders(
                risk_result
            )

        exit_code = run_scheduled(
            execute=True,
            paper_callback=callback
        )

        if exit_code != 0:
            return exit_code

        if submission is None:

            log("SKIP", {
                "reason": "NO_NEW_SCHEDULED_RUN"
            })

            return 0

    try:

        if submission["pending_count"] > 0:

            log("MONITOR_START", {
                "interval": interval,
                "mode": "PAPER"
            })

            run_monitor(
                interval=interval,
                once=False
            )

        else:

            log("NO_PENDING_ORDERS", {
                "mode": "PAPER"
            })

    finally:

        final = get_session_summary()

        log("SESSION_END", final)

    if final["status"] != "FLAT":

        log("RECOVERY_REQUIRED", {
            "mode": "PAPER",
            "order_allowed": False
        })

        return 2

    return 0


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
        run_paper_session(
            execute=args.execute,
            interval=args.interval
        )
    )
