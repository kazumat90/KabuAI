from pipeline_lock import exclusive_operation

import argparse
import threading

from database import get_latest_scan, now

from stock_screener import screen_stocks
from stock_database import get_analyzed_stocks
from stock_filter import filter_stocks
from candidate_selector import select_candidates

from pipeline_database import (
    init_pipeline_db,
    start_pipeline,
    update_pipeline,
    finish_pipeline,
    get_latest_pipeline
)


class PipelineError(Exception):
    pass


class MorningPipeline:

    def __init__(self):

        self._lock = threading.Lock()


    @exclusive_operation
    def run_review(self):

        if not self._lock.acquire(blocking=False):
            raise PipelineError("Pipeline already running")

        run_id = None

        try:

            init_pipeline_db()

            run_id = start_pipeline()

            def progress(stage, **values):

                print(
                    "[PIPELINE]", stage,
                    flush=True
                )

                update_pipeline(
                    run_id,
                    stage=stage,
                    **values
                )

            progress("VALIDATION")

            scan = get_latest_scan()

            if not scan or scan["status"] != "SUCCESS":
                raise PipelineError(
                    "No successful scan"
                )

            scan_id = scan["id"]

            progress(
                "SCREENING",
                scan_id=scan_id,
                ranking_count=scan["stock_count"]
            )

            screened = screen_stocks(
                scan_id=scan_id,
                limit=30
            )

            progress(
                "COLLECTION_CHECK",
                screened_count=len(screened)
            )

            collected = get_analyzed_stocks(scan_id)

            expected_symbols = {
                stock["symbol"]
                for stock in screened
            }

            collected_symbols = {
                stock["symbol"]
                for stock in collected
            }

            if expected_symbols != collected_symbols:

                raise PipelineError(
                    "Incomplete stock collection"
                )

            progress(
                "FILTERING",
                collected_count=len(collected)
            )

            filtered = [
                stock
                for stock in filter_stocks(collected)
                if stock["passed"]
            ]

            progress(
                "SELECTION",
                filtered_count=len(filtered)
            )

            result = select_candidates(
                limit=10,
                min_score=55,
                budget=500000
            )

            if result["scan_id"] != scan_id:
                raise PipelineError(
                    "Scan changed during execution"
                )

            if result["scored_count"] != len(filtered):
                raise PipelineError(
                    "Incomplete technical analysis"
                )

            progress(
                "SAVE",
                history_count=result["scored_count"]
            )

            result["pipeline_id"] = run_id
            result["execution_mode"] = "REVIEW"

            finish_pipeline(run_id, result)

            print("[PIPELINE] SUCCESS")

            return get_latest_pipeline()

        except Exception as error:

            if run_id is not None:

                update_pipeline(
                    run_id,
                    status="FAILED",
                    finished_at=now(),
                    error=str(error)
                )

            raise

        finally:

            self._lock.release()


morning_pipeline = MorningPipeline()


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--mode",
        choices=["review"],
        default="review"
    )

    args = parser.parse_args()

    result = morning_pipeline.run_review()

    print("-" * 50)

    for key in [
        "id",
        "scan_id",
        "status",
        "ranking_count",
        "screened_count",
        "collected_count",
        "filtered_count",
        "history_count",
        "candidate_count"
    ]:

        print(key + ":", result[key])

