import unittest

from contextlib import nullcontext
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import Mock, patch

from kabu_api import KabuAPIError
from paper_retry import MonitorRetry

import recover_paper_session as R


class MonitorRetryTests(unittest.TestCase):

    def test_first_delay(self):

        retry = MonitorRetry()

        self.assertEqual(retry.next_delay(), 5)


    def test_backoff(self):

        retry = MonitorRetry()

        self.assertEqual(
            [retry.next_delay() for _ in range(7)],
            [5, 10, 20, 40, 60, 60, 60]
        )


    def test_reset(self):

        retry = MonitorRetry()

        retry.next_delay()
        retry.next_delay()
        retry.reset()

        self.assertEqual(retry.next_delay(), 5)


    def test_api_failure(self):

        retry = MonitorRetry()

        operation = Mock(
            side_effect=KabuAPIError("Offline")
        )

        result = retry.execute(operation)

        self.assertEqual(result["status"], "API_RETRY")
        self.assertEqual(result["consecutive_failures"], 1)
        self.assertEqual(result["retry_after_seconds"], 5)
        self.assertFalse(result["order_allowed"])


    def test_recovered(self):

        retry = MonitorRetry()

        operation = Mock(side_effect=[
            KabuAPIError("Offline"),
            KabuAPIError("Offline"),
            {"status": "SUCCESS"}
        ])

        retry.execute(operation)
        retry.execute(operation)

        result = retry.execute(operation)

        self.assertTrue(result["recovered"])
        self.assertEqual(result["previous_failures"], 2)
        self.assertEqual(retry.failures, 0)


    def test_database_error_propagates(self):

        retry = MonitorRetry()

        operation = Mock(
            side_effect=RuntimeError("Database error")
        )

        with self.assertRaises(RuntimeError):

            retry.execute(operation)


class PaperRecoveryTests(unittest.TestCase):

    def setUp(self):

        patches = {
            "pipeline_lock": {
                "side_effect": nullcontext
            },
            "init_sell_db": {},
            "verify_recovery_database": {},
            "get_session_summary": {
                "return_value": {"status": "FLAT"}
            },
            "cancel_pending_buys": {
                "return_value": []
            },
            "japan_time": {
                "return_value": datetime(
                    2026, 12, 30, 10, 30,
                    tzinfo=ZoneInfo("Asia/Tokyo")
                )
            },
            "is_trading_day": {
                "return_value": True
            },
            "run_monitor": {},
            "log": {}
        }

        for name, kwargs in patches.items():

            p = patch.object(R, name, **kwargs)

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


    def test_dry_run(self):

        self.assertEqual(R.run_recovery(), 0)

        self.init_sell_db.assert_not_called()
        self.run_monitor.assert_not_called()


    def test_flat_account(self):

        self.assertEqual(
            R.run_recovery(execute=True), 0
        )

        self.run_monitor.assert_not_called()
        self.cancel_pending_buys.assert_not_called()


    def test_invalid_interval(self):

        with self.assertRaises(ValueError):

            R.run_recovery(interval=0)


    def test_invalid_database(self):

        self.verify_recovery_database.side_effect = (
            RuntimeError("Invalid database")
        )

        with self.assertRaises(RuntimeError):

            R.run_recovery(execute=True)

        self.cancel_pending_buys.assert_not_called()
        self.run_monitor.assert_not_called()


    def test_pending_buy_only(self):

        self.get_session_summary.side_effect = [
            {"status": "UNSETTLED"},
            {"status": "FLAT"}
        ]

        self.assertEqual(
            R.run_recovery(execute=True), 0
        )

        self.cancel_pending_buys.assert_called_once()
        self.run_monitor.assert_not_called()


    def test_resume_position(self):

        self.get_session_summary.side_effect = [
            {"status": "UNSETTLED"},
            {"status": "UNSETTLED"},
            {"status": "FLAT"}
        ]

        self.assertEqual(
            R.run_recovery(execute=True), 0
        )

        self.run_monitor.assert_called_once_with(
            interval=5,
            once=False
        )


    def test_market_closed(self):

        self.is_trading_day.return_value = False

        self.get_session_summary.return_value = {
            "status": "UNSETTLED"
        }

        self.assertEqual(
            R.run_recovery(execute=True), 2
        )

        self.run_monitor.assert_not_called()


    def test_monitor_failure(self):

        self.get_session_summary.return_value = {
            "status": "UNSETTLED"
        }

        self.run_monitor.side_effect = RuntimeError(
            "Monitor failed"
        )

        with self.assertRaises(RuntimeError):

            R.run_recovery(execute=True)

        self.assertEqual(
            self.get_session_summary.call_count, 3
        )


if __name__ == "__main__":

    unittest.main()
