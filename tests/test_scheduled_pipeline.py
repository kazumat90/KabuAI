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


if __name__ == "__main__":
    unittest.main()

