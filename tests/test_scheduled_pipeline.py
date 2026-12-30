import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

import pandas as pd

import database
import scheduled_pipeline as sp


class ScheduleTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        db = patch.object(
            database,
            "DB_PATH",
            Path(self.temp.name) / "test.sqlite3"
        )

        db.start()
        self.addCleanup(db.stop)

        lock = patch(
            "pipeline_lock.LOCK_PATH",
            Path(self.temp.name) / "pipeline.lock"
        )

        lock.start()
        self.addCleanup(lock.stop)

        clock = patch(
            "scheduled_pipeline.japan_time",
            return_value=pd.Timestamp(
                "2026-12-30 09:30:00",
                tz="Asia/Tokyo"
            )
        )

        self.clock = clock.start()
        self.addCleanup(clock.stop)

        live = patch(
            "scheduled_pipeline.run_live",
            return_value={
                "id": 1,
                "status": "SUCCESS",
                "candidate_count": 8
            }
        )

        self.live = live.start()
        self.addCleanup(live.stop)

        ai = patch(
            "scheduled_pipeline.run_ai_analysis",
            return_value={
                "ai_run_id": 2,
                "pipeline_id": 1,
                "candidate_count": 8,
                "buy_count": 1,
                "wait_count": 4,
                "skip_count": 3
            }
        )

        self.ai = ai.start()
        self.addCleanup(ai.stop)

        def fake_risk(ai_run_id):

            count = self.ai.return_value["buy_count"]

            return {
                "risk_run_id": 3,
                "pipeline_id": 1,
                "ai_run_id": ai_run_id,
                "mode": "MARKET",
                "buy_count": count,
                "approved_count": count,
                "rejected_count": 0,
                "total_investment": 252850 * count,
                "remaining_cash": 500000 - 252850 * count,
                "total_estimated_risk": 1750 * count,
                "order_allowed": False,
                "items": [
                    {
                        "status": "APPROVED",
                        "order_allowed": False
                    }
                    for _ in range(count)
                ]
            }

        risk = patch(
            "scheduled_pipeline.run_risk_market",
            side_effect=fake_risk
        )

        self.risk = risk.start()
        self.addCleanup(risk.stop)


    def test_dry_run(self):

        self.assertEqual(sp.run_scheduled(), 0)
        self.live.assert_not_called()

    def test_holiday(self):

        self.clock.return_value = pd.Timestamp(
            "2027-01-01 09:30:00",
            tz="Asia/Tokyo"
        )

        self.assertEqual(sp.run_scheduled(True), 0)
        self.live.assert_not_called()

    def test_outside_window(self):

        self.clock.return_value = pd.Timestamp(
            "2026-12-30 13:30:00",
            tz="Asia/Tokyo"
        )

        self.assertEqual(sp.run_scheduled(True), 0)
        self.live.assert_not_called()

    def test_success_and_duplicate(self):

        self.assertEqual(sp.run_scheduled(True), 0)
        self.assertEqual(sp.run_scheduled(True), 0)

        self.assertEqual(self.live.call_count, 1)

        with database.connect_db() as conn:

            row = conn.execute(
                "SELECT * FROM scheduled_runs"
            ).fetchone()

        self.assertEqual(row["status"], "SUCCESS")
        self.assertEqual(row["pipeline_id"], 1)

        self.assertEqual(row["ai_run_id"], 2)
        self.assertEqual(row["risk_run_id"], 3)
        self.assertEqual(row["stage"], "FINISH")

        self.ai.assert_called_once_with(
            expected_pipeline_id=1
        )


    def test_failure_no_retry(self):

        self.live.side_effect = RuntimeError(
            "Synthetic failure"
        )

        with self.assertRaises(RuntimeError):

            sp.run_scheduled(True)

        self.assertEqual(sp.run_scheduled(True), 0)
        self.assertEqual(self.live.call_count, 1)

        with database.connect_db() as conn:

            row = conn.execute(
                "SELECT * FROM scheduled_runs"
            ).fetchone()

        self.assertEqual(row["status"], "FAILED")

    def test_interrupted_run(self):

        sp.init_schedule_db()

        self.assertTrue(
            sp.reserve_day("2026-12-30")
        )

        self.assertEqual(sp.run_scheduled(True), 0)

        self.live.assert_not_called()



    def test_ai_failure(self):

        self.ai.side_effect = RuntimeError(
            "Synthetic AI failure"
        )

        with self.assertRaises(RuntimeError):

            sp.run_scheduled(True)

        with database.connect_db() as conn:

            row = conn.execute(
                "SELECT * FROM scheduled_runs"
            ).fetchone()

        self.assertEqual(row["status"], "FAILED")
        self.assertEqual(row["stage"], "AI")
        self.assertEqual(row["pipeline_id"], 1)
        self.assertIsNone(row["ai_run_id"])

        self.assertEqual(sp.run_scheduled(True), 0)
        self.assertEqual(self.ai.call_count, 1)

    def test_market_failure_skips_ai(self):

        self.live.side_effect = RuntimeError(
            "Synthetic market failure"
        )

        with self.assertRaises(RuntimeError):

            sp.run_scheduled(True)

        self.ai.assert_not_called()

    def test_ai_pipeline_mismatch(self):

        self.ai.return_value["pipeline_id"] = 999

        with self.assertRaises(RuntimeError):

            sp.run_scheduled(True)

    def test_ai_candidate_mismatch(self):

        self.ai.return_value["candidate_count"] = 7

        with self.assertRaises(RuntimeError):

            sp.run_scheduled(True)

    def test_zero_candidates(self):

        self.live.return_value["candidate_count"] = 0

        self.ai.return_value.update({
            "candidate_count": 0,
            "buy_count": 0,
            "wait_count": 0,
            "skip_count": 0
        })

        self.assertEqual(sp.run_scheduled(True), 0)

        self.ai.assert_called_once_with(
            expected_pipeline_id=1
        )


    def test_risk_failure_no_retry(self):

        self.risk.side_effect = RuntimeError(
            "Synthetic risk failure"
        )

        with self.assertRaises(RuntimeError):

            sp.run_scheduled(True)

        with database.connect_db() as conn:

            row = conn.execute(
                "SELECT * FROM scheduled_runs"
            ).fetchone()

        self.assertEqual(row["status"], "FAILED")
        self.assertEqual(row["stage"], "RISK")
        self.assertEqual(row["pipeline_id"], 1)
        self.assertEqual(row["ai_run_id"], 2)

        self.assertEqual(sp.run_scheduled(True), 0)
        self.assertEqual(self.risk.call_count, 1)


    def test_risk_skipped_on_ai_failure(self):

        self.ai.side_effect = RuntimeError(
            "Synthetic AI failure"
        )

        with self.assertRaises(RuntimeError):

            sp.run_scheduled(True)

        self.risk.assert_not_called()


    def test_risk_source_mismatch(self):

        self.risk.side_effect = None

        self.risk.return_value = {
            "risk_run_id": 3,
            "pipeline_id": 999,
            "ai_run_id": 2,
            "mode": "MARKET"
        }

        with self.assertRaisesRegex(
            RuntimeError,
            "Risk source mismatch"
        ):

            sp.run_scheduled(True)


    def test_risk_order_permission_violation(self):

        self.risk.side_effect = None

        self.risk.return_value = {
            "risk_run_id": 3,
            "pipeline_id": 1,
            "ai_run_id": 2,
            "mode": "MARKET",
            "buy_count": 1,
            "approved_count": 1,
            "rejected_count": 0,
            "order_allowed": True,
            "items": [
                {
                    "status": "APPROVED",
                    "order_allowed": True
                }
            ]
        }

        with self.assertRaisesRegex(
            RuntimeError,
            "Order permission violation"
        ):

            sp.run_scheduled(True)


    def test_all_risk_items_rejected(self):

        self.risk.side_effect = None

        self.risk.return_value = {
            "risk_run_id": 3,
            "pipeline_id": 1,
            "ai_run_id": 2,
            "mode": "MARKET",
            "buy_count": 1,
            "approved_count": 0,
            "rejected_count": 1,
            "total_investment": 0,
            "remaining_cash": 500000,
            "total_estimated_risk": 0,
            "order_allowed": False,
            "items": [
                {
                    "status": "REJECTED",
                    "order_allowed": False
                }
            ]
        }

        self.assertEqual(
            sp.run_scheduled(True), 0
        )

        with database.connect_db() as conn:

            row = conn.execute(
                "SELECT * FROM scheduled_runs"
            ).fetchone()

        self.assertEqual(row["status"], "SUCCESS")
        self.assertEqual(row["risk_run_id"], 3)


if __name__ == "__main__":
    unittest.main()
