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
from ai_analyzer import run_ai_analysis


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

        columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(scheduled_runs)"
            )
        }

        if "ai_run_id" not in columns:

            conn.execute("""
                ALTER TABLE scheduled_runs
                ADD COLUMN ai_run_id INTEGER
            """)

        if "stage" not in columns:

            conn.execute("""
                ALTER TABLE scheduled_runs
                ADD COLUMN stage TEXT
            """)


def reserve_day(trading_date):

    try:

        with connect_db() as conn:

            conn.execute("""
                INSERT INTO scheduled_runs (
                    trading_date,
                    started_at,
                    status,
                    stage
                )
                VALUES (?, ?, 'RUNNING', 'MARKET')
            """, (trading_date, now()))

        return True

    except sqlite3.IntegrityError:

        return False


def update_stage(
    trading_date,
    stage,
    pipeline_id=None
):

    with connect_db() as conn:

        conn.execute("""
            UPDATE scheduled_runs
            SET stage = ?,
                pipeline_id = ?
            WHERE trading_date = ?
        """, (
            stage,
            pipeline_id,
            trading_date
        ))


def finish_day(
    trading_date,
    status,
    pipeline_id=None,
    ai_run_id=None,
    stage="FINISH",
    error=None
):

    with connect_db() as conn:

        conn.execute("""
            UPDATE scheduled_runs
            SET finished_at = ?,
                status = ?,
                pipeline_id = ?,
                ai_run_id = ?,
                stage = ?,
                error = ?
            WHERE trading_date = ?
        """, (
            now(),
            status,
            pipeline_id,
            ai_run_id,
            stage,
            error,
            trading_date
        ))


def run_scheduled(execute=False):

    current = japan_time()

    print(
        "[SCHEDULE]",
        current.isoformat(),
        flush=True
    )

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

        pipeline_id = None
        ai_run_id = None
        stage = "MARKET"

        try:

            print(
                "[SCHEDULE] Market analysis",
                flush=True
            )

            result = run_live()

            pipeline_id = result["id"]

            if result["status"] != "SUCCESS":

                raise RuntimeError(
                    "Market pipeline failed"
                )

            stage = "AI"

            update_stage(
                trading_date,
                stage,
                pipeline_id
            )

            if not is_morning_window(japan_time()):

                raise RuntimeError(
                    "Outside AI execution window"
                )

            print(
                "[SCHEDULE] AI analysis",
                flush=True
            )

            ai_result = run_ai_analysis(
                expected_pipeline_id=pipeline_id
            )

            ai_run_id = ai_result["ai_run_id"]

            if ai_result["pipeline_id"] != pipeline_id:

                raise RuntimeError(
                    "AI pipeline mismatch"
                )

            if ai_result["candidate_count"] != result["candidate_count"]:

                raise RuntimeError(
                    "AI candidate count mismatch"
                )

            finish_day(
                trading_date,
                "SUCCESS",
                pipeline_id=pipeline_id,
                ai_run_id=ai_run_id
            )

            print("[SUCCESS] Pipeline:", pipeline_id)
            print("[SUCCESS] AI Run:", ai_run_id)
            print("[SUCCESS] BUY:", ai_result["buy_count"])
            print("[SUCCESS] WAIT:", ai_result["wait_count"])
            print("[SUCCESS] SKIP:", ai_result["skip_count"])

            print("[SUCCESS] No orders submitted")

            return 0

        except Exception as error:

            finish_day(
                trading_date,
                "FAILED",
                pipeline_id=pipeline_id,
                ai_run_id=ai_run_id,
                stage=stage,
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
