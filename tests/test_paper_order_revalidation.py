import unittest

from unittest.mock import patch, MagicMock

from paper_order_revalidation import revalidate_orders
from paper_order_service import submit_paper_orders


class OrderRevalidationTests(unittest.TestCase):

    def setUp(self):

        self.conn = MagicMock()

        self.conn.execute.return_value.fetchall.return_value = []

        self.snapshot = {
            "account_id": 1,
            "position_count": 0,
            "book_equity": 500000,
            "available_cash": 500000,
            "committed_exposure": 0,
            "daily_realized_loss": 0
        }

        self.order = {
            "symbol": "5803",
            "quantity": 100,
            "entry_price": 250000,
            "stop_price": 247000
        }

        patcher = patch(
            "paper_order_revalidation.build_account_snapshot",
            return_value=self.snapshot
        )

        patcher.start()

        self.addCleanup(patcher.stop)

    def evaluate(self):

        return revalidate_orders(
            self.conn,
            [self.order]
        )

    def test_valid_order(self):

        self.assertTrue(
            self.evaluate()["eligible"]
        )

    def test_daily_loss_blocks(self):

        self.snapshot["daily_realized_loss"] = 8000

        self.assertFalse(
            self.evaluate()["eligible"]
        )

    def test_existing_position_blocks(self):

        self.snapshot["position_count"] = 1

        self.assertFalse(
            self.evaluate()["eligible"]
        )

    def test_pending_duplicate_blocks(self):

        self.conn.execute.return_value.fetchall.return_value = [
            {
                "symbol": "5803",
                "quantity": 100,
                "filled_quantity": 0,
                "limit_price": 100000,
                "stop_price": 99000
            }
        ]

        self.snapshot["available_cash"] = 400000
        self.snapshot["committed_exposure"] = 100000

        self.assertFalse(
            self.evaluate()["eligible"]
        )

    def test_pending_risk_blocks(self):

        self.conn.execute.return_value.fetchall.return_value = [
            {
                "symbol": "7203",
                "quantity": 100,
                "filled_quantity": 0,
                "limit_price": 100000,
                "stop_price": 96000
            }
        ]

        self.snapshot["available_cash"] = 400000
        self.snapshot["committed_exposure"] = 100000
        self.snapshot["daily_realized_loss"] = 4000

        result = self.evaluate()

        self.assertFalse(result["eligible"])

        self.assertIn(
            "Daily risk limit exceeded",
            result["reasons"]
        )

    @patch("paper_order_service.activate_order")
    @patch("paper_order_service.create_order_plans")
    def test_service_enforces_risk(self, create, activate):

        create.return_value = {
            "orders": [{"order_id": 1}]
        }

        activate.return_value = {
            "status": "PENDING"
        }

        result = submit_paper_orders(1)

        create.assert_called_once_with(
            1, enforce_risk=True
        )

        activate.assert_called_once_with(
            1, enforce_risk=True
        )

        self.assertEqual(
            result["pending_count"], 1
        )

        self.assertFalse(result["order_allowed"])


if __name__ == "__main__":

    unittest.main()
