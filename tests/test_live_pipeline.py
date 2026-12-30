import tempfile
import unittest

from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch

import numpy as np
import pandas as pd

import database
import pipeline_lock

from config import Config
from live_pipeline import run_live, LivePipelineError
from history_validation import HistoryValidationError
from history_provider import HistoryError
from market_calendar import get_calendar
from pipeline_database import get_latest_pipeline


START = pd.Timestamp(
    "2026-12-29 09:25:00",
    tz="Asia/Tokyo"
)

PRICE_TIME = "2026-12-29T09:25:00+09:00"

FETCHED_AT = "2026-12-29T09:25:05+09:00"

SYMBOL = "7203"


def make_frame(index):

    close = np.linspace(
        1000,
        1200,
        len(index)
    )

    return pd.DataFrame({
        "Open": close - 1,
        "High": close + 2,
        "Low": close - 2,
        "Close": close,
        "Volume": np.linspace(
            1000,
            2000,
            len(index)
        ),
        "Stock Splits": 0.0
    }, index=index)


def make_daily():

    sessions = get_calendar().sessions_in_range(
        "2026-06-01",
        "2026-12-28"
    )

    index = pd.DatetimeIndex([
        pd.Timestamp(
            session.date(),
            tz="Asia/Tokyo"
        )
        for session in sessions
    ])

    return make_frame(index)


def make_intraday():

    morning = pd.date_range(
        "2026-12-28 09:00",
        "2026-12-28 11:25",
        freq="5min",
        tz="Asia/Tokyo"
    )

    afternoon = pd.date_range(
        "2026-12-28 12:30",
        "2026-12-28 15:25",
        freq="5min",
        tz="Asia/Tokyo"
    )

    today = pd.date_range(
        "2026-12-29 09:00",
        "2026-12-29 09:20",
        freq="5min",
        tz="Asia/Tokyo"
    )

    return make_frame(
        morning.append(afternoon).append(today)
    )


class TestLivePipeline(unittest.TestCase):

    def setUp(self):

        self.directory = tempfile.TemporaryDirectory()

        self.addCleanup(self.directory.cleanup)

        self.stack = ExitStack()

        self.addCleanup(self.stack.close)

        root = Path(self.directory.name)

        def mock(target, **kwargs):

            return self.stack.enter_context(
                patch(target, **kwargs)
            )

        self.mock = mock

        self.stack.enter_context(
            patch.object(
                database,
                "DB_PATH",
                root / "test.sqlite3"
            )
        )

        self.stack.enter_context(
            patch.object(
                pipeline_lock,
                "LOCK_PATH",
                root / "pipeline.lock"
            )
        )

        self.stack.enter_context(
            patch.object(
                Config,
                "KABU_API_ENABLED",
                True
            )
        )

        self.stack.enter_context(
            patch.object(
                Config,
                "TRADING_MODE",
                "PAPER"
            )
        )

        mock(
            "socket.socket.connect",
            side_effect=AssertionError(
                "Real network connection forbidden"
            )
        )

        mock(
            "live_pipeline.validate_market_time",
            return_value=START
        )

        self.scan = {
            "id": 1,
            "status": "SUCCESS",
            "stock_count": 1
        }

        self.ranking = {
            "success": True,
            "status": "SUCCESS",
            "scan_id": 1,
            "stock_count": 1,
            "ranking_counts": {
                str(i): 1
                for i in range(6)
            }
        }

        self.screened = [{
            "symbol": SYMBOL,
            "scan_id": 1
        }]

        self.snapshot = {
            "symbol": SYMBOL,
            "symbol_name": "TEST STOCK",
            "exchange": 1,
            "current_price": 1200.0,
            "ranking_score": 100.0,
            "price_time": PRICE_TIME,
            "fetched_at": FETCHED_AT,
            "metrics": {
                "minimum_cost": 120000.0,
                "spread_rate": 0.1,
                "vwap_rate": 1.0
            }
        }

        self.daily = make_daily()

        self.intraday = make_intraday()

        self.scanner = mock(
            "live_pipeline.morning_scanner.run",
            return_value=self.ranking
        )

        mock(
            "live_pipeline.screen_stocks",
            return_value=self.screened
        )

        self.collector = mock(
            "live_pipeline.collect_stocks",
            return_value=self.screened
        )

        mock(
            "live_pipeline.get_analyzed_stocks",
            return_value=[self.snapshot]
        )

        mock(
            "candidate_selector.get_analyzed_stocks",
            return_value=[self.snapshot]
        )

        mock(
            "live_pipeline.get_latest_scan",
            return_value=self.scan
        )

        mock(
            "candidate_selector.get_latest_scan",
            return_value=self.scan
        )

        self.fetch = mock(
            "history_batch.history_provider.fetch",
            side_effect=self.fake_fetch
        )

        mock("history_batch.time.sleep")

        mock(
            "candidate_selector.load_candles",
            side_effect=AssertionError(
                "Historical cache must not be used"
            )
        )

        mock(
            "candidate_selector.load_fresh_candles",
            side_effect=AssertionError(
                "Historical cache must not be used"
            )
        )


    def fake_fetch(self, symbol, interval):

        if interval == "1d":
            return self.daily.copy(deep=True)

        if interval == "5m":
            return self.intraday.copy(deep=True)

        raise AssertionError("Invalid interval")


    def assert_failed(self, stage):

        result = get_latest_pipeline()

        self.assertEqual(
            result["status"],
            "FAILED"
        )

        self.assertEqual(
            result["stage"],
            stage
        )

        self.assertIsNone(result["result"])

        self.assertIsNotNone(
            result["finished_at"]
        )


    def test_01_success(self):

        result = run_live()

        self.assertEqual(
            result["status"],
            "SUCCESS"
        )

        self.assertEqual(
            result["stage"],
            "FINISH"
        )

        self.assertEqual(
            result["candidate_count"],
            1
        )

        self.assertEqual(
            result["result"]["execution_mode"],
            "LIVE"
        )

        self.assertEqual(
            result["result"]["candidates"][0]["symbol"],
            SYMBOL
        )

        self.assertEqual(
            len(result["result"]["history_batch_id"]),
            32
        )

        self.assertEqual(
            self.fetch.call_count,
            2
        )


    def test_02_empty_ranking(self):

        self.ranking["status"] = "EMPTY"

        with self.assertRaises(LivePipelineError):
            run_live()

        self.collector.assert_not_called()

        self.fetch.assert_not_called()

        self.assert_failed("RANKING")


    def test_03_incomplete_collection(self):

        self.collector.return_value = []

        with self.assertRaises(LivePipelineError):
            run_live()

        self.fetch.assert_not_called()

        self.assert_failed("COLLECTION")


    def test_04_stale_snapshot(self):

        self.snapshot["price_time"] = (
            "2026-12-28T15:30:00+09:00"
        )

        with self.assertRaises(LivePipelineError):
            run_live()

        self.fetch.assert_not_called()

        self.assert_failed("VALIDATION")


    def test_05_history_failure(self):

        self.fetch.side_effect = HistoryError(
            "Simulated provider failure"
        )

        with self.assertRaises(HistoryError):
            run_live()

        self.assert_failed("HISTORY")


    def test_06_missing_daily(self):

        self.daily = self.daily.iloc[:-1]

        with self.assertRaises(
            (HistoryValidationError, LivePipelineError)
        ):
            run_live()

        self.assert_failed("SELECTION")


    def test_07_missing_today(self):

        self.intraday = self.intraday.loc[
            self.intraday.index.date < START.date()
        ]

        with self.assertRaises(
            (HistoryValidationError, LivePipelineError)
        ):
            run_live()

        self.assert_failed("SELECTION")


    def test_08_stock_split(self):

        self.daily.iloc[
            -10,
            self.daily.columns.get_loc("Stock Splits")
        ] = 2.0

        with self.assertRaises(
            (HistoryValidationError, LivePipelineError)
        ):
            run_live()

        self.assert_failed("SELECTION")


    def test_09_zero_candidates(self):

        self.snapshot["metrics"]["minimum_cost"] = (
            600000.0
        )

        result = run_live()

        self.assertEqual(
            result["status"],
            "SUCCESS"
        )

        self.assertEqual(
            result["candidate_count"],
            0
        )

        self.fetch.assert_not_called()


    def test_10_partial_stale_snapshot(self):

        stale = {
            **self.snapshot,
            "symbol": "3744",
            "symbol_name": "STALE STOCK",
            "price_time": "2026-12-29T09:00:00+09:00"
        }

        screened = [
            *self.screened,
            {
                "symbol": "3744",
                "scan_id": 1
            }
        ]

        snapshots = [
            self.snapshot,
            stale
        ]

        self.ranking["stock_count"] = 2

        self.scan["stock_count"] = 2

        with patch(
            "live_pipeline.screen_stocks",
            return_value=screened
        ), patch(
            "live_pipeline.collect_stocks",
            return_value=screened
        ), patch(
            "live_pipeline.get_analyzed_stocks",
            return_value=snapshots
        ), patch(
            "candidate_selector.get_analyzed_stocks",
            return_value=snapshots
        ):

            result = run_live()

        self.assertEqual(
            result["status"],
            "SUCCESS"
        )

        self.assertEqual(
            result["candidate_count"],
            1
        )

        data = result["result"]

        self.assertEqual(
            data["valid_snapshot_count"],
            1
        )

        self.assertEqual(
            data["freshness_excluded_count"],
            1
        )

        self.assertEqual(
            data["candidates"][0]["symbol"],
            SYMBOL
        )

        self.assertEqual(
            data["excluded"][0]["symbol"],
            "3744"
        )

        self.assertEqual(
            self.fetch.call_count,
            2
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)

