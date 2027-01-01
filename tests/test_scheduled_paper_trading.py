import unittest

from unittest.mock import patch
from contextlib import nullcontext
from datetime import datetime
from zoneinfo import ZoneInfo

import scheduled_paper_trading as S


class ScheduledPaperTradingTests(unittest.TestCase):

    def setUp(self):

        patches = {
            "japan_time": {
                "return_value": datetime(
                    2026, 12, 30, 9, 30,
                    tzinfo=ZoneInfo("Asia/Tokyo")
                )
            },
            "is_trading_day": {
                "return_value": True
            },
            "is_morning_window": {
                "return_value": True
            },
            "pipeline_lock": {
                "side_effect": nullcontext
            },
            "init_sell_db": {},
            "get_session_summary": {
                "return_value": {
                    "mode": "PAPER",
                    "status": "FLAT",
                    "order_allowed": False
                }
            },
            "run_scheduled": {
                "return_value": 0
            },
            "submit_paper_orders": {
                "return_value": {
                    "mode": "PAPER",
                    "created_count": 1,
                    "pending_count": 1,
                    "rejected_count": 0,
                    "order_allowed": False
                }
            },
            "run_monitor": {},
            "log": {}
        }

        for name, kwargs in patches.items():

            p = patch.object(S, name, **kwargs)

            setattr(self, name, p.start())

            self.addCleanup(p.stop)

        p = patch(
            "socket.socket.connect",
            side_effect=AssertionError(
                "Network prohibited"
            )
        )

        p.start()
        self.addCleanup(p.stop)

        self.risk = {
            "mode": "MARKET",
            "risk_run_id": 1,
            "approved_count": 1,
            "order_allowed": False
        }


    def execute_callback(self, execute, paper_callback):

        paper_callback(self.risk)

        return 0


    def test_dry_run(self):

        self.assertEqual(
            S.run_paper_session(), 0
        )

        self.run_scheduled.assert_not_called()
        self.init_sell_db.assert_not_called()


    def test_holiday(self):

        self.is_trading_day.return_value = False

        self.assertEqual(
            S.run_paper_session(execute=True), 0
        )

        self.run_scheduled.assert_not_called()


    def test_outside_window(self):

        self.is_morning_window.return_value = False

        self.assertEqual(
            S.run_paper_session(execute=True), 0
        )

        self.run_scheduled.assert_not_called()


    def test_invalid_interval(self):

        with self.assertRaises(ValueError):

            S.run_paper_session(interval=0)


    def test_non_paper_mode(self):

        with patch.object(
            S.Config,
            "TRADING_MODE",
            "LIVE"
        ):

            with self.assertRaises(RuntimeError):

                S.run_paper_session(execute=True)

        self.run_scheduled.assert_not_called()


    def test_unsettled_account(self):

        self.get_session_summary.return_value = {
            "status": "UNSETTLED"
        }

        with self.assertRaises(RuntimeError):

            S.run_paper_session(execute=True)

        self.run_scheduled.assert_not_called()


    def test_duplicate_schedule(self):

        self.assertEqual(
            S.run_paper_session(execute=True), 0
        )

        self.submit_paper_orders.assert_not_called()
        self.run_monitor.assert_not_called()


    def test_success(self):

        self.run_scheduled.side_effect = (
            self.execute_callback
        )

        self.assertEqual(
            S.run_paper_session(execute=True), 0
        )

        self.submit_paper_orders.assert_called_once_with(1)

        self.run_monitor.assert_called_once_with(
            interval=5,
            once=False
        )


    def test_zero_approved(self):

        self.risk["approved_count"] = 0

        self.run_scheduled.side_effect = (
            self.execute_callback
        )

        self.assertEqual(
            S.run_paper_session(execute=True), 0
        )

        self.submit_paper_orders.assert_not_called()
        self.run_monitor.assert_not_called()


    def test_permission_violation(self):

        self.risk["order_allowed"] = True

        with self.assertRaises(RuntimeError):

            S.submit_approved_orders(self.risk)

        self.submit_paper_orders.assert_not_called()


    def test_monitor_failure(self):

        self.run_scheduled.side_effect = (
            self.execute_callback
        )

        self.run_monitor.side_effect = RuntimeError(
            "Monitor failed"
        )

        with self.assertRaises(RuntimeError):

            S.run_paper_session(execute=True)

        self.assertEqual(
            self.get_session_summary.call_count, 2
        )


    def test_unsettled_at_close(self):

        self.run_scheduled.side_effect = (
            self.execute_callback
        )

        self.get_session_summary.side_effect = [
            {"status": "FLAT"},
            {"status": "UNSETTLED"}
        ]

        self.assertEqual(
            S.run_paper_session(execute=True), 2
        )


if __name__ == "__main__":

    unittest.main()
