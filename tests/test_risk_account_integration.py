import unittest

from contextlib import ExitStack
from unittest.mock import patch

from risk_executor import run_risk
from paper_risk_context import build_risk_context


class RiskAccountIntegrationTests(unittest.TestCase):

    def setUp(self):

        stack = ExitStack()
        self.addCleanup(stack.close)

        self.stocks = {
            "5803": {
                "symbol": "5803",
                "name": "Test A",
                "total_score": 80
            },
            "7203": {
                "symbol": "7203",
                "name": "Test B",
                "total_score": 70
            }
        }

        self.buys = [
            {
                "symbol": symbol,
                "decision": "BUY",
                "confidence": 80
            }
            for symbol in self.stocks
        ]

        self.ai = {"id": 1}
        self.pipeline = {"id": 1}

        stack.enter_context(
            patch(
                "risk_executor.init_risk_db"
            )
        )

        stack.enter_context(
            patch(
                "risk_executor.load_source",
                return_value=(
                    self.ai,
                    self.pipeline
                )
            )
        )

        stack.enter_context(
            patch(
                "risk_executor.validate_source",
                return_value=(
                    self.stocks,
                    self.buys
                )
            )
        )

        self.market_guard = stack.enter_context(
            patch(
                "risk_executor.validate_market_source"
            )
        )

        self.context = stack.enter_context(
            patch(
                "risk_executor.get_market_risk_context",
                return_value=self.make_context()
            )
        )

        self.start = stack.enter_context(
            patch(
                "risk_executor.start_risk_run",
                return_value=1
            )
        )

        self.finish = stack.enter_context(
            patch(
                "risk_executor.finish_risk_run"
            )
        )

        self.fail = stack.enter_context(
            patch(
                "risk_executor.fail_risk_run"
            )
        )

        self.market = stack.enter_context(
            patch(
                "risk_executor.evaluate_latest_market",
                side_effect=self.approve
            )
        )

        self.review = stack.enter_context(
            patch(
                "risk_executor.evaluate_trade",
                side_effect=self.approve
            )
        )

        stack.enter_context(
            patch(
                "socket.socket.connect",
                side_effect=AssertionError(
                    "Network access forbidden"
                )
            )
        )

    def make_context(self, **overrides):

        snapshot = {
            "mode": "PAPER",
            "book_equity": 500000,
            "available_cash": 500000,
            "committed_exposure": 0,
            "daily_realized_loss": 0,
            "occupied_symbol_count": 0,
            "position_count": 0,
            "pending_buy_count": 0,
            "reserved_cash": 0,
            "risk_ready": True,
            "snapshot_at": (
                "2026-12-31T10:00:00+09:00"
            ),
            "order_allowed": False
        }

        snapshot.update(overrides)

        return build_risk_context(snapshot)

    def approve(self, stock, decision, **kwargs):

        return {
            "symbol": stock["symbol"],
            "name": stock["name"],
            "status": "APPROVED",
            "quantity": 100,
            "investment": 100000,
            "estimated_loss": 1000,
            "order_allowed": False
        }

    def execute(self):

        return run_risk(
            ai_run_id=1,
            mode="MARKET"
        )

    def test_market_account_balance(self):

        self.context.return_value = self.make_context(
            book_equity=480000,
            available_cash=480000
        )

        result = self.execute()

        first = self.market.call_args_list[0].kwargs

        self.assertEqual(first["equity"], 480000)
        self.assertEqual(
            first["available_cash"], 480000
        )

        self.assertEqual(
            result["remaining_cash"], 280000
        )

        self.assertEqual(
            result["approved_count"], 2
        )

    def test_market_daily_loss_forwarded(self):

        self.context.return_value = self.make_context(
            daily_realized_loss=3000
        )

        result = self.execute()

        first = self.market.call_args_list[0].kwargs

        self.assertEqual(
            first["daily_risk_used"], 3000
        )

        self.assertEqual(
            result["total_estimated_risk"], 2000
        )

        self.assertEqual(
            result["projected_daily_risk_used"],
            5000
        )

    def test_market_sequential_allocation(self):

        result = self.execute()

        second = self.market.call_args_list[1].kwargs

        self.assertEqual(
            second["available_cash"], 400000
        )

        self.assertEqual(
            second["current_exposure"], 100000
        )

        self.assertEqual(
            second["daily_risk_used"], 1000
        )

        self.assertEqual(
            second["position_count"], 1
        )

        self.assertEqual(
            result["total_investment"], 200000
        )

        self.assertEqual(
            result["remaining_cash"], 300000
        )

    def test_market_existing_position_blocks(self):

        self.context.return_value = self.make_context(
            available_cash=350000,
            committed_exposure=150000,
            occupied_symbol_count=1,
            position_count=1,
            risk_ready=False
        )

        result = self.execute()

        self.market.assert_not_called()

        self.assertEqual(result["approved_count"], 0)
        self.assertEqual(result["rejected_count"], 2)
        self.assertEqual(result["total_investment"], 0)

        self.assertEqual(
            result["projected_total_exposure"],
            150000
        )

    def test_market_pending_order_blocks(self):

        self.context.return_value = self.make_context(
            available_cash=350000,
            committed_exposure=150000,
            reserved_cash=150000,
            occupied_symbol_count=1,
            pending_buy_count=1,
            risk_ready=False
        )

        result = self.execute()

        self.market.assert_not_called()

        self.assertEqual(result["approved_count"], 0)

    def test_market_daily_limit_blocks(self):

        self.context.return_value = self.make_context(
            daily_realized_loss=10000
        )

        result = self.execute()

        self.market.assert_not_called()

        self.assertEqual(result["rejected_count"], 2)

        self.assertIn(
            "Daily risk limit reached",
            result["items"][0]["reasons"]
        )

    def test_market_snapshot_failure(self):

        self.context.side_effect = RuntimeError(
            "Account unavailable"
        )

        with self.assertRaises(RuntimeError):

            self.execute()

        self.start.assert_not_called()
        self.market.assert_not_called()
        self.finish.assert_not_called()

    def test_market_evaluation_failure(self):

        self.market.side_effect = RuntimeError(
            "Evaluation failed"
        )

        with self.assertRaises(RuntimeError):

            self.execute()

        self.fail.assert_called_once()
        self.finish.assert_not_called()

    def test_market_permission_violation(self):

        item = self.approve(
            self.stocks["5803"],
            self.buys[0]
        )

        item["order_allowed"] = True

        self.market.side_effect = None
        self.market.return_value = item

        from risk_executor import RiskExecutionError

        with self.assertRaises(RiskExecutionError):

            self.execute()

        self.fail.assert_called_once()
        self.finish.assert_not_called()

    def test_market_context_persisted(self):

        result = self.execute()

        self.assertEqual(
            result["account_context"],
            self.context.return_value
        )

        settings = self.start.call_args.args[4]

        self.assertEqual(
            settings["account_context"],
            self.context.return_value
        )

        self.finish.assert_called_once_with(
            1, result
        )

    def test_review_does_not_read_account(self):

        result = run_risk(
            ai_run_id=1,
            mode="REVIEW"
        )

        self.context.assert_not_called()
        self.market.assert_not_called()
        self.market_guard.assert_not_called()

        self.assertEqual(self.review.call_count, 2)

        self.assertEqual(
            result["initial_capital"], 500000
        )

        self.assertIsNone(
            result["account_context"]
        )

    def test_market_no_buy_candidates(self):

        self.buys.clear()

        result = self.execute()

        self.market.assert_not_called()

        self.assertEqual(result["buy_count"], 0)
        self.assertEqual(result["approved_count"], 0)
        self.assertEqual(result["rejected_count"], 0)
        self.assertEqual(result["items"], [])
        self.assertFalse(result["order_allowed"])


if __name__ == "__main__":

    unittest.main()
