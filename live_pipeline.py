import argparse
import math
import pandas as pd

from config import Config
from database import get_latest_scan, now

from morning_scanner import morning_scanner
from stock_screener import screen_stocks
from stock_collector import collect_stocks
from stock_database import get_analyzed_stocks
from stock_filter import filter_stocks
from history_batch import collect_history_batch
from candidate_selector import select_candidates

from pipeline_lock import pipeline_lock

from pipeline_database import (
    init_pipeline_db,
    start_pipeline,
    update_pipeline,
    finish_pipeline,
    get_latest_pipeline
)


class LivePipelineError(Exception):
    pass


def validate_market_time(manual=False):

    from market_calendar import (
        is_trading_day,
        is_morning_window
    )

    current = pd.Timestamp.now(
        tz="Asia/Tokyo"
    )

    if not is_trading_day(current):

        raise LivePipelineError(
            "Exchange closed"
        )

    if manual:

        minutes = current.hour * 60 + current.minute

        allowed = (
            560 <= minutes < 690
            or 750 <= minutes < 930
        )

    else:

        allowed = is_morning_window(current)

    if not allowed:

        raise LivePipelineError(
            "Outside permitted execution window"
        )

    return current


def validate_snapshot(stock, started_at):

    price_time = pd.Timestamp(
        stock["price_time"]
    )

    fetched_at = pd.Timestamp(
        stock["fetched_at"]
    )

    if (
        pd.isna(price_time)
        or pd.isna(fetched_at)
        or price_time.tzinfo is None
        or fetched_at.tzinfo is None
    ):

        raise LivePipelineError(
            "Invalid snapshot timestamp"
        )

    price_time = price_time.tz_convert(
        "Asia/Tokyo"
    )

    fetched_at = fetched_at.tz_convert(
        "Asia/Tokyo"
    )

    if fetched_at < started_at:

        raise LivePipelineError(
            "Old stock snapshot"
        )

    if price_time.date() != started_at.date():

        raise LivePipelineError(
            "Stock price date mismatch"
        )

    age = (
        fetched_at - price_time
    ).total_seconds()

    if not 0 <= age <= 900:

        raise LivePipelineError(
            "Stale stock price"
        )


def run_live(manual=False):

    if Config.TRADING_MODE != "PAPER":
        raise LivePipelineError("PAPER mode required")

    if not Config.KABU_API_ENABLED:
        raise LivePipelineError("API disabled")

    with pipeline_lock():

        started_at = validate_market_time(manual=manual)

        init_pipeline_db()

        run_id = start_pipeline()

        try:

            def progress(stage, **values):

                print(
                    "[LIVE]", stage,
                    flush=True
                )

                update_pipeline(
                    run_id,
                    stage=stage,
                    **values
                )

            progress("RANKING")

            scan = morning_scanner.run("T")

            if scan["status"] != "SUCCESS":

                raise LivePipelineError(
                    "Ranking collection failed or empty"
                )

            if len(scan["ranking_counts"]) != 6:

                raise LivePipelineError(
                    "Incomplete rankings"
                )

            if not all(
                count > 0
                for count in scan["ranking_counts"].values()
            ):

                raise LivePipelineError(
                    "Empty ranking"
                )

            scan_id = scan["scan_id"]

            progress(
                "SCREENING",
                scan_id=scan_id,
                ranking_count=scan["stock_count"]
            )

            screened = screen_stocks(
                scan_id=scan_id,
                limit=30
            )

            if not screened:

                raise LivePipelineError(
                    "No screened stocks"
                )

            expected = {
                row["symbol"]
                for row in screened
            }

            progress(
                "COLLECTION",
                screened_count=len(screened)
            )

            collected = collect_stocks(limit=30)

            actual = {
                row["symbol"]
                for row in collected
            }

            if (
                actual != expected
                or len(collected) != len(screened)
                or any(
                    row["scan_id"] != scan_id
                    for row in collected
                )
            ):

                raise LivePipelineError(
                    "Incomplete stock collection"
                )

            snapshots = get_analyzed_stocks(scan_id)

            if (
                len(snapshots) != len(screened)
                or {
                    row["symbol"]
                    for row in snapshots
                } != expected
            ):

                raise LivePipelineError(
                    "Stock database mismatch"
                )

            progress(
                "VALIDATION",
                collected_count=len(snapshots)
            )

            valid_snapshots = []
            freshness_excluded = []

            for stock in snapshots:

                try:

                    validate_snapshot(
                        stock,
                        started_at
                    )

                except (
                    LivePipelineError,
                    ValueError,
                    TypeError
                ) as error:

                    freshness_excluded.append({
                        "symbol": stock["symbol"],
                        "name": stock["symbol_name"],
                        "reasons": [str(error)]
                    })

                    print(
                        "[EXCLUDED]",
                        stock["symbol"],
                        stock["symbol_name"],
                        str(error),
                        flush=True
                    )

                    continue

                valid_snapshots.append(stock)

            print(
                "[VALIDATION]",
                "Valid:", len(valid_snapshots),
                "Excluded:", len(freshness_excluded),
                flush=True
            )

            if not valid_snapshots:

                raise LivePipelineError(
                    "No valid stock snapshots"
                )

            filtered = [
                stock
                for stock in filter_stocks(valid_snapshots)
                if stock["passed"]
            ]

            progress(
                "HISTORY",
                filtered_count=len(filtered)
            )

            batch = collect_history_batch(filtered)

            expected_history = {
                stock["symbol"]
                for stock in filtered
            }

            if (
                set(batch["frames"]) != expected_history
                or batch["stock_count"] != len(filtered)
            ):

                raise LivePipelineError(
                    "History batch mismatch"
                )

            progress(
                "SELECTION",
                history_count=batch["stock_count"]
            )

            latest = get_latest_scan()

            if latest["id"] != scan_id:

                raise LivePipelineError(
                    "Scan changed"
                )

            result = select_candidates(
                limit=10,
                min_score=55,
                budget=500000,
                history_batch=batch,
                allowed_symbols={
                    stock["symbol"]
                    for stock in valid_snapshots
                }
            )

            if result["scan_id"] != scan_id:

                raise LivePipelineError(
                    "Candidate scan mismatch"
                )

            if result["scored_count"] != len(filtered):

                raise LivePipelineError(
                    "Incomplete technical analysis"
                )

            result["excluded"] = (
                freshness_excluded + result["excluded"]
            )

            result["freshness_excluded_count"] = len(
                freshness_excluded
            )

            result["valid_snapshot_count"] = len(
                valid_snapshots
            )

            result["manual_execution"] = manual

            progress("SAVE")

            result["pipeline_id"] = run_id
            result["execution_mode"] = "LIVE"
            result["history_batch_id"] = batch["batch_id"]
            result["mode"] = "PAPER_ANALYSIS"

            finish_pipeline(
                run_id,
                result
            )

            print("[LIVE] SUCCESS", flush=True)

            return get_latest_pipeline()

        except Exception as error:

            update_pipeline(
                run_id,
                status="FAILED",
                finished_at=now(),
                error=str(error)
            )

            raise


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--execute",
        action="store_true"
    )

    parser.add_argument('--manual', action='store_true')

    args = parser.parse_args()

    if not args.execute:

        print("LIVE execution not requested")
        raise SystemExit(0)

    result = run_live(manual=args.manual)

    print("Pipeline ID:", result["id"])
    print("Status:", result["status"])
    print("Candidates:", result["candidate_count"])





