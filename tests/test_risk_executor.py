import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

import database

from pipeline_database import init_pipeline_db
from ai_database import init_ai_db
from risk_database import get_latest_risk_run

from risk_executor import (
    run_risk_review,
    RiskExecutionError
)


class RiskExecutorTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()

        self.addCleanup(self.temp.cleanup)

        db = patch.object(
            database,
            "DB_PATH",
            Path(self.temp.name) / "test.sqlite3"
        )

        db.start()
        self.addCleanup(db.stop)

        lock = patch(
            "pipeline_lock.LOCK_PATH",
            Path(self.temp.name) / "pipeline.lock"
        )

        lock.start()
        self.addCleanup(lock.stop)

        init_pipeline_db()
        init_ai_db()

        self.stock = {
            "symbol": "5803",
            "name": "TEST",
            "current_price": 2528,
            "minimum_cost": 252800,
            "total_score": 65,
            "intraday": {
                "atr": 8.72563
            }
        }

        self.decision = {
            "symbol": "5803",
            "decision": "BUY",
            "confidence": 72
        }

    def seed(self, decision="BUY"):

        self.decision["decision"] = decision

        pipeline_result = {
            "candidates": [self.stock]
        }

        ai_result = {
            "ai_run_id": 1,
            "pipeline_id": 1,
            "buy_count": int(decision == "BUY"),
            "decisions": [self.decision]
        }

        with database.connect_db() as conn:

            conn.execute("""
                INSERT INTO pipeline_runs (
                    id,
                    started_at,
                    status,
                    stage,
                    candidate_count,
                    result_json
                )
                VALUES (
                    1, ?, 'SUCCESS',
                    'FINISH', 1, ?
                )
            """, (
                database.now(),
                json.dumps(pipeline_result)
            ))

            conn.execute("""
                INSERT INTO ai_runs (
                    id,
                    pipeline_id,
                    model,
                    mode,
                    started_at,
                    status,
                    candidate_count,
                    buy_count,
                    input_json,
                    result_json
                )
                VALUES (
                    1, 1, 'TEST',
                    'HISTORICAL_REVIEW',
                    ?, 'SUCCESS', 1, ?, '[]', ?
                )
            """, (
                database.now(),
                int(decision == "BUY"),
                json.dumps(ai_result)
            ))

    def test_success(self):

        self.seed()

        result = run_risk_review(1)

        self.assertEqual(
            result["approved_count"], 1
        )

        self.assertEqual(
            result["total_investment"], 252800
        )

        self.assertEqual(
            result["remaining_cash"], 247200
        )

        self.assertFalse(result["order_allowed"])

        saved = get_latest_risk_run()

        self.assertEqual(
            saved["status"], "SUCCESS"
        )

        self.assertEqual(
            saved["ai_run_id"], 1
        )

        with database.connect_db() as conn:

            count = conn.execute("""
                SELECT COUNT(*)
                FROM risk_items
            """).fetchone()[0]

        self.assertEqual(count, 1)

    def test_zero_buy(self):

        self.seed("WAIT")

        result = run_risk_review(1)

        self.assertEqual(
            result["approved_count"], 0
        )

        self.assertEqual(
            result["remaining_cash"], 500000
        )

        self.assertEqual(result["items"], [])

    def test_rejected(self):

        self.decision["confidence"] = 30

        self.seed()

        result = run_risk_review(1)

        self.assertEqual(
            result["rejected_count"], 1
        )

        self.assertEqual(
            result["remaining_cash"], 500000
        )

    def test_missing_ai(self):

        with self.assertRaises(
            RiskExecutionError
        ):

            run_risk_review(999)

    def test_failed_pipeline(self):

        self.seed()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE pipeline_runs
                SET status = 'FAILED'
                WHERE id = 1
            """)

        with self.assertRaises(
            RiskExecutionError
        ):

            run_risk_review(1)

    def test_symbol_mismatch(self):

        self.decision["symbol"] = "7203"

        self.seed()

        with self.assertRaises(
            RiskExecutionError
        ):

            run_risk_review(1)

    def test_execution_failure(self):

        self.seed()

        with patch(
            "risk_executor.evaluate_trade",
            side_effect=RuntimeError(
                "Synthetic failure"
            )
        ):

            with self.assertRaises(RuntimeError):

                run_risk_review(1)

        saved = get_latest_risk_run()

        self.assertEqual(
            saved["status"], "FAILED"
        )

    def test_repeat_review(self):

        self.seed()

        first = run_risk_review(1)
        second = run_risk_review(1)

        self.assertNotEqual(
            first["risk_run_id"],
            second["risk_run_id"]
        )


    def test_duplicate_market_reservation(self):

        import sqlite3

        from risk_database import (
            init_risk_db,
            start_risk_run,
            fail_risk_run
        )

        self.seed()

        init_risk_db()

        first = start_risk_run(
            1, 1, "MARKET", 500000, {}
        )

        fail_risk_run(
            first,
            "Synthetic failure"
        )

        with self.assertRaises(
            sqlite3.IntegrityError
        ):

            start_risk_run(
                1, 1, "MARKET", 500000, {}
            )

        review = start_risk_run(
            1, 1, "REVIEW", 500000, {}
        )

        self.assertNotEqual(first, review)


if __name__ == "__main__":

    unittest.main()
