import unittest

from contextlib import nullcontext
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch

from paper_daily_state import select_daily_action

import daily_paper_runner as D


class DailyStateTests(unittest.TestCase):

    def action(self, status="FLAT", **kwargs):

        options = {
            "trading_day": True,
            "market_open": True,
            "morning_window": True,
            "after_close": False,
            "carryover": False
        }

        pending_sells = kwargs.pop("pending_sells", 0)

        options.update(kwargs)

        return select_daily_action(
            {
                "status": status,
                "pending_sells": pending_sells
            },
            **options
        )

    def test_normal(self):
        self.assertEqual(self.action(), "NORMAL")

    def test_recover(self):
        self.assertEqual(
            self.action("UNSETTLED"),
            "RECOVER"
        )

    def test_carryover(self):
        self.assertEqual(
            self.action("UNSETTLED", carryover=True),
            "LIQUIDATE"
        )

    def test_pending_sell(self):
        self.assertEqual(
            self.action("UNSETTLED", pending_sells=1),
            "LIQUIDATE"
        )

    def test_holiday(self):
        self.assertEqual(
            self.action(trading_day=False),
            "CLEANUP"
        )

    def test_after_close(self):
        self.assertEqual(
            self.action("UNSETTLED", after_close=True),
            "CLEANUP"
        )

    def test_lunch_break(self):
        self.assertEqual(
            self.action(
                "UNSETTLED",
                market_open=False,
                morning_window=False
            ),
            "WAIT"
        )

    def test_afternoon_flat(self):
        self.assertEqual(
            self.action(morning_window=False),
            "SKIP"
        )

    def test_afternoon_recovery(self):
        self.assertEqual(
            self.action(
                "UNSETTLED",
                morning_window=False
            ),
            "RECOVER"
        )

    def test_invalid_status(self):
        with self.assertRaises(RuntimeError):
            self.action("UNKNOWN")


class DailyRunnerTests(unittest.TestCase):

    def setUp(self):

        patches = {
            "pipeline_lock": {
                "side_effect": nullcontext
            },
            "init_sell_db": {},
            "verify_recovery_database": {},
            "get_session_summary": {
                "return_value": {
                    "status": "FLAT",
                    "pending_sells": 0
                }
            },
            "japan_time": {
                "return_value": datetime(
                    2027, 1, 4, 9, 30,
                    tzinfo=ZoneInfo("Asia/Tokyo")
                )
            },
            "is_trading_day": {
                "return_value": True
            },
            "is_market_open": {
                "return_value": True
            },
            "is_morning_window": {
                "return_value": True
            },
            "has_carryover": {
                "return_value": False
            },
            "run_paper_session": {
                "return_value": 0
            },
            "run_recovery": {
                "return_value": 0
            },
            "run_liquidation": {
                "return_value": 0
            },
            "cleanup_session": {
                "return_value": {
                    "summary": {"status": "FLAT"}
                }
            },
            "log": {}
        }

        for name, kwargs in patches.items():

            p = patch.object(D, name, **kwargs)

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

    def unsettled_then_flat(self):

        self.get_session_summary.side_effect = [
            {
                "status": "UNSETTLED",
                "pending_sells": 0
            },
            {
                "status": "FLAT",
                "pending_sells": 0
            }
        ]

    def test_dry_run(self):

        self.assertEqual(D.run_daily(), 0)

        self.init_sell_db.assert_not_called()
        self.run_paper_session.assert_not_called()

    def test_normal_run(self):

        self.assertEqual(
            D.run_daily(execute=True), 0
        )

        self.run_paper_session.assert_called_once_with(
            execute=True,
            interval=5
        )

        self.run_recovery.assert_not_called()
        self.run_liquidation.assert_not_called()

    def test_recovery_run(self):

        self.unsettled_then_flat()

        self.assertEqual(
            D.run_daily(execute=True), 0
        )

        self.run_recovery.assert_called_once_with(
            execute=True,
            interval=5
        )

        self.run_paper_session.assert_not_called()

    def test_liquidation_run(self):

        self.unsettled_then_flat()

        self.has_carryover.return_value = True

        self.assertEqual(
            D.run_daily(execute=True), 0
        )

        self.run_liquidation.assert_called_once_with(
            execute=True,
            interval=5
        )

        self.run_paper_session.assert_not_called()

    def test_holiday_cleanup(self):

        self.is_trading_day.return_value = False

        self.assertEqual(
            D.run_daily(execute=True), 0
        )

        self.cleanup_session.assert_called_once()
        self.run_paper_session.assert_not_called()

    def test_invalid_database(self):

        self.verify_recovery_database.side_effect = (
            RuntimeError("Invalid database")
        )

        with self.assertRaises(RuntimeError):

            D.run_daily(execute=True)

        self.run_paper_session.assert_not_called()
        self.run_recovery.assert_not_called()
        self.run_liquidation.assert_not_called()


if __name__ == "__main__":

    unittest.main()
