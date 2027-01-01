import argparse
import json

from config import Config
from market_calendar import japan_time, is_trading_day

from database import connect_db
from paper_sell_database import init_sell_db
from paper_portfolio_integrity import verify_portfolio
from paper_sell_manager import verify_sell_state
from paper_session_summary import get_session_summary
from paper_exit_service import cancel_pending_buys
from paper_trading_monitor import run as run_monitor
from paper_recovery_config import PaperRecoveryConfig as C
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


def verify_recovery_database():

    with connect_db() as conn:

        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")

        verify_portfolio(conn)
        verify_sell_state(conn)


def run_recovery(execute=False, interval=5):

    if Config.TRADING_MODE != "PAPER":
        raise RuntimeError("PAPER mode required")

    if type(interval) is not int or interval < 1:
        raise ValueError("Invalid interval")

    if not execute:

        log("RECOVERY_DRY_RUN", {
            "mode": "PAPER",
            "order_allowed": False
        })

        return 0

    with pipeline_lock():

        init_sell_db()

        verify_recovery_database()

        initial = get_session_summary()

        log("RECOVERY_START", initial)

        if initial["status"] == "FLAT":

            log("RECOVERY_NOT_REQUIRED", {
                "mode": "PAPER"
            })

            return 0

        if C.CANCEL_BUYS_ON_RECOVERY:

            cancelled = cancel_pending_buys()

            log("RECOVERY_BUYS_CANCELLED", {
                "count": len(cancelled)
            })

        current = japan_time()

        minutes = current.hour * 60 + current.minute

        if (
            not is_trading_day(current)
            or minutes >= 930
        ):

            final = get_session_summary()

            log("RECOVERY_MARKET_CLOSED", final)

            return (
                0 if final["status"] == "FLAT"
                else 2
            )

        final = get_session_summary()

        if final["status"] == "FLAT":

            log("RECOVERY_COMPLETE", final)

            return 0

        try:

            run_monitor(
                interval=interval,
                once=False
            )

        finally:

            final = get_session_summary()

            log("RECOVERY_END", final)

        return (
            0 if final["status"] == "FLAT"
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
        run_recovery(
            execute=args.execute,
            interval=args.interval
        )
    )
