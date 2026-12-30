import argparse
import sqlite3

from market_calendar import (
    japan_time,
    is_trading_day,
    is_morning_window
)

from database import connect_db, now
from pipeline_lock import pipeline_lock
from live_pipeline import run_live


def init_schedule_db():

    with connect_db() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS scheduled_runs (
                trading_date TEXT PRIMARY KEY,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL,
                pipeline_id INTEGER,
                error TEXT
            )
        """)


def reserve_day(trading_date):

    try:

        with connect_db() as conn:

            conn.execute("""
                INSERT INTO scheduled_runs (
                    trading_date,
                    started_at,
                    status
                )
                VALUES (?, ?, 'RUNNING')
            """, (trading_date, now()))

        return True

    except sqlite3.IntegrityError:

        return False


def finish_day(
    trading_date,
    status,
    pipeline_id=None,
    error=None
):

    with connect_db() as conn:

        conn.execute("""
            UPDATE scheduled_runs
            SET finished_at = ?,
                status = ?,
                pipeline_id = ?,
                error = ?
            WHERE trading_date = ?
        """, (
            now(),
            status,
            pipeline_id,
            error,
            trading_date
        ))


def run_scheduled(execute=False):

    current = japan_time()

    print("[SCHEDULE]", current.isoformat(), flush=True)

    if not is_trading_day(current):

        print("[SKIP] Exchange closed")
        return 0

    if not is_morning_window(current):

        print("[SKIP] Outside morning window")
        return 0

    if not execute:

        print("[DRY RUN] Execution permitted")
        return 0

    with pipeline_lock():

        current = japan_time()

        if not is_morning_window(current):

            print("[SKIP] Outside morning window")
            return 0

        trading_date = current.date().isoformat()

        init_schedule_db()

        if not reserve_day(trading_date):

            print("[SKIP] Already attempted today")
            return 0

        try:

            result = run_live()

            if result["status"] != "SUCCESS":

                raise RuntimeError(
                    "Pipeline did not complete successfully"
                )

            finish_day(
                trading_date,
                "SUCCESS",
                pipeline_id=result["id"]
            )

            print("[SUCCESS] Pipeline:", result["id"])
            print("[SUCCESS] Candidates:", result["candidate_count"])

            return 0

        except Exception as error:

            finish_day(
                trading_date,
                "FAILED",
                error=str(error)
            )

            raise


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--execute",
        action="store_true"
    )

    args = parser.parse_args()

    raise SystemExit(
        run_scheduled(execute=args.execute)
    )
