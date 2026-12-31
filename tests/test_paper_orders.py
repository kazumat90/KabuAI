import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

import pandas as pd

import database

from pipeline_database import init_pipeline_db
from ai_database import init_ai_db

from paper_database import (
    initialize_account,
    get_account,
    get_ledger
)

from paper_order_database import init_order_db

from paper_order_manager import (
    create_order_plans,
    PaperOrderError
)

from paper_orders import get_orders


class PaperOrderTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        patches = [
            patch.object(
                database,
                "DB_PATH",
                Path(self.temp.name) / "test.sqlite3"
            ),
            patch(
                "pipeline_lock.LOCK_PATH",
                Path(self.temp.name) / "pipeline.lock"
            ),
            patch(
                "paper_order_manager.japan_time",
                return_value=pd.Timestamp(
                    "2026-12-30T09:40:00+09:00"
                )
            ),
            patch(
                "socket.socket.connect",
                side_effect=AssertionError(
                    "Network prohibited"
                )
            )
        ]

        for p in patches:

            p.start()
            self.addCleanup(p.stop)

        init_pipeline_db()
        init_ai_db()
        initialize_account()
        init_order_db()

        self.timestamp = (
            "2026-12-30T09:39:55+09:00"
        )

        self.seed()


    def seed(self):

        t = self.timestamp

        item = {
            "symbol": "5803",
            "name": "Fujikura",
            "mode": "PAPER_MARKET_PLAN",
            "status": "APPROVED",
            "order_allowed": False,
            "quantity": 100,
            "trading_unit": 100,
            "entry_price": 2528.5,
            "stop_price": 2511.0,
            "target_price": 2563.5,
            "market": {
                "ask": 2528.5,
                "checked_at": t
            }
        }

        result = {
            "risk_run_id": 1,
            "pipeline_id": 1,
            "ai_run_id": 1,
            "mode": "MARKET",
            "order_allowed": False
        }

        with database.connect_db() as conn:

            conn.execute("""
                INSERT INTO pipeline_runs (
                    id, started_at, finished_at,
                    status, stage, result_json
                )
                VALUES (
                    1, ?, ?, 'SUCCESS', 'FINISH', ?
                )
            """, (
                t, t,
                json.dumps({
                    "execution_mode": "LIVE"
                })
            ))

            conn.execute("""
                INSERT INTO ai_runs (
                    id, pipeline_id, model, mode,
                    started_at, finished_at,
                    status, candidate_count, input_json
                )
                VALUES (
                    1, 1, 'TEST', 'HISTORICAL_REVIEW',
                    ?, ?, 'SUCCESS', 1, '[]'
                )
            """, (t, t))

            conn.execute("""
                INSERT INTO risk_runs (
                    id, pipeline_id, ai_run_id,
                    mode, started_at, finished_at,
                    status, initial_capital,
                    approved_count,
                    config_json, result_json
                )
                VALUES (
                    1, 1, 1, 'MARKET', ?, ?,
                    'SUCCESS', 500000, 1, '{}', ?
                )
            """, (
                t, t, json.dumps(result)
            ))

            conn.execute("""
                INSERT INTO risk_items (
                    risk_run_id,
                    symbol,
                    symbol_name,
                    status,
                    quantity,
                    entry_price,
                    stop_price,
                    target_price,
                    investment,
                    result_json
                )
                VALUES (
                    1, '5803', 'Fujikura',
                    'APPROVED', 100,
                    2528.5, 2511.0, 2563.5,
                    252850, ?
                )
            """, (json.dumps(item),))


    def test_create(self):

        result = create_order_plans(1)

        self.assertEqual(
            result["created_count"], 1
        )

        self.assertFalse(
            result["order_allowed"]
        )

        orders = get_orders()

        self.assertEqual(len(orders), 1)

        self.assertEqual(
            orders[0]["status"], "CREATED"
        )

        self.assertEqual(
            orders[0]["limit_price"], 2528.5
        )


    def test_cash_unchanged(self):

        before = get_account()

        create_order_plans(1)

        self.assertEqual(
            get_account(), before
        )

        self.assertEqual(len(get_ledger()), 1)


    def test_duplicate(self):

        create_order_plans(1)

        with self.assertRaises(PaperOrderError):

            create_order_plans(1)

        self.assertEqual(len(get_orders()), 1)


    def test_review_rejected(self):

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE risk_runs
                SET mode = 'REVIEW'
            """)

        with self.assertRaises(PaperOrderError):

            create_order_plans(1)

        self.assertEqual(get_orders(), [])


    def test_failed_risk_rejected(self):

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE risk_runs
                SET status = 'FAILED'
            """)

        with self.assertRaises(PaperOrderError):

            create_order_plans(1)


    def test_insufficient_cash(self):

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_accounts
                SET reserved_cash = 40000000
            """)

        with self.assertRaises(PaperOrderError):

            create_order_plans(1)

        self.assertEqual(get_orders(), [])


    def test_invalid_price(self):

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE risk_items
                SET stop_price = 3000
            """)

        with self.assertRaises(PaperOrderError):

            create_order_plans(1)


    def test_event_saved(self):

        create_order_plans(1)

        with database.connect_db() as conn:

            event = conn.execute("""
                SELECT *
                FROM paper_order_events
            """).fetchone()

        self.assertEqual(
            event["new_status"], "CREATED"
        )


    def test_zero_approved(self):

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE risk_runs
                SET approved_count = 0
            """)

            conn.execute("""
                UPDATE risk_items
                SET status = 'REJECTED'
            """)

        result = create_order_plans(1)

        self.assertEqual(
            result["created_count"], 0
        )


    def test_outside_window(self):

        with patch(
            "paper_order_manager.is_morning_window",
            return_value=False
        ):

            with self.assertRaises(PaperOrderError):

                create_order_plans(1)

        self.assertEqual(get_orders(), [])


    def test_stale_market(self):

        from market_validator import MarketValidationError

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE risk_runs
                SET finished_at =
                    '2026-12-30T09:30:00+09:00'
            """)

        with self.assertRaises(MarketValidationError):

            create_order_plans(1)

        self.assertEqual(get_orders(), [])


if __name__ == "__main__":

    unittest.main()
