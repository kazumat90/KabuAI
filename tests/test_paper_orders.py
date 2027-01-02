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


    def test_activate_order(self):

        from paper_order_execution import activate_order

        result = create_order_plans(1)
        order_id = result["orders"][0]["order_id"]

        result = activate_order(order_id)

        self.assertEqual(result["status"], "PENDING")
        self.assertEqual(result["cash_balance"], 500000)
        self.assertEqual(result["available_cash"], 247150)
        self.assertEqual(result["order_reserved_cash"], 252850)
        self.assertEqual(result["account_reserved_cash"], 252850)
        self.assertFalse(result["order_allowed"])
        self.assertEqual(len(get_ledger()), 1)


    def test_duplicate_activation(self):

        from paper_order_execution import activate_order

        create_order_plans(1)
        activate_order(1)

        with self.assertRaises(PaperOrderError):

            activate_order(1)

        self.assertEqual(
            get_account()["reserved_cash"],
            252850
        )


    def test_cancel_pending(self):

        from paper_order_execution import (
            activate_order,
            cancel_order
        )

        create_order_plans(1)
        activate_order(1)

        result = cancel_order(1)

        self.assertEqual(result["status"], "CANCELLED")
        self.assertEqual(result["available_cash"], 500000)
        self.assertEqual(result["account_reserved_cash"], 0)
        self.assertEqual(result["order_reserved_cash"], 0)
        self.assertEqual(len(get_ledger()), 1)


    def test_cancel_created(self):

        from paper_order_execution import cancel_order

        create_order_plans(1)

        result = cancel_order(1)

        self.assertEqual(result["status"], "CANCELLED")
        self.assertEqual(result["available_cash"], 500000)


    def test_duplicate_cancellation(self):

        from paper_order_execution import (
            activate_order,
            cancel_order
        )

        create_order_plans(1)
        activate_order(1)
        cancel_order(1)

        with self.assertRaises(PaperOrderError):

            cancel_order(1)

        self.assertEqual(
            get_account()["reserved_cash"], 0
        )


    def test_activate_cancelled(self):

        from paper_order_execution import (
            activate_order,
            cancel_order
        )

        create_order_plans(1)
        cancel_order(1)

        with self.assertRaises(PaperOrderError):

            activate_order(1)


    def test_activation_insufficient_cash(self):

        from paper_order_execution import activate_order

        create_order_plans(1)

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_accounts
                SET cash_balance = 20000000
            """)

            conn.execute("""
                INSERT INTO paper_ledger (
                    account_id,
                    event_type,
                    event_key,
                    cash_delta,
                    balance_after,
                    created_at
                )
                VALUES (
                    1, 'TEST', 'TEST:DEBIT',
                    -30000000, 20000000, ?
                )
            """, (database.now(),))

        result = activate_order(1)

        self.assertEqual(result["status"], "REJECTED")
        self.assertEqual(result["available_cash"], 200000)
        self.assertEqual(result["account_reserved_cash"], 0)


    def test_activation_source_changed(self):

        from paper_order_execution import activate_order

        create_order_plans(1)

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE risk_runs
                SET status = 'FAILED'
            """)

        with self.assertRaises(PaperOrderError):

            activate_order(1)

        self.assertEqual(get_orders()[0]["status"], "CREATED")
        self.assertEqual(get_account()["reserved_cash"], 0)


    def test_activation_stale_source(self):

        from paper_order_execution import activate_order
        from market_validator import MarketValidationError

        create_order_plans(1)

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE risk_runs
                SET finished_at =
                    '2026-12-30T09:30:00+09:00'
            """)

        with self.assertRaises(MarketValidationError):

            activate_order(1)

        self.assertEqual(get_account()["reserved_cash"], 0)


    def test_reservation_mismatch(self):

        from paper_order_execution import (
            check_order_integrity
        )

        create_order_plans(1)

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_accounts
                SET reserved_cash = 10000
            """)

        with self.assertRaises(PaperOrderError):

            check_order_integrity()


    def test_activation_rollback(self):

        from paper_order_execution import activate_order

        create_order_plans(1)

        with patch(
            "paper_order_execution.transition",
            side_effect=RuntimeError("Synthetic failure")
        ):

            with self.assertRaises(RuntimeError):

                activate_order(1)

        self.assertEqual(get_orders()[0]["status"], "CREATED")
        self.assertEqual(get_account()["reserved_cash"], 0)
        self.assertEqual(len(get_ledger()), 1)


    def test_cancel_rollback(self):

        from paper_order_execution import (
            activate_order,
            cancel_order
        )

        create_order_plans(1)
        activate_order(1)

        with patch(
            "paper_order_execution.transition",
            side_effect=RuntimeError("Synthetic failure")
        ):

            with self.assertRaises(RuntimeError):

                cancel_order(1)

        self.assertEqual(get_orders()[0]["status"], "PENDING")
        self.assertEqual(
            get_account()["reserved_cash"],
            252850
        )


    def test_transition_events(self):

        from paper_order_execution import (
            activate_order,
            cancel_order
        )

        create_order_plans(1)
        activate_order(1)
        cancel_order(1)

        with database.connect_db() as conn:

            rows = conn.execute("""
                SELECT new_status
                FROM paper_order_events
                ORDER BY id
            """).fetchall()

        self.assertEqual(
            [row["new_status"] for row in rows],
            ["CREATED", "PENDING", "CANCELLED"]
        )


    def test_order_integrity(self):

        from paper_order_execution import (
            activate_order,
            cancel_order,
            check_order_integrity
        )

        create_order_plans(1)

        self.assertTrue(check_order_integrity())

        activate_order(1)

        self.assertTrue(check_order_integrity())

        cancel_order(1)

        self.assertTrue(check_order_integrity())


    def seed_fill(self):

        from paper_fill_database import init_fill_db
        from paper_order_execution import activate_order

        init_fill_db()

        create_order_plans(1)
        activate_order(1)

        with database.connect_db() as conn:

            cursor = conn.execute("""
                INSERT INTO paper_fills (
                    order_id,
                    execution_key,
                    quantity,
                    price,
                    gross_amount,
                    fee,
                    cash_delta,
                    quote_time,
                    executed_at,
                    source,
                    quote_json
                )
                VALUES (
                    1, 'TEST:FILL:1',
                    100, 252800,
                    25280000, 0, -25280000,
                    ?, ?, 'SYNTHETIC', '{}'
                )
            """, (
                self.timestamp,
                self.timestamp
            ))

            fill_id = cursor.lastrowid

            conn.execute("""
                UPDATE paper_orders
                SET status = 'FILLED',
                    filled_quantity = 100,
                    reserved_cash = 0
                WHERE id = 1
            """)

            conn.execute("""
                UPDATE paper_accounts
                SET cash_balance = 24720000,
                    reserved_cash = 0
                WHERE id = 1
            """)

            conn.execute("""
                INSERT INTO paper_ledger (
                    account_id,
                    event_type,
                    event_key,
                    cash_delta,
                    balance_after,
                    reference_type,
                    reference_id,
                    created_at
                )
                VALUES (
                    1, 'BUY_FILL', 'TEST:LEDGER:1',
                    -25280000, 24720000,
                    'PAPER_FILL', ?, ?
                )
            """, (
                fill_id,
                self.timestamp
            ))

            conn.execute("""
                INSERT INTO paper_positions (
                    account_id,
                    symbol,
                    symbol_name,
                    exchange,
                    quantity,
                    acquisition_cost,
                    realized_pnl,
                    opened_at,
                    updated_at
                )
                VALUES (
                    1, '5803', 'Fujikura',
                    1, 100, 25280000, 0, ?, ?
                )
            """, (
                self.timestamp,
                self.timestamp
            ))

        return fill_id


    def test_fill_database_initialize(self):

        from paper_fill_database import init_fill_db

        init_fill_db()
        init_fill_db()

        with database.connect_db() as conn:

            tables = {
                row["name"]
                for row in conn.execute("""
                    SELECT name
                    FROM sqlite_master
                    WHERE type = 'table'
                """)
            }

        self.assertIn("paper_fills", tables)
        self.assertIn("paper_positions", tables)


    def test_empty_portfolio(self):

        from paper_fill_database import init_fill_db
        from paper_portfolio import get_fills, get_positions

        init_fill_db()

        self.assertEqual(get_fills(), [])
        self.assertEqual(get_positions(), [])


    def test_empty_portfolio_integrity(self):

        from paper_fill_database import init_fill_db
        from paper_portfolio_integrity import (
            check_portfolio_integrity
        )

        init_fill_db()

        self.assertTrue(
            check_portfolio_integrity()
        )


    def test_filled_portfolio_integrity(self):

        from paper_portfolio_integrity import (
            check_portfolio_integrity
        )

        self.seed_fill()

        self.assertTrue(
            check_portfolio_integrity()
        )


    def test_fill_read(self):

        from paper_portfolio import get_fills

        self.seed_fill()

        fill = get_fills()[0]

        self.assertEqual(fill["symbol"], "5803")
        self.assertEqual(fill["quantity"], 100)
        self.assertEqual(fill["price"], 2528)
        self.assertEqual(fill["gross_amount"], 252800)
        self.assertEqual(fill["cash_delta"], -252800)


    def test_position_read(self):

        from paper_portfolio import get_positions

        self.seed_fill()

        position = get_positions()[0]

        self.assertEqual(position["quantity"], 100)
        self.assertEqual(position["acquisition_cost"], 252800)
        self.assertEqual(position["average_price"], 2528)


    def test_duplicate_execution_key(self):

        import sqlite3

        self.seed_fill()

        with self.assertRaises(sqlite3.IntegrityError):

            with database.connect_db() as conn:

                conn.execute("""
                    INSERT INTO paper_fills (
                        order_id,
                        execution_key,
                        quantity,
                        price,
                        gross_amount,
                        fee,
                        cash_delta,
                        quote_time,
                        executed_at,
                        source,
                        quote_json
                    )
                    SELECT
                        order_id,
                        execution_key,
                        quantity,
                        price,
                        gross_amount,
                        fee,
                        cash_delta,
                        quote_time,
                        executed_at,
                        source,
                        quote_json
                    FROM paper_fills
                    LIMIT 1
                """)


    def test_invalid_fill_amount(self):

        import sqlite3

        self.seed_fill()

        with self.assertRaises(sqlite3.IntegrityError):

            with database.connect_db() as conn:

                conn.execute("""
                    UPDATE paper_fills
                    SET gross_amount = 1
                """)


    def test_position_quantity_mismatch(self):

        from paper_portfolio_integrity import (
            check_portfolio_integrity,
            PortfolioIntegrityError
        )

        self.seed_fill()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_positions
                SET quantity = 200
            """)

        with self.assertRaises(PortfolioIntegrityError):

            check_portfolio_integrity()


    def test_position_cost_mismatch(self):

        from paper_portfolio_integrity import (
            check_portfolio_integrity,
            PortfolioIntegrityError
        )

        self.seed_fill()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_positions
                SET acquisition_cost = acquisition_cost + 100
            """)

        with self.assertRaises(PortfolioIntegrityError):

            check_portfolio_integrity()


    def test_fill_quantity_mismatch(self):

        from paper_portfolio_integrity import (
            check_portfolio_integrity,
            PortfolioIntegrityError
        )

        self.seed_fill()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_orders
                SET filled_quantity = 50
            """)

        with self.assertRaises(PortfolioIntegrityError):

            check_portfolio_integrity()


    def test_fill_ledger_reference_mismatch(self):

        from paper_portfolio_integrity import (
            check_portfolio_integrity,
            PortfolioIntegrityError
        )

        self.seed_fill()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_ledger
                SET reference_id = 999
                WHERE event_type = 'BUY_FILL'
            """)

        with self.assertRaises(PortfolioIntegrityError):

            check_portfolio_integrity()


    def prepare_execution(self, quantity=100):

        from paper_fill_database import init_fill_db
        from paper_order_execution import activate_order

        init_fill_db()

        with database.connect_db() as conn:

            row = conn.execute("""
                SELECT result_json
                FROM risk_items
                WHERE id = 1
            """).fetchone()

            item = json.loads(row["result_json"])

            item.update({
                "quantity": quantity,
                "entry_price": 1500,
                "stop_price": 1480,
                "target_price": 1540
            })

            item["market"]["ask"] = 1500

            conn.execute("""
                UPDATE risk_items
                SET quantity = ?,
                    entry_price = 1500,
                    stop_price = 1480,
                    target_price = 1540,
                    investment = ?,
                    result_json = ?
                WHERE id = 1
            """, (
                quantity,
                quantity * 1500,
                json.dumps(item)
            ))

        create_order_plans(1)
        activate_order(1)


    def test_execute_full_fill(self):

        from paper_fill_engine import execute_synthetic_fill
        from paper_portfolio import get_positions, get_fills

        self.prepare_execution()

        result = execute_synthetic_fill(
            1, "SYNTHETIC:FULL", 100, 1495
        )

        self.assertEqual(result["status"], "FILLED")
        self.assertEqual(result["cash_balance"], 350500)
        self.assertEqual(result["available_cash"], 350500)
        self.assertEqual(result["account_reserved_cash"], 0)
        self.assertEqual(get_positions()[0]["quantity"], 100)
        self.assertEqual(len(get_fills()), 1)
        self.assertEqual(len(get_ledger()), 2)


    def test_execute_partial_fill(self):

        from paper_fill_engine import execute_synthetic_fill
        from paper_portfolio import get_positions

        self.prepare_execution(300)

        result = execute_synthetic_fill(
            1, "SYNTHETIC:PARTIAL", 100, 1495
        )

        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["filled_quantity"], 100)
        self.assertEqual(result["cash_balance"], 350500)
        self.assertEqual(result["account_reserved_cash"], 300000)
        self.assertEqual(result["available_cash"], 50500)
        self.assertEqual(get_positions()[0]["quantity"], 100)


    def test_execute_multiple_fills(self):

        from paper_fill_engine import execute_synthetic_fill
        from paper_portfolio import get_positions, get_fills

        self.prepare_execution(300)

        execute_synthetic_fill(
            1, "SYNTHETIC:MULTI:1", 100, 1495
        )

        result = execute_synthetic_fill(
            1, "SYNTHETIC:MULTI:2", 200, 1498
        )

        position = get_positions()[0]

        self.assertEqual(result["status"], "FILLED")
        self.assertEqual(result["cash_balance"], 50900)
        self.assertEqual(result["account_reserved_cash"], 0)
        self.assertEqual(position["quantity"], 300)
        self.assertEqual(position["acquisition_cost"], 449100)
        self.assertEqual(position["average_price"], 1497)
        self.assertEqual(len(get_fills()), 2)


    def test_duplicate_fill_execution(self):

        from paper_fill_engine import execute_synthetic_fill
        from paper_portfolio import get_fills

        self.prepare_execution(300)

        execute_synthetic_fill(
            1, "SYNTHETIC:DUPLICATE", 100, 1495
        )

        before = get_account()

        with self.assertRaises(PaperOrderError):

            execute_synthetic_fill(
                1, "SYNTHETIC:DUPLICATE", 100, 1495
            )

        self.assertEqual(get_account(), before)
        self.assertEqual(len(get_fills()), 1)


    def test_fill_above_limit(self):

        from paper_fill_engine import execute_synthetic_fill

        self.prepare_execution()

        with self.assertRaises(PaperOrderError):

            execute_synthetic_fill(
                1, "SYNTHETIC:PRICE", 100, 1501
            )

        self.assertEqual(
            get_account()["cash_balance"],
            500000
        )


    def test_fill_below_stop(self):

        from paper_fill_engine import execute_synthetic_fill

        self.prepare_execution()

        with self.assertRaises(PaperOrderError):

            execute_synthetic_fill(
                1, "SYNTHETIC:STOP", 100, 1479
            )


    def test_fill_exceeds_quantity(self):

        from paper_fill_engine import execute_synthetic_fill

        self.prepare_execution()

        with self.assertRaises(PaperOrderError):

            execute_synthetic_fill(
                1, "SYNTHETIC:OVER", 200, 1495
            )


    def test_fill_invalid_trading_unit(self):

        from paper_fill_engine import execute_synthetic_fill

        self.prepare_execution()

        with self.assertRaises(PaperOrderError):

            execute_synthetic_fill(
                1, "SYNTHETIC:UNIT", 50, 1495
            )


    def test_fill_cancelled_order(self):

        from paper_fill_engine import execute_synthetic_fill
        from paper_order_execution import cancel_order

        self.prepare_execution()

        cancel_order(1)

        with self.assertRaises(PaperOrderError):

            execute_synthetic_fill(
                1, "SYNTHETIC:CANCELLED", 100, 1495
            )


    def test_fill_completed_order(self):

        from paper_fill_engine import execute_synthetic_fill

        self.prepare_execution()

        execute_synthetic_fill(
            1, "SYNTHETIC:COMPLETE:1", 100, 1495
        )

        with self.assertRaises(PaperOrderError):

            execute_synthetic_fill(
                1, "SYNTHETIC:COMPLETE:2", 100, 1495
            )


    def test_cancel_partial_fill(self):

        from paper_fill_engine import execute_synthetic_fill
        from paper_order_execution import cancel_order
        from paper_portfolio import get_positions

        from paper_portfolio_integrity import (
            check_portfolio_integrity
        )

        self.prepare_execution(300)

        execute_synthetic_fill(
            1, "SYNTHETIC:PARTIAL:CANCEL", 100, 1495
        )

        result = cancel_order(1)

        self.assertEqual(result["status"], "CANCELLED")
        self.assertEqual(result["filled_quantity"], 100)
        self.assertEqual(result["cash_balance"], 350500)
        self.assertEqual(result["available_cash"], 350500)
        self.assertEqual(result["account_reserved_cash"], 0)
        self.assertEqual(get_positions()[0]["quantity"], 100)
        self.assertTrue(check_portfolio_integrity())


    def test_fill_transaction_rollback(self):

        from paper_fill_engine import execute_synthetic_fill
        from paper_portfolio import get_positions, get_fills

        self.prepare_execution()

        before = get_account()

        with patch(
            "paper_fill_engine.transition",
            side_effect=RuntimeError("Synthetic failure")
        ):

            with self.assertRaises(RuntimeError):

                execute_synthetic_fill(
                    1, "SYNTHETIC:ROLLBACK", 100, 1495
                )

        self.assertEqual(get_account(), before)
        self.assertEqual(get_fills(), [])
        self.assertEqual(get_positions(), [])
        self.assertEqual(len(get_ledger()), 1)
        self.assertEqual(get_orders()[0]["status"], "PENDING")
        self.assertEqual(get_orders()[0]["filled_quantity"], 0)


    def test_fill_final_validation_rollback(self):

        from paper_fill_engine import execute_synthetic_fill
        from paper_portfolio import get_positions, get_fills

        self.prepare_execution()

        before = get_account()

        with patch(
            "paper_fill_engine.verify_portfolio",
            side_effect=[
                True,
                RuntimeError("Final validation failed")
            ]
        ):

            with self.assertRaises(RuntimeError):

                execute_synthetic_fill(
                    1, "SYNTHETIC:VALIDATION", 100, 1495
                )

        self.assertEqual(get_account(), before)
        self.assertEqual(get_fills(), [])
        self.assertEqual(get_positions(), [])
        self.assertEqual(len(get_ledger()), 1)


    def test_synthetic_production_guard(self):

        from paper_fill_engine import execute_synthetic_fill

        self.prepare_execution()

        before = get_account()

        with patch(
            "paper_fill_engine.PRODUCTION_DB",
            database.DB_PATH.resolve()
        ):

            with self.assertRaises(PaperOrderError):

                execute_synthetic_fill(
                    1, "SYNTHETIC:GUARD", 100, 1495
                )

        self.assertEqual(get_account(), before)


    def test_fill_invalid_execution_key(self):

        from paper_fill_engine import execute_synthetic_fill

        self.prepare_execution()

        with self.assertRaises(PaperOrderError):

            execute_synthetic_fill(
                1, "INVALID", 100, 1495
            )


    def prepare_two_orders(self):

        from paper_fill_database import init_fill_db

        init_fill_db()

        with database.connect_db() as conn:

            row = conn.execute("""
                SELECT result_json
                FROM risk_items
                WHERE id = 1
            """).fetchone()

            item = json.loads(row["result_json"])

            item.update({
                "quantity": 200,
                "entry_price": 1500,
                "stop_price": 1480,
                "target_price": 1540
            })

            item["market"]["ask"] = 1500

            conn.execute("""
                UPDATE risk_items
                SET quantity = 200,
                    entry_price = 1500,
                    stop_price = 1480,
                    target_price = 1540,
                    investment = 300000,
                    result_json = ?
                WHERE id = 1
            """, (json.dumps(item),))

            second = json.loads(json.dumps(item))

            second.update({
                "symbol": "7203",
                "name": "Toyota",
                "quantity": 100,
                "entry_price": 1000,
                "stop_price": 980,
                "target_price": 1040
            })

            second["market"]["ask"] = 1000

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
                    1, '7203', 'Toyota',
                    'APPROVED', 100,
                    1000, 980, 1040,
                    100000, ?
                )
            """, (json.dumps(second),))

            conn.execute("""
                UPDATE risk_runs
                SET approved_count = 2
                WHERE id = 1
            """)

        result = create_order_plans(1)

        self.assertEqual(result["created_count"], 2)

        return {
            row["symbol"]: row["order_id"]
            for row in result["orders"]
        }


    def test_integration_two_reservations(self):

        from paper_order_execution import activate_order

        orders = self.prepare_two_orders()

        activate_order(orders["5803"])
        activate_order(orders["7203"])

        account = get_account()

        self.assertEqual(account["cash_balance"], 500000)
        self.assertEqual(account["reserved_cash"], 400000)
        self.assertEqual(account["available_cash"], 100000)


    def test_integration_two_symbol_fills(self):

        from paper_order_execution import activate_order
        from paper_fill_engine import execute_synthetic_fill
        from paper_portfolio import get_positions

        orders = self.prepare_two_orders()

        activate_order(orders["5803"])
        activate_order(orders["7203"])

        execute_synthetic_fill(
            orders["5803"],
            "SYNTHETIC:INTEGRATION:A",
            200, 1495
        )

        execute_synthetic_fill(
            orders["7203"],
            "SYNTHETIC:INTEGRATION:B",
            100, 998
        )

        account = get_account()
        positions = get_positions()

        self.assertEqual(account["cash_balance"], 101200)
        self.assertEqual(account["reserved_cash"], 0)
        self.assertEqual(len(positions), 2)

        self.assertEqual(
            sum(p["acquisition_cost"] for p in positions),
            398800
        )


    def test_integration_partial_and_cancel(self):

        from paper_order_execution import (
            activate_order,
            cancel_order
        )

        from paper_fill_engine import execute_synthetic_fill
        from paper_portfolio import get_positions

        from paper_portfolio_integrity import (
            check_portfolio_integrity
        )

        orders = self.prepare_two_orders()

        activate_order(orders["5803"])
        activate_order(orders["7203"])

        execute_synthetic_fill(
            orders["5803"],
            "SYNTHETIC:INTEGRATION:PARTIAL",
            100, 1495
        )

        execute_synthetic_fill(
            orders["7203"],
            "SYNTHETIC:INTEGRATION:FULL",
            100, 998
        )

        cancel_order(orders["5803"])

        account = get_account()

        self.assertEqual(account["cash_balance"], 250700)
        self.assertEqual(account["available_cash"], 250700)
        self.assertEqual(account["reserved_cash"], 0)

        positions = get_positions()

        self.assertEqual(len(positions), 2)

        self.assertEqual(
            sum(p["acquisition_cost"] for p in positions),
            249300
        )

        self.assertTrue(check_portfolio_integrity())


    def test_integration_reservation_competition(self):

        from paper_order_execution import activate_order

        orders = self.prepare_two_orders()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_accounts
                SET cash_balance = 35000000
                WHERE id = 1
            """)

            conn.execute("""
                INSERT INTO paper_ledger (
                    account_id,
                    event_type,
                    event_key,
                    cash_delta,
                    balance_after,
                    created_at
                )
                VALUES (
                    1, 'TEST', 'TEST:COMPETITION',
                    -15000000, 35000000, ?
                )
            """, (database.now(),))

        first = activate_order(orders["5803"])
        second = activate_order(orders["7203"])

        self.assertEqual(first["status"], "PENDING")
        self.assertEqual(second["status"], "REJECTED")

        account = get_account()

        self.assertEqual(account["reserved_cash"], 300000)
        self.assertEqual(account["available_cash"], 50000)


    def test_integration_cancel_isolated(self):

        from paper_order_execution import (
            activate_order,
            cancel_order
        )

        orders = self.prepare_two_orders()

        activate_order(orders["5803"])
        activate_order(orders["7203"])

        cancel_order(orders["5803"])

        account = get_account()

        self.assertEqual(account["reserved_cash"], 100000)
        self.assertEqual(account["available_cash"], 400000)

        states = {
            row["symbol"]: row["status"]
            for row in get_orders()
        }

        self.assertEqual(states["5803"], "CANCELLED")
        self.assertEqual(states["7203"], "PENDING")


    def test_integration_fill_rollback_isolated(self):

        from paper_order_execution import activate_order
        from paper_fill_engine import execute_synthetic_fill
        from paper_portfolio import get_fills, get_positions

        orders = self.prepare_two_orders()

        activate_order(orders["5803"])
        activate_order(orders["7203"])

        execute_synthetic_fill(
            orders["5803"],
            "SYNTHETIC:INTEGRATION:COMMITTED",
            100, 1495
        )

        before = (
            get_account(),
            get_orders(),
            get_ledger(),
            get_fills(),
            get_positions()
        )

        with patch(
            "paper_fill_engine.transition",
            side_effect=RuntimeError("Synthetic failure")
        ):

            with self.assertRaises(RuntimeError):

                execute_synthetic_fill(
                    orders["7203"],
                    "SYNTHETIC:INTEGRATION:ROLLBACK",
                    100, 998
                )

        after = (
            get_account(),
            get_orders(),
            get_ledger(),
            get_fills(),
            get_positions()
        )

        self.assertEqual(before, after)


    def test_integration_cross_order_duplicate(self):

        from paper_order_execution import activate_order
        from paper_fill_engine import execute_synthetic_fill

        orders = self.prepare_two_orders()

        activate_order(orders["5803"])
        activate_order(orders["7203"])

        execute_synthetic_fill(
            orders["5803"],
            "SYNTHETIC:SHARED",
            100, 1495
        )

        before = get_account()

        with self.assertRaises(PaperOrderError):

            execute_synthetic_fill(
                orders["7203"],
                "SYNTHETIC:SHARED",
                100, 998
            )

        self.assertEqual(get_account(), before)


    def test_integration_persistence(self):

        import sqlite3

        from paper_fill_engine import execute_synthetic_fill

        self.prepare_execution()

        execute_synthetic_fill(
            1, "SYNTHETIC:PERSISTENCE", 100, 1495
        )

        conn = sqlite3.connect(
            database.DB_PATH.resolve().as_uri()
            + "?mode=ro",
            uri=True
        )

        try:

            cash = conn.execute("""
                SELECT cash_balance
                FROM paper_accounts
                WHERE id = 1
            """).fetchone()[0]

            quantity = conn.execute("""
                SELECT quantity
                FROM paper_positions
                WHERE symbol = '5803'
            """).fetchone()[0]

            count = conn.execute("""
                SELECT COUNT(*)
                FROM paper_fills
            """).fetchone()[0]

            self.assertEqual(cash, 35050000)
            self.assertEqual(quantity, 100)
            self.assertEqual(count, 1)

            self.assertEqual(
                conn.execute(
                    "PRAGMA integrity_check"
                ).fetchone()[0],
                "ok"
            )

            self.assertEqual(
                conn.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall(),
                []
            )

        finally:

            conn.close()


    def test_integration_lock_contention(self):

        import threading

        from pipeline_lock import (
            pipeline_lock,
            PipelineBusyError
        )

        from paper_order_execution import activate_order

        orders = self.prepare_two_orders()

        entered = threading.Event()
        release = threading.Event()
        errors = []

        def holder():

            try:

                with pipeline_lock():

                    entered.set()

                    if not release.wait(10):

                        raise RuntimeError("Lock test timeout")

            except Exception as exc:

                errors.append(exc)

        thread = threading.Thread(target=holder)

        thread.start()

        try:

            self.assertTrue(entered.wait(5))

            with self.assertRaises(PipelineBusyError):

                activate_order(orders["5803"])

            self.assertEqual(
                get_account()["reserved_cash"], 0
            )

        finally:

            release.set()
            thread.join(5)

        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])

        result = activate_order(orders["5803"])

        self.assertEqual(result["status"], "PENDING")


    def test_integration_asset_conservation(self):

        from paper_order_execution import (
            activate_order,
            cancel_order
        )

        from paper_fill_engine import execute_synthetic_fill
        from paper_portfolio import get_positions

        from paper_portfolio_integrity import (
            check_portfolio_integrity
        )

        orders = self.prepare_two_orders()

        def verify():

            account = get_account()

            cost = sum(
                row["acquisition_cost"]
                for row in get_positions()
            )

            self.assertEqual(
                account["cash_balance"] + cost,
                500000
            )

            self.assertEqual(
                account["available_cash"],
                account["cash_balance"]
                - account["reserved_cash"]
            )

            self.assertTrue(check_portfolio_integrity())

        verify()

        activate_order(orders["5803"])
        verify()

        activate_order(orders["7203"])
        verify()

        execute_synthetic_fill(
            orders["5803"],
            "SYNTHETIC:CONSERVATION:A",
            100, 1495
        )

        verify()

        execute_synthetic_fill(
            orders["7203"],
            "SYNTHETIC:CONSERVATION:B",
            100, 998
        )

        verify()

        cancel_order(orders["5803"])
        verify()


    def seed_sell_order(self):

        from paper_sell_database import init_sell_db

        self.seed_fill()
        init_sell_db()

        with database.connect_db() as conn:

            cursor = conn.execute("""
                INSERT INTO paper_sell_orders (
                    account_id,
                    symbol,
                    exchange,
                    client_order_id,
                    quantity,
                    order_type,
                    limit_price,
                    reason,
                    status,
                    created_at,
                    updated_at
                )
                VALUES (
                    1, '5803', 1,
                    'TEST:SELL:1',
                    100, 'LIMIT', 255000,
                    'MANUAL', 'CREATED', ?, ?
                )
            """, (
                self.timestamp,
                self.timestamp
            ))

            return cursor.lastrowid


    def test_sell_database_initialize(self):

        from paper_sell_database import init_sell_db

        init_sell_db()
        init_sell_db()

        with database.connect_db() as conn:

            tables = {
                row["name"]
                for row in conn.execute("""
                    SELECT name
                    FROM sqlite_master
                    WHERE type = 'table'
                """)
            }

        self.assertIn("paper_sell_orders", tables)
        self.assertIn("paper_sell_fills", tables)
        self.assertIn("paper_sell_events", tables)


    def test_sell_order_storage(self):

        order_id = self.seed_sell_order()

        with database.connect_db() as conn:

            row = conn.execute("""
                SELECT *
                FROM paper_sell_orders
                WHERE id = ?
            """, (order_id,)).fetchone()

        self.assertEqual(row["quantity"], 100)
        self.assertEqual(row["reserved_quantity"], 0)
        self.assertEqual(row["status"], "CREATED")
        self.assertEqual(row["mode"], "PAPER")


    def test_sell_order_invalid_reservation(self):

        import sqlite3

        order_id = self.seed_sell_order()

        with self.assertRaises(sqlite3.IntegrityError):

            with database.connect_db() as conn:

                conn.execute("""
                    UPDATE paper_sell_orders
                    SET reserved_quantity = 200
                    WHERE id = ?
                """, (order_id,))


    def test_sell_order_invalid_status(self):

        import sqlite3

        order_id = self.seed_sell_order()

        with self.assertRaises(sqlite3.IntegrityError):

            with database.connect_db() as conn:

                conn.execute("""
                    UPDATE paper_sell_orders
                    SET status = 'FILLED'
                    WHERE id = ?
                """, (order_id,))


    def test_sell_order_invalid_position(self):

        import sqlite3

        order_id = self.seed_sell_order()

        with self.assertRaises(sqlite3.IntegrityError):

            with database.connect_db() as conn:

                conn.execute("""
                    UPDATE paper_sell_orders
                    SET symbol = '9999'
                    WHERE id = ?
                """, (order_id,))


    def prepare_sell_position(self):

        from paper_sell_database import init_sell_db
        from paper_fill_engine import execute_synthetic_fill

        self.prepare_execution(300)

        execute_synthetic_fill(
            1, "SYNTHETIC:SELL:PREPARE",
            300, 1495
        )

        init_sell_db()


    def make_sell_plan(self, quantity=100, suffix="A"):

        from paper_sell_manager import create_sell_order

        return create_sell_order(
            symbol="5803",
            quantity=quantity,
            client_order_id=f"SYNTHETIC:SELL:{suffix}",
            limit_price=1520
        )


    def test_sell_create_plan(self):

        self.prepare_sell_position()

        result = self.make_sell_plan()

        self.assertEqual(result["status"], "CREATED")
        self.assertEqual(result["reserved_quantity"], 0)
        self.assertEqual(result["available_quantity"], 300)
        self.assertFalse(result["order_allowed"])


    def test_sell_activate(self):

        from paper_sell_manager import activate_sell_order

        self.prepare_sell_position()

        order = self.make_sell_plan(200)

        result = activate_sell_order(
            order["sell_order_id"]
        )

        self.assertEqual(result["status"], "PENDING")
        self.assertEqual(result["reserved_quantity"], 200)
        self.assertEqual(result["available_quantity"], 100)


    def test_sell_cancel_pending(self):

        from paper_sell_manager import (
            activate_sell_order,
            cancel_sell_order
        )

        self.prepare_sell_position()

        order_id = self.make_sell_plan(200)["sell_order_id"]

        activate_sell_order(order_id)

        result = cancel_sell_order(order_id)

        self.assertEqual(result["status"], "CANCELLED")
        self.assertEqual(result["reserved_quantity"], 0)
        self.assertEqual(result["available_quantity"], 300)


    def test_sell_cancel_created(self):

        from paper_sell_manager import cancel_sell_order

        self.prepare_sell_position()

        order_id = self.make_sell_plan()["sell_order_id"]

        result = cancel_sell_order(order_id)

        self.assertEqual(result["status"], "CANCELLED")
        self.assertEqual(result["available_quantity"], 300)


    def test_sell_reservation_competition(self):

        from paper_sell_manager import activate_sell_order

        self.prepare_sell_position()

        first = self.make_sell_plan(200, "A")
        second = self.make_sell_plan(200, "B")

        a = activate_sell_order(first["sell_order_id"])
        b = activate_sell_order(second["sell_order_id"])

        self.assertEqual(a["status"], "PENDING")
        self.assertEqual(b["status"], "REJECTED")
        self.assertEqual(b["total_reserved_quantity"], 200)
        self.assertEqual(b["available_quantity"], 100)


    def test_sell_multiple_reservations(self):

        from paper_sell_manager import activate_sell_order

        self.prepare_sell_position()

        first = self.make_sell_plan(200, "A")
        second = self.make_sell_plan(100, "B")

        activate_sell_order(first["sell_order_id"])

        result = activate_sell_order(
            second["sell_order_id"]
        )

        self.assertEqual(result["status"], "PENDING")
        self.assertEqual(result["total_reserved_quantity"], 300)
        self.assertEqual(result["available_quantity"], 0)


    def test_sell_oversell_rejected(self):

        self.prepare_sell_position()

        with self.assertRaises(PaperOrderError):

            self.make_sell_plan(400)


    def test_sell_invalid_unit(self):

        self.prepare_sell_position()

        with self.assertRaises(PaperOrderError):

            self.make_sell_plan(50)


    def test_sell_duplicate_order(self):

        self.prepare_sell_position()

        self.make_sell_plan()

        with self.assertRaises(PaperOrderError):

            self.make_sell_plan()


    def test_sell_duplicate_activation(self):

        from paper_sell_manager import activate_sell_order

        self.prepare_sell_position()

        order_id = self.make_sell_plan()["sell_order_id"]

        activate_sell_order(order_id)

        with self.assertRaises(PaperOrderError):

            activate_sell_order(order_id)


    def test_sell_account_unchanged(self):

        from paper_sell_manager import (
            activate_sell_order,
            cancel_sell_order
        )

        from paper_portfolio import get_positions

        self.prepare_sell_position()

        before = (
            get_account(),
            get_ledger(),
            get_positions()
        )

        order_id = self.make_sell_plan()["sell_order_id"]

        activate_sell_order(order_id)
        cancel_sell_order(order_id)

        after = (
            get_account(),
            get_ledger(),
            get_positions()
        )

        self.assertEqual(before, after)


    def test_sell_event_history(self):

        from paper_sell_manager import (
            activate_sell_order,
            cancel_sell_order
        )

        self.prepare_sell_position()

        order_id = self.make_sell_plan()["sell_order_id"]

        activate_sell_order(order_id)
        cancel_sell_order(order_id)

        with database.connect_db() as conn:

            rows = conn.execute("""
                SELECT new_status
                FROM paper_sell_events
                WHERE sell_order_id = ?
                ORDER BY id
            """, (order_id,)).fetchall()

        self.assertEqual(
            [row["new_status"] for row in rows],
            ["CREATED", "PENDING", "CANCELLED"]
        )


    def test_sell_activation_rollback(self):

        from paper_sell_manager import activate_sell_order
        from paper_sell_orders import get_sell_orders

        self.prepare_sell_position()

        order_id = self.make_sell_plan()["sell_order_id"]

        before = get_sell_orders()

        with patch(
            "paper_sell_manager.record_event",
            side_effect=RuntimeError("Synthetic failure")
        ):

            with self.assertRaises(RuntimeError):

                activate_sell_order(order_id)

        self.assertEqual(get_sell_orders(), before)


    def test_sell_production_guard(self):

        self.prepare_sell_position()

        with patch(
            "paper_fill_engine.PRODUCTION_DB",
            database.DB_PATH.resolve()
        ):

            with self.assertRaises(PaperOrderError):

                self.make_sell_plan()


    def test_sell_integrity_overreservation(self):

        from paper_sell_manager import activate_sell_order
        from paper_sell_orders import check_sell_integrity

        self.prepare_sell_position()

        first = self.make_sell_plan(200, "A")
        second = self.make_sell_plan(200, "B")

        activate_sell_order(first["sell_order_id"])

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_sell_orders
                SET status = 'PENDING',
                    reserved_quantity = quantity
                WHERE id = ?
            """, (second["sell_order_id"],))

        with self.assertRaises(PaperOrderError):

            check_sell_integrity()


    def prepare_sell_execution(
        self,
        quantity=300,
        order_type="LIMIT"
    ):

        from paper_sell_manager import (
            create_sell_order,
            activate_sell_order
        )

        self.prepare_sell_position()

        result = create_sell_order(
            symbol="5803",
            quantity=quantity,
            client_order_id="SYNTHETIC:SELL:EXECUTION",
            order_type=order_type,
            limit_price=1520 if order_type == "LIMIT" else None
        )

        order_id = result["sell_order_id"]

        activate_sell_order(order_id)

        return order_id


    def test_sell_fill_full_profit(self):

        from paper_sell_engine import execute_synthetic_sell
        from paper_portfolio import get_positions

        order_id = self.prepare_sell_execution()

        result = execute_synthetic_sell(
            order_id, "SYNTHETIC:SELL:FULL",
            300, 1520
        )

        self.assertEqual(result["status"], "FILLED")
        self.assertEqual(result["realized_pnl"], 7500)
        self.assertEqual(get_account()["cash_balance"], 507500)
        self.assertEqual(get_positions(), [])


    def test_sell_fill_partial(self):

        from paper_sell_engine import execute_synthetic_sell
        from paper_portfolio import get_positions

        order_id = self.prepare_sell_execution()

        result = execute_synthetic_sell(
            order_id, "SYNTHETIC:SELL:PARTIAL",
            100, 1520
        )

        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["reserved_quantity"], 200)
        self.assertEqual(result["realized_pnl"], 2500)

        position = get_positions()[0]

        self.assertEqual(position["quantity"], 200)
        self.assertEqual(position["acquisition_cost"], 299000)
        self.assertEqual(get_account()["cash_balance"], 203500)


    def test_sell_fill_loss(self):

        from paper_sell_engine import execute_synthetic_sell

        order_id = self.prepare_sell_execution(
            order_type="MARKET"
        )

        result = execute_synthetic_sell(
            order_id, "SYNTHETIC:SELL:LOSS",
            300, 1450
        )

        self.assertEqual(result["realized_pnl"], -13500)
        self.assertEqual(get_account()["cash_balance"], 486500)


    def test_sell_fill_multiple(self):

        from paper_sell_engine import execute_synthetic_sell

        order_id = self.prepare_sell_execution()

        execute_synthetic_sell(
            order_id, "SYNTHETIC:SELL:FIRST",
            100, 1520
        )

        result = execute_synthetic_sell(
            order_id, "SYNTHETIC:SELL:SECOND",
            200, 1530
        )

        self.assertEqual(result["status"], "FILLED")
        self.assertEqual(get_account()["realized_pnl"], 9500)
        self.assertEqual(get_account()["cash_balance"], 509500)


    def test_sell_fill_partial_cancel(self):

        from paper_sell_engine import execute_synthetic_sell
        from paper_sell_manager import cancel_sell_order

        order_id = self.prepare_sell_execution()

        execute_synthetic_sell(
            order_id, "SYNTHETIC:SELL:CANCEL",
            100, 1520
        )

        result = cancel_sell_order(order_id)

        self.assertEqual(result["status"], "CANCELLED")
        self.assertEqual(result["filled_quantity"], 100)
        self.assertEqual(result["reserved_quantity"], 0)
        self.assertEqual(result["available_quantity"], 200)


    def test_sell_fill_below_limit(self):

        from paper_sell_engine import execute_synthetic_sell

        order_id = self.prepare_sell_execution()

        with self.assertRaises(PaperOrderError):

            execute_synthetic_sell(
                order_id, "SYNTHETIC:SELL:LIMIT",
                100, 1519
            )


    def test_sell_fill_duplicate(self):

        from paper_sell_engine import execute_synthetic_sell

        order_id = self.prepare_sell_execution()

        execute_synthetic_sell(
            order_id, "SYNTHETIC:SELL:DUPLICATE",
            100, 1520
        )

        before = get_account()

        with self.assertRaises(PaperOrderError):

            execute_synthetic_sell(
                order_id, "SYNTHETIC:SELL:DUPLICATE",
                100, 1520
            )

        self.assertEqual(get_account(), before)


    def test_sell_fill_exceeds_reservation(self):

        from paper_sell_engine import execute_synthetic_sell

        order_id = self.prepare_sell_execution(100)

        with self.assertRaises(PaperOrderError):

            execute_synthetic_sell(
                order_id, "SYNTHETIC:SELL:OVER",
                200, 1520
            )


    def test_sell_fill_invalid_unit(self):

        from paper_sell_engine import execute_synthetic_sell

        order_id = self.prepare_sell_execution()

        with self.assertRaises(PaperOrderError):

            execute_synthetic_sell(
                order_id, "SYNTHETIC:SELL:UNIT",
                50, 1520
            )


    def test_sell_fill_rollback(self):

        from paper_sell_engine import execute_synthetic_sell
        from paper_sell_orders import get_sell_orders
        from paper_portfolio import get_positions

        order_id = self.prepare_sell_execution()

        before = (
            get_account(),
            get_ledger(),
            get_positions(),
            get_sell_orders()
        )

        with patch(
            "paper_sell_engine.record_event",
            side_effect=RuntimeError("Synthetic failure")
        ):

            with self.assertRaises(RuntimeError):

                execute_synthetic_sell(
                    order_id, "SYNTHETIC:SELL:ROLLBACK",
                    100, 1520
                )

        after = (
            get_account(),
            get_ledger(),
            get_positions(),
            get_sell_orders()
        )

        self.assertEqual(before, after)

        with database.connect_db() as conn:

            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM paper_sell_fills"
                ).fetchone()[0],
                0
            )


    def test_sell_fill_integrity(self):

        from paper_sell_engine import execute_synthetic_sell

        from paper_portfolio_integrity import (
            check_portfolio_integrity,
            PortfolioIntegrityError
        )

        order_id = self.prepare_sell_execution()

        execute_synthetic_sell(
            order_id, "SYNTHETIC:SELL:INTEGRITY",
            100, 1520
        )

        self.assertTrue(check_portfolio_integrity())

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_accounts
                SET realized_pnl = realized_pnl + 1
                WHERE id = 1
            """)

        with self.assertRaises(PortfolioIntegrityError):

            check_portfolio_integrity()


    def test_sell_fill_production_guard(self):

        from paper_sell_engine import execute_synthetic_sell

        order_id = self.prepare_sell_execution()

        with patch(
            "paper_fill_engine.PRODUCTION_DB",
            database.DB_PATH.resolve()
        ):

            with self.assertRaises(PaperOrderError):

                execute_synthetic_sell(
                    order_id, "SYNTHETIC:SELL:GUARD",
                    100, 1520
                )


    def assert_trade_conservation(self):

        from paper_portfolio import get_positions
        from paper_portfolio_integrity import (
            check_portfolio_integrity
        )
        from paper_sell_orders import check_sell_integrity
        from paper_database import to_minor

        self.assertTrue(check_portfolio_integrity())
        self.assertTrue(check_sell_integrity())

        account = get_account()

        cost = sum(
            to_minor(p["acquisition_cost"])
            for p in get_positions()
        )

        self.assertEqual(
            to_minor(account["cash_balance"]) + cost,
            to_minor(account["initial_capital"])
            + to_minor(account["realized_pnl"])
        )

        self.assertGreaterEqual(
            account["available_cash"], 0
        )


    def create_market_exit(
        self,
        symbol,
        quantity,
        suffix
    ):

        from paper_sell_manager import (
            create_sell_order,
            activate_sell_order
        )

        result = create_sell_order(
            symbol=symbol,
            quantity=quantity,
            client_order_id=(
                f"SYNTHETIC:SELL:ROUND:{suffix}"
            ),
            order_type="MARKET"
        )

        order_id = result["sell_order_id"]

        result = activate_sell_order(order_id)

        self.assertEqual(result["status"], "PENDING")

        return order_id


    def prepare_roundtrip_two_stocks(self):

        from paper_order_execution import activate_order
        from paper_fill_engine import execute_synthetic_fill
        from paper_sell_database import init_sell_db

        orders = self.prepare_two_orders()

        init_sell_db()

        activate_order(orders["5803"])
        activate_order(orders["7203"])

        execute_synthetic_fill(
            orders["5803"],
            "SYNTHETIC:ROUND:BUY:A",
            200, 1495
        )

        execute_synthetic_fill(
            orders["7203"],
            "SYNTHETIC:ROUND:BUY:B",
            100, 998
        )

        self.assertEqual(
            get_account()["cash_balance"], 101200
        )

        self.assert_trade_conservation()

        return orders


    def test_roundtrip_two_stocks(self):

        from paper_sell_engine import execute_synthetic_sell
        from paper_portfolio import get_positions

        self.prepare_roundtrip_two_stocks()

        first = self.create_market_exit(
            "5803", 200, "A"
        )

        second = self.create_market_exit(
            "7203", 100, "B"
        )

        a = execute_synthetic_sell(
            first,
            "SYNTHETIC:SELL:ROUND:A",
            200, 1530
        )

        self.assertEqual(a["realized_pnl"], 7000)

        self.assert_trade_conservation()

        b = execute_synthetic_sell(
            second,
            "SYNTHETIC:SELL:ROUND:B",
            100, 980
        )

        self.assertEqual(b["realized_pnl"], -1800)

        account = get_account()

        self.assertEqual(account["cash_balance"], 505200)
        self.assertEqual(account["realized_pnl"], 5200)
        self.assertEqual(account["reserved_cash"], 0)
        self.assertEqual(get_positions(), [])

        self.assert_trade_conservation()


    def test_roundtrip_partial_multiple_orders(self):

        from paper_sell_engine import execute_synthetic_sell

        self.prepare_sell_position()

        first = self.create_market_exit(
            "5803", 100, "A"
        )

        second = self.create_market_exit(
            "5803", 200, "B"
        )

        execute_synthetic_sell(
            second,
            "SYNTHETIC:SELL:ROUND:B1",
            100, 1530
        )

        self.assert_trade_conservation()

        execute_synthetic_sell(
            first,
            "SYNTHETIC:SELL:ROUND:A1",
            100, 1520
        )

        self.assert_trade_conservation()

        execute_synthetic_sell(
            second,
            "SYNTHETIC:SELL:ROUND:B2",
            100, 1510
        )

        self.assertEqual(
            get_account()["realized_pnl"], 7500
        )

        self.assertEqual(
            get_account()["cash_balance"], 507500
        )

        self.assert_trade_conservation()


    def test_roundtrip_cancel_and_resell(self):

        from paper_sell_engine import execute_synthetic_sell
        from paper_sell_manager import cancel_sell_order

        order_id = self.prepare_sell_execution()

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:ROUND:PART",
            100, 1520
        )

        cancel_sell_order(order_id)

        self.assert_trade_conservation()

        replacement = self.create_market_exit(
            "5803", 200, "REPLACEMENT"
        )

        execute_synthetic_sell(
            replacement,
            "SYNTHETIC:SELL:ROUND:REPLACEMENT",
            200, 1480
        )

        self.assertEqual(
            get_account()["realized_pnl"], -500
        )

        self.assertEqual(
            get_account()["cash_balance"], 499500
        )

        self.assert_trade_conservation()


    def test_roundtrip_buy_sell_buy_interleaving(self):

        from paper_fill_engine import execute_synthetic_fill
        from paper_sell_engine import execute_synthetic_sell
        from paper_sell_database import init_sell_db
        from paper_portfolio import get_positions

        self.prepare_execution(300)

        init_sell_db()

        execute_synthetic_fill(
            1,
            "SYNTHETIC:ROUND:BUY:FIRST",
            200, 1490
        )

        self.assert_trade_conservation()

        order_id = self.create_market_exit(
            "5803", 100, "INTERLEAVE"
        )

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:ROUND:INTERLEAVE",
            100, 1520
        )

        self.assert_trade_conservation()

        execute_synthetic_fill(
            1,
            "SYNTHETIC:ROUND:BUY:SECOND",
            100, 1500
        )

        position = get_positions()[0]

        self.assertEqual(position["quantity"], 200)
        self.assertEqual(position["acquisition_cost"], 299000)
        self.assertEqual(position["average_price"], 1495)
        self.assertEqual(position["realized_pnl"], 3000)

        self.assert_trade_conservation()

        exit_id = self.create_market_exit(
            "5803", 200, "FINAL"
        )

        execute_synthetic_sell(
            exit_id,
            "SYNTHETIC:SELL:ROUND:FINAL",
            200, 1510
        )

        self.assertEqual(
            get_account()["cash_balance"], 506000
        )

        self.assertEqual(
            get_account()["realized_pnl"], 6000
        )

        self.assert_trade_conservation()


    def test_roundtrip_cross_side_duplicate_key(self):

        from paper_sell_engine import execute_synthetic_sell

        self.prepare_sell_position()

        order_id = self.create_market_exit(
            "5803", 100, "DUPLICATE"
        )

        before = get_account()

        with self.assertRaises(PaperOrderError):

            execute_synthetic_sell(
                order_id,
                "SYNTHETIC:SELL:PREPARE",
                100, 1520
            )

        self.assertEqual(get_account(), before)

        self.assert_trade_conservation()


    def test_roundtrip_closed_position_rejected(self):

        from paper_sell_engine import execute_synthetic_sell

        order_id = self.prepare_sell_execution()

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:ROUND:CLOSE",
            300, 1520
        )

        with self.assertRaises(PaperOrderError):

            self.make_sell_plan(100, "AFTER_CLOSE")

        self.assert_trade_conservation()


    def test_roundtrip_sell_ledger_tampering(self):

        from paper_sell_engine import execute_synthetic_sell

        from paper_portfolio_integrity import (
            check_portfolio_integrity,
            PortfolioIntegrityError
        )

        order_id = self.prepare_sell_execution()

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:ROUND:LEDGER",
            100, 1520
        )

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_ledger
                SET reference_id = reference_id + 100
                WHERE event_type = 'SELL_FILL'
            """)

        with self.assertRaises(PortfolioIntegrityError):

            check_portfolio_integrity()


    def test_roundtrip_sell_cost_tampering(self):

        from paper_sell_engine import execute_synthetic_sell

        from paper_portfolio_integrity import (
            check_portfolio_integrity,
            PortfolioIntegrityError
        )

        order_id = self.prepare_sell_execution()

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:ROUND:COST",
            100, 1520
        )

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_sell_fills
                SET acquisition_cost = acquisition_cost + 1,
                    realized_pnl = realized_pnl - 1
            """)

        with self.assertRaises(PortfolioIntegrityError):

            check_portfolio_integrity()


    def test_roundtrip_final_verification_rollback(self):

        from paper_sell_engine import execute_synthetic_sell
        from paper_sell_orders import get_sell_orders
        from paper_portfolio import get_positions
        from paper_sell_manager import verify_sell_state

        order_id = self.prepare_sell_execution()

        before = (
            get_account(),
            get_ledger(),
            get_positions(),
            get_sell_orders()
        )

        calls = []

        def fail_second_check(conn):

            calls.append(True)

            if len(calls) == 2:
                raise RuntimeError("Final verification failed")

            return verify_sell_state(conn)

        with patch(
            "paper_sell_engine.verify_sell_state",
            side_effect=fail_second_check
        ):

            with self.assertRaises(RuntimeError):

                execute_synthetic_sell(
                    order_id,
                    "SYNTHETIC:SELL:ROUND:ROLLBACK",
                    100, 1520
                )

        self.assertEqual(len(calls), 2)

        after = (
            get_account(),
            get_ledger(),
            get_positions(),
            get_sell_orders()
        )

        self.assertEqual(before, after)

        with database.connect_db() as conn:

            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM paper_sell_fills"
                ).fetchone()[0],
                0
            )

        self.assert_trade_conservation()


    def test_roundtrip_persistence(self):

        import sqlite3

        from contextlib import closing
        from paper_sell_engine import execute_synthetic_sell
        from paper_portfolio_integrity import verify_portfolio

        order_id = self.prepare_sell_execution()

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:ROUND:PERSIST",
            300, 1520
        )

        uri = (
            database.DB_PATH.resolve().as_uri()
            + "?mode=ro"
        )

        with closing(
            sqlite3.connect(uri, uri=True)
        ) as conn:

            conn.row_factory = sqlite3.Row

            conn.execute("PRAGMA query_only = ON")
            conn.execute("BEGIN")

            self.assertTrue(verify_portfolio(conn))

            self.assertEqual(
                conn.execute(
                    "PRAGMA integrity_check"
                ).fetchone()[0],
                "ok"
            )

            self.assertEqual(
                conn.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall(),
                []
            )

            row = conn.execute("""
                SELECT cash_balance, realized_pnl
                FROM paper_accounts
                WHERE id = 1
            """).fetchone()

            self.assertEqual(
                tuple(row),
                (50750000, 750000)
            )


    def test_risk_snapshot_initial_account(self):

        from paper_sell_database import init_sell_db
        from paper_risk_snapshot import get_account_snapshot

        init_sell_db()

        result = get_account_snapshot()

        self.assertEqual(result["cash_balance"], 500000)
        self.assertEqual(result["available_cash"], 500000)
        self.assertEqual(result["book_equity"], 500000)
        self.assertEqual(result["position_count"], 0)
        self.assertEqual(result["committed_exposure"], 0)
        self.assertTrue(result["risk_ready"])
        self.assertFalse(result["order_allowed"])


    def test_risk_snapshot_pending_buy(self):

        from paper_sell_database import init_sell_db
        from paper_risk_snapshot import get_account_snapshot

        self.prepare_execution(300)

        init_sell_db()

        result = get_account_snapshot()

        self.assertEqual(result["cash_balance"], 500000)
        self.assertEqual(result["reserved_cash"], 450000)
        self.assertEqual(result["available_cash"], 50000)
        self.assertEqual(result["committed_exposure"], 450000)
        self.assertEqual(result["pending_buy_count"], 1)
        self.assertEqual(result["occupied_symbol_count"], 1)
        self.assertFalse(result["risk_ready"])


    def test_risk_snapshot_position(self):

        from paper_risk_snapshot import get_account_snapshot

        self.prepare_sell_position()

        result = get_account_snapshot()

        self.assertEqual(result["cash_balance"], 51500)
        self.assertEqual(result["acquisition_cost"], 448500)
        self.assertEqual(result["book_equity"], 500000)
        self.assertEqual(result["position_count"], 1)
        self.assertEqual(result["committed_exposure"], 448500)
        self.assertFalse(result["risk_ready"])
        self.assertIsNone(result["market_equity"])


    def test_risk_snapshot_partial_buy(self):

        from paper_sell_database import init_sell_db
        from paper_fill_engine import execute_synthetic_fill
        from paper_risk_snapshot import get_account_snapshot

        self.prepare_execution(300)

        init_sell_db()

        execute_synthetic_fill(
            1,
            "SYNTHETIC:RISK:PARTIAL",
            100, 1495
        )

        result = get_account_snapshot()

        self.assertEqual(result["cash_balance"], 350500)
        self.assertEqual(result["reserved_cash"], 300000)
        self.assertEqual(result["available_cash"], 50500)
        self.assertEqual(result["acquisition_cost"], 149500)
        self.assertEqual(result["committed_exposure"], 449500)
        self.assertEqual(result["occupied_symbol_count"], 1)
        self.assertFalse(result["risk_ready"])


    def test_risk_snapshot_two_symbols(self):

        from paper_risk_snapshot import get_account_snapshot

        self.prepare_roundtrip_two_stocks()

        result = get_account_snapshot()

        self.assertEqual(result["position_count"], 2)
        self.assertEqual(result["occupied_symbol_count"], 2)
        self.assertEqual(result["acquisition_cost"], 398800)
        self.assertEqual(result["available_cash"], 101200)


    def test_risk_snapshot_realized_profit(self):

        from paper_sell_engine import execute_synthetic_sell
        from paper_risk_snapshot import get_account_snapshot

        order_id = self.prepare_sell_execution()

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:RISK:PROFIT",
            300, 1520
        )

        result = get_account_snapshot()

        self.assertEqual(result["realized_pnl"], 7500)
        self.assertEqual(result["daily_realized_pnl"], 7500)
        self.assertEqual(result["daily_realized_profit"], 7500)
        self.assertEqual(result["daily_realized_loss"], 0)
        self.assertEqual(result["book_equity"], 507500)
        self.assertTrue(result["risk_ready"])


    def test_risk_snapshot_realized_loss(self):

        from paper_sell_engine import execute_synthetic_sell
        from paper_risk_snapshot import get_account_snapshot

        order_id = self.prepare_sell_execution(
            order_type="MARKET"
        )

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:RISK:LOSS",
            300, 1450
        )

        result = get_account_snapshot()

        self.assertEqual(result["daily_realized_loss"], 13500)
        self.assertEqual(result["daily_realized_pnl"], -13500)
        self.assertEqual(result["book_equity"], 486500)


    def test_risk_snapshot_profit_loss_separate(self):

        from paper_sell_engine import execute_synthetic_sell
        from paper_risk_snapshot import get_account_snapshot

        self.prepare_roundtrip_two_stocks()

        first = self.create_market_exit(
            "5803", 200, "RISK:A"
        )

        second = self.create_market_exit(
            "7203", 100, "RISK:B"
        )

        execute_synthetic_sell(
            first,
            "SYNTHETIC:SELL:RISK:A",
            200, 1530
        )

        execute_synthetic_sell(
            second,
            "SYNTHETIC:SELL:RISK:B",
            100, 980
        )

        result = get_account_snapshot()

        self.assertEqual(result["daily_realized_pnl"], 5200)
        self.assertEqual(result["daily_realized_profit"], 7000)
        self.assertEqual(result["daily_realized_loss"], 1800)
        self.assertEqual(result["daily_sell_fill_count"], 2)


    def test_risk_snapshot_previous_day(self):

        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo

        from paper_sell_engine import execute_synthetic_sell
        from paper_risk_snapshot import get_account_snapshot

        order_id = self.prepare_sell_execution()

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:RISK:PREVIOUS",
            300, 1520
        )

        tomorrow = (
            datetime.now(ZoneInfo("Asia/Tokyo"))
            + timedelta(days=1)
        )

        result = get_account_snapshot(tomorrow)

        self.assertEqual(result["realized_pnl"], 7500)
        self.assertEqual(result["daily_realized_pnl"], 0)
        self.assertEqual(result["daily_sell_fill_count"], 0)


    def test_risk_snapshot_naive_time_rejected(self):

        from datetime import datetime

        from paper_sell_database import init_sell_db

        from paper_risk_snapshot import (
            get_account_snapshot,
            AccountRiskError
        )

        init_sell_db()

        with self.assertRaises(AccountRiskError):

            get_account_snapshot(
                datetime(2026, 12, 31, 10, 0)
            )


    def test_risk_snapshot_read_only(self):

        from paper_risk_snapshot import get_account_snapshot
        from paper_portfolio import get_positions
        from paper_sell_orders import get_sell_orders

        self.prepare_sell_position()

        before = (
            get_account(),
            get_ledger(),
            get_positions(),
            get_sell_orders()
        )

        get_account_snapshot()
        get_account_snapshot()

        after = (
            get_account(),
            get_ledger(),
            get_positions(),
            get_sell_orders()
        )

        self.assertEqual(before, after)


    def test_risk_snapshot_corruption_rejected(self):

        from paper_risk_snapshot import get_account_snapshot

        from paper_portfolio_integrity import (
            PortfolioIntegrityError
        )

        self.prepare_sell_position()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_positions
                SET acquisition_cost =
                    acquisition_cost + 1
                WHERE symbol = '5803'
            """)

        with self.assertRaises(PortfolioIntegrityError):

            get_account_snapshot()


    def make_live_test_board(self, ask=1495, bid=1494, qty=300):

        from datetime import datetime
        from zoneinfo import ZoneInfo

        timestamp = datetime.now(
            ZoneInfo("Asia/Tokyo")
        ).isoformat()

        return {
            "Symbol": "5803",
            "Exchange": 1,
            "SecurityType": 1,
            "Sell1": {
                "Price": ask,
                "Qty": qty,
                "Sign": "0101",
                "Time": timestamp
            },
            "Buy1": {
                "Price": bid,
                "Qty": qty,
                "Sign": "0101",
                "Time": timestamp
            }
        }

    def test_board_buy_database_integration(self):

        from unittest.mock import patch
        from paper_board_execution import execute_board_buy

        self.prepare_execution(300)

        board = self.make_live_test_board()

        with patch(
            "paper_board_execution.validate_board"
        ), patch(
            "paper_board_validation.validate_board"
        ) as validator:

            from market_calendar import japan_time

            validator.return_value = japan_time()

            result = execute_board_buy(1, board)

        self.assertTrue(result["matched"])
        self.assertEqual(result["status"], "FILLED")
        self.assertEqual(result["fill_quantity"], 300)
        self.assertEqual(result["cash_balance"], 51500)
        self.assertEqual(result["source"], "PAPER_BOARD")

    def test_board_sell_database_integration(self):

        from unittest.mock import patch
        from paper_board_sell import execute_board_sell

        self.prepare_sell_position()

        order_id = self.create_market_exit(
            "5803", 300, "BOARD_FULL"
        )

        board = self.make_live_test_board(
            ask=1521,
            bid=1520,
            qty=300
        )

        with patch(
            "paper_board_sell.validate_board"
        ), patch(
            "paper_board_validation.validate_board"
        ):

            result = execute_board_sell(
                order_id, board
            )

        self.assertTrue(result["matched"])
        self.assertEqual(result["status"], "FILLED")
        self.assertEqual(result["realized_pnl"], 7500)
        self.assertEqual(result["cash_balance"], 507500)
        self.assertEqual(result["position_quantity"], 0)
        self.assertEqual(result["source"], "PAPER_BOARD")

    def test_board_sell_partial_integration(self):

        from unittest.mock import patch
        from paper_board_sell import execute_board_sell

        self.prepare_sell_position()

        order_id = self.create_market_exit(
            "5803", 300, "BOARD_PARTIAL"
        )

        board = self.make_live_test_board(
            ask=1521,
            bid=1520,
            qty=100
        )

        with patch(
            "paper_board_sell.validate_board"
        ), patch(
            "paper_board_validation.validate_board"
        ):

            result = execute_board_sell(
                order_id, board
            )

        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["position_quantity"], 200)
        self.assertEqual(result["reserved_quantity"], 200)
        self.assertEqual(result["realized_pnl"], 2500)

    def test_board_sell_duplicate_snapshot(self):

        from unittest.mock import patch
        from paper_board_sell import execute_board_sell

        self.prepare_sell_position()

        order_id = self.create_market_exit(
            "5803", 300, "BOARD_DUPLICATE"
        )

        board = self.make_live_test_board(
            ask=1521,
            bid=1520,
            qty=100
        )

        with patch(
            "paper_board_sell.validate_board"
        ), patch(
            "paper_board_validation.validate_board"
        ):

            first = execute_board_sell(
                order_id, board
            )

            second = execute_board_sell(
                order_id, board
            )

        self.assertTrue(first["matched"])
        self.assertFalse(second["matched"])


    def test_dashboard_initial_account(self):

        from paper_sell_database import init_sell_db
        from paper_dashboard import get_paper_dashboard

        init_sell_db()

        result = get_paper_dashboard()

        self.assertTrue(result["success"])
        self.assertEqual(
            result["account"]["book_equity"],
            500000
        )
        self.assertEqual(result["positions"], [])
        self.assertEqual(result["fills"], [])
        self.assertFalse(result["order_allowed"])

    def test_dashboard_open_position(self):

        from paper_dashboard import get_paper_dashboard

        self.prepare_sell_position()

        result = get_paper_dashboard()

        self.assertEqual(len(result["positions"]), 1)

        position = result["positions"][0]

        self.assertEqual(position["quantity"], 300)
        self.assertEqual(position["average_price"], 1495)
        self.assertEqual(position["acquisition_cost"], 448500)
        self.assertEqual(result["fills"][0]["side"], "BUY")

    def test_dashboard_closed_position(self):

        from paper_dashboard import get_paper_dashboard
        from paper_sell_engine import execute_synthetic_sell

        self.prepare_sell_position()

        order_id = self.create_market_exit(
            "5803", 300, "DASHBOARD"
        )

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:DASHBOARD",
            300,
            1520
        )

        result = get_paper_dashboard()

        self.assertEqual(result["positions"], [])
        self.assertEqual(
            result["account"]["cash_balance"],
            507500
        )
        self.assertEqual(
            result["account"]["realized_pnl"],
            7500
        )
        self.assertEqual(len(result["fills"]), 2)

    def test_dashboard_read_only(self):

        from paper_dashboard import get_paper_dashboard
        from database import connect_db

        self.prepare_sell_position()

        with connect_db() as conn:
            before = list(conn.iterdump())

        get_paper_dashboard()

        with connect_db() as conn:
            after = list(conn.iterdump())

        self.assertEqual(before, after)


    def make_valuation_fixture(self):

        return {
            "symbol": "5803",
            "exchange": 1,
            "quantity": 300,
            "valuation_ready": True,
            "current_price": 1520,
            "acquisition_cost": 448500,
            "market_value": 456000,
            "unrealized_pnl": 7500,
            "unrealized_pnl_rate": 1.6722
        }

    def test_valuation_flat_account(self):

        from paper_sell_database import init_sell_db
        from paper_valuation_database import save_valuation
        from paper_dashboard import get_paper_dashboard

        init_sell_db()

        save_valuation([])

        result = get_paper_dashboard()

        self.assertEqual(
            result["account"]["market_equity"],
            500000
        )

        self.assertEqual(
            result["account"]["valuation_status"],
            "FLAT"
        )

    def test_valuation_open_position(self):

        from paper_valuation_database import save_valuation
        from paper_dashboard import get_paper_dashboard

        self.prepare_sell_position()

        save_valuation([
            self.make_valuation_fixture()
        ])

        result = get_paper_dashboard()

        self.assertEqual(
            result["account"]["market_equity"],
            507500
        )

        self.assertEqual(
            result["account"]["unrealized_pnl"],
            7500
        )

        self.assertEqual(
            result["positions"][0]["current_price"],
            1520
        )

    def test_valuation_missing_position(self):

        from paper_valuation_database import save_valuation
        from paper_dashboard import get_paper_dashboard

        self.prepare_sell_position()

        save_valuation([])

        result = get_paper_dashboard()

        self.assertIsNone(
            result["account"]["market_equity"]
        )

        self.assertFalse(
            result["valuation_history"][0]["valuation_ready"]
        )

    def test_valuation_invalid_quantity(self):

        from paper_valuation_database import save_valuation

        self.prepare_sell_position()

        row = self.make_valuation_fixture()
        row["quantity"] = 100

        with self.assertRaises(ValueError):

            save_valuation([row])

    def test_valuation_stale_after_sell(self):

        from paper_valuation_database import save_valuation
        from paper_dashboard import get_paper_dashboard
        from paper_sell_engine import execute_synthetic_sell

        self.prepare_sell_position()

        save_valuation([
            self.make_valuation_fixture()
        ])

        order_id = self.create_market_exit(
            "5803", 100, "VALUATION"
        )

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:VALUATION",
            100,
            1520
        )

        result = get_paper_dashboard()

        self.assertEqual(
            result["account"]["valuation_status"],
            "STALE"
        )

        self.assertIsNone(
            result["account"]["market_equity"]
        )

    def test_valuation_expired_snapshot(self):

        from paper_valuation_database import save_valuation
        from paper_dashboard import get_paper_dashboard
        from database import connect_db

        self.prepare_sell_position()

        save_valuation([
            self.make_valuation_fixture()
        ])

        with connect_db() as conn:

            conn.execute("""
                UPDATE paper_valuation_snapshots
                SET captured_at = ?
            """, ("2020-01-01T10:00:00+09:00",))

        result = get_paper_dashboard()

        self.assertEqual(
            result["account"]["valuation_status"],
            "STALE"
        )

        self.assertIsNone(
            result["positions"][0]["current_price"]
        )



    def test_service_database_submission(self):

        from paper_order_service import submit_paper_orders

        result = submit_paper_orders(1)

        self.assertEqual(result["mode"], "PAPER")
        self.assertEqual(result["created_count"], 1)
        self.assertEqual(result["pending_count"], 1)
        self.assertEqual(result["rejected_count"], 0)
        self.assertFalse(result["order_allowed"])

        account = get_account()

        self.assertEqual(account["cash_balance"], 500000)
        self.assertEqual(account["reserved_cash"], 252850)
        self.assertEqual(account["available_cash"], 247150)

        orders = get_orders()

        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]["status"], "PENDING")


    def test_service_database_duplicate(self):

        from paper_order_service import submit_paper_orders

        submit_paper_orders(1)

        before = get_account()

        with self.assertRaises(PaperOrderError):

            submit_paper_orders(1)

        self.assertEqual(len(get_orders()), 1)
        self.assertEqual(get_account(), before)


    def test_service_database_zero_approved(self):

        from paper_order_service import submit_paper_orders

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE risk_runs
                SET approved_count = 0
            """)

            conn.execute("""
                UPDATE risk_items
                SET status = 'REJECTED'
            """)

        result = submit_paper_orders(1)

        self.assertEqual(result["created_count"], 0)
        self.assertEqual(result["pending_count"], 0)
        self.assertEqual(get_orders(), [])
        self.assertEqual(get_account()["reserved_cash"], 0)


    def test_service_database_risk_rejected(self):

        from paper_order_service import submit_paper_orders

        with database.connect_db() as conn:

            row = conn.execute("""
                SELECT result_json
                FROM risk_items
                WHERE id = 1
            """).fetchone()

            item = json.loads(row["result_json"])

            item["stop_price"] = 2400

            conn.execute("""
                UPDATE risk_items
                SET stop_price = 2400,
                    result_json = ?
                WHERE id = 1
            """, (json.dumps(item),))

        with self.assertRaises(PaperOrderError):

            submit_paper_orders(1)

        self.assertEqual(get_orders(), [])
        self.assertEqual(get_account()["reserved_cash"], 0)


    def verify_current_test_database(self):

        from verification_database import verify_database

        with database.connect_db() as conn:

            conn.execute("PRAGMA query_only = ON")
            conn.execute("BEGIN")

            return verify_database(conn)


    def test_verification_pending_account(self):

        from paper_order_service import submit_paper_orders

        submit_paper_orders(1)

        result = self.verify_current_test_database()

        self.assertEqual(result["pending_buy_count"], 1)
        self.assertEqual(result["position_count"], 0)
        self.assertEqual(result["account_integrity"], "PASS")
        self.assertEqual(result["accounting_conservation"], "PASS")


    def test_verification_open_account(self):

        self.prepare_sell_position()

        result = self.verify_current_test_database()

        self.assertEqual(result["position_count"], 1)
        self.assertEqual(result["table_counts"]["paper_fills"], 1)
        self.assertEqual(result["portfolio_integrity"], "PASS")


    def test_verification_closed_account(self):

        from paper_sell_engine import execute_synthetic_sell

        self.prepare_sell_position()

        order_id = self.create_market_exit(
            "5803", 300, "VERIFY"
        )

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:VERIFY",
            300,
            1520
        )

        result = self.verify_current_test_database()

        self.assertEqual(result["position_count"], 0)
        self.assertEqual(result["table_counts"]["paper_fills"], 1)
        self.assertEqual(result["table_counts"]["paper_sell_fills"], 1)
        self.assertEqual(result["accounting_conservation"], "PASS")

        account = get_account()

        self.assertEqual(account["cash_balance"], 507500)
        self.assertEqual(account["realized_pnl"], 7500)


    def test_verification_corrupted_account(self):

        from paper_order_manager import PaperOrderError

        self.prepare_sell_position()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_accounts
                SET cash_balance = cash_balance + 100
            """)

        with self.assertRaises(PaperOrderError):

            self.verify_current_test_database()



    def test_exit_positions_open_database(self):

        from paper_exit_positions import get_exit_positions

        self.prepare_sell_position()

        positions = get_exit_positions()

        self.assertEqual(len(positions), 1)
        self.assertEqual(positions[0]["quantity"], 300)
        self.assertEqual(positions[0]["stop_price"], 1480)
        self.assertEqual(positions[0]["target_price"], 1540)


    def test_exit_positions_partial_database(self):

        from paper_exit_positions import get_exit_positions
        from paper_sell_engine import execute_synthetic_sell

        self.prepare_sell_position()

        order_id = self.create_market_exit(
            "5803", 100, "EXIT_CYCLE_PARTIAL"
        )

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:EXIT_CYCLE_PARTIAL",
            100,
            1520
        )

        positions = get_exit_positions()

        self.assertEqual(len(positions), 1)
        self.assertEqual(positions[0]["quantity"], 200)
        self.assertEqual(positions[0]["stop_price"], 1480)
        self.assertEqual(positions[0]["target_price"], 1540)


    def test_exit_positions_closed_database(self):

        from paper_exit_positions import get_exit_positions
        from paper_sell_engine import execute_synthetic_sell

        self.prepare_sell_position()

        order_id = self.create_market_exit(
            "5803", 300, "EXIT_CYCLE_CLOSED"
        )

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:EXIT_CYCLE_CLOSED",
            300,
            1520
        )

        self.assertEqual(get_exit_positions(), [])



    def test_buy_engine_rejects_forged_quote_key(self):

        from paper_fill_engine import apply_buy_fill
        from unittest.mock import patch
        from market_calendar import japan_time

        self.prepare_execution(300)

        board = self.make_live_test_board(
            1495, 1494, 100
        )

        before = get_account()

        with patch(
            "paper_board_validation.validate_board",
            return_value=japan_time()
        ):

            with self.assertRaises(PaperOrderError):

                with database.connect_db() as conn:

                    conn.execute("BEGIN IMMEDIATE")

                    apply_buy_fill(
                        conn,
                        1,
                        "PAPER_BOARD:" + "0" * 64,
                        100,
                        1495,
                        board=board
                    )

        self.assertEqual(get_account(), before)

        with database.connect_db() as conn:

            count = conn.execute(
                "SELECT COUNT(*) FROM paper_fills"
            ).fetchone()[0]

        self.assertEqual(count, 0)


    def test_sell_engine_rejects_forged_quote_key(self):

        from paper_sell_engine import execute_sell_fill
        from unittest.mock import patch
        from market_calendar import japan_time

        self.prepare_sell_position()

        order_id = self.create_market_exit(
            "5803", 300, "FORGED_KEY"
        )

        board = self.make_live_test_board(
            1521, 1520, 100
        )

        before = get_account()

        with patch(
            "paper_board_validation.validate_board",
            return_value=japan_time()
        ):

            with self.assertRaises(PaperOrderError):

                execute_sell_fill(
                    order_id,
                    "PAPER_BOARD:SELL:" + "0" * 64,
                    100,
                    1520,
                    board=board
                )

        self.assertEqual(get_account(), before)

        with database.connect_db() as conn:

            count = conn.execute(
                "SELECT COUNT(*) FROM paper_sell_fills"
            ).fetchone()[0]

        self.assertEqual(count, 0)



    def test_cleanup_flat_account(self):

        from paper_sell_database import init_sell_db
        from paper_session_cleanup import cleanup_session

        init_sell_db()

        result = cleanup_session()

        self.assertEqual(result["cancelled_buy_count"], 0)
        self.assertEqual(result["cancelled_sell_count"], 0)
        self.assertEqual(result["summary"]["status"], "FLAT")


    def test_cleanup_pending_buy(self):

        from paper_sell_database import init_sell_db
        from paper_session_cleanup import cleanup_session

        self.prepare_execution(300)
        init_sell_db()

        result = cleanup_session()

        self.assertEqual(result["cancelled_buy_count"], 1)
        self.assertEqual(result["summary"]["status"], "FLAT")
        self.assertEqual(get_account()["reserved_cash"], 0)
        self.assertEqual(get_account()["cash_balance"], 500000)


    def test_cleanup_partial_buy(self):

        from paper_fill_engine import execute_synthetic_fill
        from paper_sell_database import init_sell_db
        from paper_session_cleanup import cleanup_session

        self.prepare_execution(300)

        execute_synthetic_fill(
            1,
            "SYNTHETIC:CLEANUP:BUY",
            100,
            1495
        )

        init_sell_db()

        result = cleanup_session()

        self.assertEqual(result["cancelled_buy_count"], 1)
        self.assertEqual(result["summary"]["status"], "UNSETTLED")
        self.assertEqual(get_account()["reserved_cash"], 0)

        positions = result["summary"]["remaining_positions"]

        self.assertEqual(positions[0]["quantity"], 100)


    def test_cleanup_pending_sell(self):

        from paper_session_cleanup import cleanup_session

        self.prepare_sell_position()

        self.create_market_exit(
            "5803", 300, "CLEANUP_PENDING"
        )

        result = cleanup_session()

        self.assertEqual(result["cancelled_sell_count"], 1)
        self.assertEqual(result["summary"]["pending_sells"], 0)

        positions = result["summary"]["remaining_positions"]

        self.assertEqual(positions[0]["quantity"], 300)


    def test_cleanup_partial_sell(self):

        from paper_session_cleanup import cleanup_session
        from paper_sell_engine import execute_synthetic_sell

        self.prepare_sell_position()

        order_id = self.create_market_exit(
            "5803", 300, "CLEANUP_PARTIAL"
        )

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:CLEANUP_PARTIAL",
            100,
            1520
        )

        result = cleanup_session()

        self.assertEqual(result["cancelled_sell_count"], 1)

        positions = result["summary"]["remaining_positions"]

        self.assertEqual(positions[0]["quantity"], 200)
        self.assertEqual(get_account()["realized_pnl"], 2500)


    def test_cleanup_idempotent(self):

        from paper_sell_database import init_sell_db
        from paper_session_cleanup import cleanup_session

        self.prepare_execution(300)
        init_sell_db()

        cleanup_session()

        before = get_account()

        result = cleanup_session()

        self.assertEqual(result["cancelled_buy_count"], 0)
        self.assertEqual(result["cancelled_sell_count"], 0)
        self.assertEqual(get_account(), before)


    def test_carryover_recreates_remaining_sell(self):

        from unittest.mock import patch
        from paper_carryover import prepare_recovery_exits
        from paper_sell_engine import execute_synthetic_sell

        self.prepare_sell_position()

        order_id = self.create_market_exit(
            "5803", 300, "CARRYOVER"
        )

        execute_synthetic_sell(
            order_id,
            "SYNTHETIC:SELL:CARRYOVER",
            100,
            1520
        )

        with patch(
            "paper_carryover.is_market_open",
            return_value=True
        ):

            result = prepare_recovery_exits()

        self.assertEqual(result["sell_order_count"], 1)

        order = result["sell_orders"][0]

        self.assertEqual(order["quantity"], 200)
        self.assertEqual(order["reserved_quantity"], 200)
        self.assertEqual(order["status"], "PENDING")

        self.assertNotEqual(
            order["sell_order_id"],
            order_id
        )

        self.verify_current_test_database()


    def test_carryover_market_closed(self):

        from unittest.mock import patch
        from paper_carryover import prepare_recovery_exits

        self.prepare_sell_position()

        before = get_account()

        with patch(
            "paper_carryover.is_market_open",
            return_value=False
        ):

            with self.assertRaises(RuntimeError):

                prepare_recovery_exits()

        self.assertEqual(get_account(), before)


if __name__ == "__main__":

    unittest.main()
