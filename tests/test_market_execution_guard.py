import unittest

from unittest.mock import patch

import pandas as pd

from market_execution_guard import (
    validate_market_source,
    MarketExecutionError
)

from market_validator import MarketValidationError


class MarketExecutionGuardTests(unittest.TestCase):

    def setUp(self):

        self.current = pd.Timestamp(
            "2026-12-30T09:40:00+09:00"
        )

        self.ai = {
            "id": 2,
            "status": "SUCCESS",
            "finished_at":
                "2026-12-30T09:39:00+09:00"
        }

        self.pipeline = {
            "id": 8,
            "status": "SUCCESS",
            "finished_at":
                "2026-12-30T09:35:00+09:00",
            "result": {
                "execution_mode": "LIVE"
            }
        }

        patches = [
            patch(
                "market_execution_guard.japan_time",
                return_value=self.current
            ),
            patch(
                "market_execution_guard.Config.KABU_API_ENABLED",
                True
            ),
            patch(
                "market_execution_guard.get_latest_pipeline",
                return_value=self.pipeline
            ),
            patch(
                "market_execution_guard.get_latest_ai_run",
                return_value=self.ai
            )
        ]

        for p in patches:

            p.start()
            self.addCleanup(p.stop)

    def test_valid(self):

        self.assertEqual(
            validate_market_source(
                self.ai,
                self.pipeline
            ),
            self.current
        )

    def test_review_pipeline(self):

        self.pipeline["result"][
            "execution_mode"
        ] = "REVIEW"

        with self.assertRaises(
            MarketExecutionError
        ):

            validate_market_source(
                self.ai,
                self.pipeline
            )

    def test_outside_window(self):

        with patch(
            "market_execution_guard.is_morning_window",
            return_value=False
        ):

            with self.assertRaises(
                MarketExecutionError
            ):

                validate_market_source(
                    self.ai,
                    self.pipeline
                )

    def test_stale_ai(self):

        self.ai["finished_at"] = (
            "2026-12-30T09:30:00+09:00"
        )

        with self.assertRaises(
            MarketValidationError
        ):

            validate_market_source(
                self.ai,
                self.pipeline
            )

    def test_stale_pipeline(self):

        self.pipeline["finished_at"] = (
            "2026-12-30T09:20:00+09:00"
        )

        with self.assertRaises(
            MarketValidationError
        ):

            validate_market_source(
                self.ai,
                self.pipeline
            )

    def test_pipeline_mismatch(self):

        with patch(
            "market_execution_guard.get_latest_pipeline",
            return_value={
                "id": 9,
                "status": "SUCCESS"
            }
        ):

            with self.assertRaises(
                MarketExecutionError
            ):

                validate_market_source(
                    self.ai,
                    self.pipeline
                )

    def test_ai_mismatch(self):

        with patch(
            "market_execution_guard.get_latest_ai_run",
            return_value={
                "id": 3,
                "status": "SUCCESS"
            }
        ):

            with self.assertRaises(
                MarketExecutionError
            ):

                validate_market_source(
                    self.ai,
                    self.pipeline
                )

    def test_disabled_api(self):

        with patch(
            "market_execution_guard.Config.KABU_API_ENABLED",
            False
        ):

            with self.assertRaises(
                MarketExecutionError
            ):

                validate_market_source(
                    self.ai,
                    self.pipeline
                )


if __name__ == "__main__":

    unittest.main()
