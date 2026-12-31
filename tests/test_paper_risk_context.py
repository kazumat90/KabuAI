import unittest

from unittest.mock import patch

from paper_risk_context import (
    build_risk_context,
    get_market_risk_context
)


class PaperRiskContextTests(unittest.TestCase):

    def snapshot(self, **overrides):

        result = {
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

        result.update(overrides)

        return result

    def evaluate(self, **overrides):

        return build_risk_context(
            self.snapshot(**overrides)
        )

    def test_initial_account(self):

        result = self.evaluate()

        self.assertTrue(result["eligible"])
        self.assertEqual(result["equity"], 500000)
        self.assertEqual(
            result["available_cash"], 500000
        )
        self.assertFalse(result["order_allowed"])

    def test_changed_capital(self):

        result = self.evaluate(
            book_equity=480000,
            available_cash=480000
        )

        self.assertEqual(result["equity"], 480000)
        self.assertEqual(
            result["available_cash"], 480000
        )

    def test_daily_loss_forwarded(self):

        result = self.evaluate(
            daily_realized_loss=3000
        )

        self.assertEqual(
            result["daily_risk_used"], 3000
        )

        self.assertTrue(result["eligible"])

    def test_daily_limit_blocks(self):

        result = self.evaluate(
            book_equity=480000,
            available_cash=480000,
            daily_realized_loss=9600
        )

        self.assertFalse(result["eligible"])

        self.assertIn(
            "Daily risk limit reached",
            result["blocking_reasons"]
        )

    def test_position_blocks(self):

        result = self.evaluate(
            available_cash=350000,
            committed_exposure=150000,
            occupied_symbol_count=1,
            position_count=1,
            risk_ready=False
        )

        self.assertFalse(result["eligible"])
        self.assertEqual(
            result["position_count"], 1
        )

    def test_pending_order_blocks(self):

        result = self.evaluate(
            available_cash=350000,
            committed_exposure=150000,
            reserved_cash=150000,
            occupied_symbol_count=1,
            pending_buy_count=1,
            risk_ready=False
        )

        self.assertFalse(result["eligible"])

    def test_false_readiness_blocks(self):

        result = self.evaluate(
            risk_ready=False
        )

        self.assertFalse(result["eligible"])

    def test_non_paper_rejected(self):

        with self.assertRaises(ValueError):

            self.evaluate(mode="LIVE")

    def test_order_permission_rejected(self):

        with self.assertRaises(ValueError):

            self.evaluate(order_allowed=True)

    def test_snapshot_failure_propagates(self):

        with patch(
            "paper_risk_context.get_account_snapshot",
            side_effect=RuntimeError("DB unavailable")
        ):

            with self.assertRaises(RuntimeError):

                get_market_risk_context()


if __name__ == "__main__":

    unittest.main()
