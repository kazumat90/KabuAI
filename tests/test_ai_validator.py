import copy
import unittest

from ai_analyzer import (
    validate_decisions,
    AIAnalysisError
)


class AIValidatorTests(unittest.TestCase):

    def setUp(self):

        self.candidates = [
            {
                "symbol": symbol,
                "name": symbol,
                "price": 1000,
                "cost": 100000,
                "total_score": 70,
                "evidence": {
                    "TOTAL_SCORE": "総合スコア70",
                    "INTRADAY_MACD_RISING": "MACD上昇"
                }
            }
            for symbol in ("7203", "5803", "9432")
        ]

        self.output = {
            "decisions": [
                {
                    "symbol": stock["symbol"],
                    "decision": "WAIT",
                    "confidence": 70,
                    "evidence": ["TOTAL_SCORE"]
                }
                for stock in self.candidates
            ]
        }

    def validate(self):

        return validate_decisions(
            self.output,
            self.candidates
        )

    def test_valid(self):

        self.assertEqual(
            len(self.validate()), 3
        )

    def test_missing_symbol(self):

        self.output["decisions"].pop()

        with self.assertRaises(AIAnalysisError):
            self.validate()

    def test_duplicate_symbol(self):

        self.output["decisions"][1]["symbol"] = "7203"

        with self.assertRaises(AIAnalysisError):
            self.validate()

    def test_unknown_symbol(self):

        self.output["decisions"][0]["symbol"] = "9999"

        with self.assertRaises(AIAnalysisError):
            self.validate()

    def test_unknown_evidence(self):

        self.output["decisions"][0]["evidence"] = [
            "FAKE_EVIDENCE"
        ]

        with self.assertRaises(AIAnalysisError):
            self.validate()

    def test_duplicate_evidence(self):

        self.output["decisions"][0]["evidence"] = [
            "TOTAL_SCORE",
            "TOTAL_SCORE"
        ]

        with self.assertRaises(AIAnalysisError):
            self.validate()

    def test_invalid_confidence(self):

        self.output["decisions"][0]["confidence"] = 101

        with self.assertRaises(AIAnalysisError):
            self.validate()

    def test_boolean_confidence(self):

        self.output["decisions"][0]["confidence"] = True

        with self.assertRaises(AIAnalysisError):
            self.validate()

    def test_too_many_buy(self):

        for row in self.output["decisions"]:

            row["decision"] = "BUY"

        with self.assertRaises(AIAnalysisError):
            self.validate()

    def test_invalid_decision(self):

        self.output["decisions"][0]["decision"] = "SELL"

        with self.assertRaises(AIAnalysisError):
            self.validate()

    def test_zero_buy(self):

        result = self.validate()

        self.assertTrue(
            all(
                row["decision"] != "BUY"
                for row in result
            )
        )

    def test_cross_symbol_evidence(self):

        self.candidates[0]["evidence"].pop(
            "INTRADAY_MACD_RISING"
        )

        self.output["decisions"][0]["evidence"] = [
            "INTRADAY_MACD_RISING"
        ]

        with self.assertRaises(AIAnalysisError):
            self.validate()


if __name__ == "__main__":

    unittest.main()
