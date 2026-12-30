import time
import threading
import unittest

from unittest.mock import patch

from ai_manager import AIManager, AIManagerError


class AIManagerTests(unittest.TestCase):

    def wait_until_done(self, manager):

        deadline = time.monotonic() + 5

        while manager.status()["worker"]["running"]:

            if time.monotonic() > deadline:
                self.fail("Worker timeout")

            time.sleep(0.01)

        return manager.status()["worker"]

    @patch("ai_manager.get_latest_ai_run", return_value=None)
    def test_success(self, latest):

        with patch(
            "ai_manager.run_ai_analysis",
            return_value={"ai_run_id": 1}
        ):

            manager = AIManager()
            manager.start()

            state = self.wait_until_done(manager)

            self.assertEqual(state["ai_run_id"], 1)
            self.assertIsNone(state["error"])

    @patch("ai_manager.get_latest_ai_run", return_value=None)
    def test_duplicate(self, latest):

        gate = threading.Event()

        def fake_analysis():

            if not gate.wait(3):
                raise RuntimeError("Test timeout")

            return {"ai_run_id": 2}

        with patch(
            "ai_manager.run_ai_analysis",
            side_effect=fake_analysis
        ):

            manager = AIManager()
            manager.start()

            try:

                with self.assertRaises(AIManagerError):
                    manager.start()

            finally:

                gate.set()
                self.wait_until_done(manager)

    @patch("ai_manager.get_latest_ai_run", return_value=None)
    def test_failure(self, latest):

        with patch(
            "ai_manager.run_ai_analysis",
            side_effect=RuntimeError("Synthetic failure")
        ):

            manager = AIManager()
            manager.start()

            state = self.wait_until_done(manager)

            self.assertFalse(state["running"])
            self.assertIsNone(state["ai_run_id"])
            self.assertEqual(
                state["error"],
                "Synthetic failure"
            )


if __name__ == "__main__":
    unittest.main()
