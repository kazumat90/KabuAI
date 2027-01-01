import unittest

from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch

from paper_board_execution import quote_key
from paper_board_validation import validate_board
from market_validator import MarketValidationError
from paper_monitor import monitor_once


class PaperMonitorTests(unittest.TestCase):

    def setUp(self):

        self.current = datetime(
            2026, 12, 30, 10, 0, 0,
            tzinfo=ZoneInfo("Asia/Tokyo")
        )

        self.board = {
            "Symbol": "5803",
            "Exchange": 1,
            "SecurityType": 1,
            "Sell1": {
                "Price": 1500,
                "Qty": 200,
                "Sign": "0101",
                "Time": self.current.isoformat()
            },
            "Buy1": {
                "Price": 1499,
                "Qty": 200,
                "Sign": "0101",
                "Time": self.current.isoformat()
            }
        }

    def test_valid_board(self):

        validate_board(
            "5803", self.board, self.current
        )

    def test_stale_board(self):

        self.board["Sell1"]["Time"] = (
            "2026-12-30T09:50:00+09:00"
        )

        with self.assertRaises(MarketValidationError):

            validate_board(
                "5803", self.board, self.current
            )

    def test_symbol_mismatch(self):

        with self.assertRaises(MarketValidationError):

            validate_board(
                "7203", self.board, self.current
            )

    def test_crossed_board(self):

        self.board["Buy1"]["Price"] = 1501

        with self.assertRaises(MarketValidationError):

            validate_board(
                "5803", self.board, self.current
            )

    def test_same_quote_same_key(self):

        self.assertEqual(
            quote_key(self.board),
            quote_key(self.board.copy())
        )

    def test_changed_quantity_same_key(self):

        old = quote_key(self.board)

        self.board["Sell1"]["Qty"] = 300

        self.assertEqual(
            old, quote_key(self.board)
        )

    @patch("paper_monitor.is_market_open", return_value=False)
    @patch("paper_monitor.kabu_api")
    def test_closed_market(self, api, market):

        result = monitor_once()

        self.assertEqual(
            result["status"], "MARKET_CLOSED"
        )

        api.authenticate.assert_not_called()

    @patch("paper_monitor.is_market_open", return_value=True)
    @patch("paper_monitor.get_pending_orders", return_value=[])
    @patch("paper_monitor.kabu_api")
    def test_no_orders(self, api, orders, market):

        result = monitor_once()

        self.assertEqual(
            result["status"], "NO_PENDING_ORDERS"
        )

        api.authenticate.assert_not_called()

    @patch("paper_monitor.is_market_open", return_value=True)
    @patch("paper_monitor.get_pending_orders")
    @patch("paper_monitor.kabu_api")
    @patch("paper_monitor.execute_board_buy")
    def test_monitor_dispatch(self, execute, api, orders, market):

        orders.return_value = [
            {"id": 1, "symbol": "5803", "exchange": 1},
            {"id": 2, "symbol": "5803", "exchange": 1}
        ]

        api.get_board.return_value = self.board

        execute.return_value = {
            "matched": True,
            "order_allowed": False
        }

        result = monitor_once()

        api.get_board.assert_called_once_with("5803", 1)

        self.assertEqual(execute.call_count, 2)
        self.assertEqual(result["checked_orders"], 2)
        self.assertFalse(result["order_allowed"])


if __name__ == "__main__":
    unittest.main()
