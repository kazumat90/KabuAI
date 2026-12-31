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


if __name__ == "__main__":

    unittest.main()
