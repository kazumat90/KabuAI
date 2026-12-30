import unittest

from unittest.mock import patch

from ai_analyzer import (
    run_ai_analysis,
    AIAnalysisError
)


class AISourceTests(unittest.TestCase):

    @patch("ai_analyzer.request_analysis")
    @patch("ai_analyzer.get_latest_pipeline")
    def test_pipeline_mismatch(self, latest, request):

        latest.return_value = {
            "id": 8,
            "status": "SUCCESS"
        }

        with self.assertRaises(AIAnalysisError):

            run_ai_analysis(
                expected_pipeline_id=9
            )

        request.assert_not_called()

    @patch("ai_analyzer.request_analysis")
    @patch("ai_analyzer.get_latest_pipeline")
    def test_review_rejected(self, latest, request):

        latest.return_value = {
            "id": 8,
            "status": "SUCCESS",
            "result": {
                "execution_mode": "REVIEW"
            }
        }

        with self.assertRaises(AIAnalysisError):

            run_ai_analysis(
                expected_pipeline_id=8
            )

        request.assert_not_called()

    @patch("ai_analyzer.request_analysis")
    @patch("ai_analyzer.get_latest_pipeline")
    def test_failed_pipeline(self, latest, request):

        latest.return_value = {
            "id": 8,
            "status": "FAILED"
        }

        with self.assertRaises(AIAnalysisError):

            run_ai_analysis(
                expected_pipeline_id=8
            )

        request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
