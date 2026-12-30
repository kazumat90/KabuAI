import unittest

from risk_manager import evaluate_trade


class RiskManagerTests(unittest.TestCase):

    def setUp(self):

        self.stock = {
            "symbol": "5803",
            "name": "Test",
            "current_price": 2528,
            "minimum_cost": 252800,
            "intraday": {
                "atr": 12
            }
        }

        self.decision = {
            "symbol": "5803",
            "decision": "BUY",
            "confidence": 72
        }

    def evaluate(self, **kwargs):

        account = {
            "equity": 500000,
            "available_cash": 500000
        }

        account.update(kwargs)

        return evaluate_trade(
            self.stock,
            self.decision,
            **account
        )

    def test_approved(self):

        result = self.evaluate()

        self.assertEqual(
            result["status"], "APPROVED"
        )

        self.assertEqual(result["quantity"], 100)
        self.assertEqual(result["investment"], 252800)
        self.assertEqual(result["estimated_loss"], 2400)
        self.assertEqual(result["estimated_profit"], 4800)
        self.assertEqual(result["stop_price"], 2504)
        self.assertEqual(result["target_price"], 2576)
        self.assertFalse(result["order_allowed"])

    def test_insufficient_cash(self):

        result = self.evaluate(
            available_cash=100000
        )

        self.assertEqual(
            result["status"], "REJECTED"
        )

    def test_low_confidence(self):

        self.decision["confidence"] = 59

        self.assertEqual(
            self.evaluate()["status"],
            "REJECTED"
        )

    def test_wait(self):

        self.decision["decision"] = "WAIT"

        self.assertEqual(
            self.evaluate()["status"],
            "REJECTED"
        )

    def test_invalid_atr(self):

        self.stock["intraday"]["atr"] = None

        self.assertEqual(
            self.evaluate()["status"],
            "REJECTED"
        )

    def test_excessive_volatility(self):

        self.stock["intraday"]["atr"] = 100

        self.assertEqual(
            self.evaluate()["status"],
            "REJECTED"
        )

    def test_daily_risk_limit(self):

        result = self.evaluate(
            daily_risk_used=10000
        )

        self.assertEqual(
            result["status"], "REJECTED"
        )

    def test_position_limit(self):

        result = self.evaluate(
            position_count=2
        )

        self.assertEqual(
            result["status"], "REJECTED"
        )

    def test_exposure_limit(self):

        result = self.evaluate(
            current_exposure=350000
        )

        self.assertEqual(
            result["status"], "REJECTED"
        )

    def test_symbol_mismatch(self):

        self.decision["symbol"] = "7203"

        self.assertEqual(
            self.evaluate()["status"],
            "REJECTED"
        )

    def test_invalid_price(self):

        self.stock["current_price"] = float("nan")

        self.assertEqual(
            self.evaluate()["status"],
            "REJECTED"
        )

    def test_invalid_trading_unit(self):

        self.stock["minimum_cost"] = 252801

        self.assertEqual(
            self.evaluate()["status"],
            "REJECTED"
        )


if __name__ == "__main__":

    unittest.main()
