import unittest

from ai_evidence import build_evidence


class EvidenceTests(unittest.TestCase):

    def test_positive(self):

        stock = {
            "total_score": 80,
            "daily": {
                "rsi": 60,
                "bullish_alignment": True
            },
            "intraday": {
                "macd_histogram": 2,
                "previous_macd_histogram": 1,
                "volume_ratio": 2,
                "return_5": 1.5
            }
        }

        evidence = build_evidence(stock)

        self.assertIn(
            "DAILY_RSI_POSITIVE", evidence
        )

        self.assertIn(
            "DAILY_BULLISH", evidence
        )

        self.assertIn(
            "INTRADAY_MACD_RISING", evidence
        )

        self.assertIn(
            "INTRADAY_VOLUME_HIGH", evidence
        )

        self.assertIn(
            "INTRADAY_MOMENTUM_UP", evidence
        )

        self.assertNotIn(
            "DAILY_RSI_HIGH", evidence
        )

    def test_negative(self):

        stock = {
            "total_score": 55,
            "daily": {
                "rsi": 75
            },
            "intraday": {
                "macd_histogram": -2,
                "previous_macd_histogram": -1,
                "volume_ratio": 0.2,
                "return_5": -1.5
            }
        }

        evidence = build_evidence(stock)

        self.assertIn(
            "DAILY_RSI_HIGH", evidence
        )

        self.assertIn(
            "INTRADAY_MACD_NEGATIVE", evidence
        )

        self.assertIn(
            "INTRADAY_MACD_FALLING", evidence
        )

        self.assertIn(
            "INTRADAY_VOLUME_LOW", evidence
        )

        self.assertIn(
            "INTRADAY_MOMENTUM_DOWN", evidence
        )

    def test_missing_values(self):

        stock = {
            "total_score": 60,
            "daily": {
                "rsi": None
            },
            "intraday": {
                "volume_ratio": float("nan")
            }
        }

        evidence = build_evidence(stock)

        self.assertEqual(
            set(evidence),
            {"TOTAL_SCORE"}
        )


if __name__ == "__main__":

    unittest.main()
