import inspect
import unittest

from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch

from paper_exit_strategy import evaluate_exit
from paper_exit_service import is_exit_window
from paper_order_execution import activate_order
from paper_trading_monitor import monitor_trading_once


class PaperExitTests(unittest.TestCase):

    def evaluate(self, price, end_of_day=False):

        return evaluate_exit(
            current_price=price,
            stop_price=1480,
            target_price=1540,
            end_of_day=end_of_day
        )

    def test_hold(self):

        result = self.evaluate(1500)

        self.assertFalse(result["exit"])
        self.assertEqual(result["reason"], "HOLD")

    def test_stop_loss(self):

        result = self.evaluate(1470)

        self.assertTrue(result["exit"])
        self.assertEqual(result["reason"], "STOP_LOSS")

    def test_stop_boundary(self):

        self.assertTrue(
            self.evaluate(1480)["exit"]
        )

    def test_take_profit(self):

        result = self.evaluate(1550)

        self.assertTrue(result["exit"])
        self.assertEqual(result["reason"], "TAKE_PROFIT")

    def test_target_boundary(self):

        self.assertTrue(
            self.evaluate(1540)["exit"]
        )

    def test_end_of_day(self):

        result = self.evaluate(1500, True)

        self.assertTrue(result["exit"])
        self.assertEqual(result["reason"], "END_OF_DAY")

    def test_end_of_day_no_quote(self):

        self.assertTrue(
            self.evaluate(None, True)["exit"]
        )

    def test_no_quote(self):

        self.assertFalse(
            self.evaluate(None)["exit"]
        )

    def test_invalid_prices(self):

        with self.assertRaises(ValueError):

            evaluate_exit(1500, 1540, 1480)

    def test_before_exit_window(self):

        current = datetime(
            2026, 12, 30, 15, 19,
            tzinfo=ZoneInfo("Asia/Tokyo")
        )

        self.assertFalse(is_exit_window(current))

    def test_exit_window(self):

        current = datetime(
            2026, 12, 30, 15, 20,
            tzinfo=ZoneInfo("Asia/Tokyo")
        )

        self.assertTrue(is_exit_window(current))

    def test_activation_risk_argument(self):

        signature = inspect.signature(
            activate_order
        )

        self.assertIn(
            "enforce_risk",
            signature.parameters
        )

    @patch("paper_trading_monitor.is_market_open", return_value=True)
    @patch("paper_trading_monitor.is_exit_window", return_value=True)
    @patch("paper_trading_monitor.run_exit_strategy")
    @patch("paper_trading_monitor.monitor_positions_once")
    @patch("paper_trading_monitor.monitor_once")
    def test_end_of_day_disables_buy(
        self, buy, sell, exits, window, market
    ):

        result = monitor_trading_once()

        exits.assert_called_once()
        sell.assert_called_once()
        buy.assert_not_called()

        self.assertEqual(
            result["buy"]["status"],
            "BUY_DISABLED"
        )

    @patch("paper_trading_monitor.is_market_open", return_value=True)
    @patch("paper_trading_monitor.is_exit_window", return_value=False)
    @patch("paper_trading_monitor.run_exit_strategy")
    @patch("paper_trading_monitor.monitor_positions_once")
    @patch("paper_trading_monitor.monitor_once")
    def test_normal_monitor(
        self, buy, sell, exits, window, market
    ):

        monitor_trading_once()

        exits.assert_called_once()
        sell.assert_called_once()
        buy.assert_called_once()


if __name__ == "__main__":
    unittest.main()
