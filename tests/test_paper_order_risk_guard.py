import unittest

from paper_order_risk_guard import (
    evaluate_order_batch,
    OrderRiskError
)


class PaperOrderRiskGuardTests(unittest.TestCase):

    def order(self, **overrides):

        result = {
            "symbol": "5803",
            "quantity": 100,
            "entry_price": 250000,
            "stop_price": 247000
        }

        result.update(overrides)

        return result

    def evaluate(self, **overrides):

        settings = {
            "equity": 50000000,
            "available_cash": 50000000,
            "current_exposure": 0,
            "daily_risk_used": 0,
            "occupied_symbols": [],
            "orders": [self.order()]
        }

        settings.update(overrides)

        return evaluate_order_batch(
            **settings
        )

    def test_valid_order(self):

        result = self.evaluate()

        self.assertTrue(result["eligible"])

        self.assertEqual(
            result["total_investment"],
            25000000
        )

        self.assertEqual(
            result["total_estimated_risk"],
            300000
        )

        self.assertFalse(
            result["order_allowed"]
        )

    def test_insufficient_cash(self):

        result = self.evaluate(
            available_cash=20000000
        )

        self.assertFalse(result["eligible"])

        self.assertIn(
            "Insufficient available cash",
            result["reasons"]
        )

    def test_position_ratio_exceeded(self):

        result = self.evaluate(
            orders=[
                self.order(
                    entry_price=310000,
                    stop_price=307000
                )
            ]
        )

        self.assertFalse(result["eligible"])

        self.assertIn(
            "5803: Position ratio exceeded",
            result["reasons"]
        )

    def test_trade_risk_exceeded(self):

        result = self.evaluate(
            orders=[
                self.order(
                    stop_price=244000
                )
            ]
        )

        self.assertFalse(result["eligible"])

        self.assertIn(
            "5803: Trade risk exceeded",
            result["reasons"]
        )

    def test_daily_risk_exceeded(self):

        result = self.evaluate(
            daily_risk_used=800000
        )

        self.assertFalse(result["eligible"])

        self.assertIn(
            "Daily risk limit exceeded",
            result["reasons"]
        )

    def test_daily_risk_boundary(self):

        result = self.evaluate(
            daily_risk_used=700000
        )

        self.assertTrue(result["eligible"])

        self.assertEqual(
            result["projected_daily_risk"],
            1000000
        )

    def test_trade_risk_boundary(self):

        result = self.evaluate(
            orders=[
                self.order(
                    stop_price=245000
                )
            ]
        )

        self.assertTrue(result["eligible"])

    def test_position_ratio_boundary(self):

        result = self.evaluate(
            orders=[
                self.order(
                    entry_price=300000,
                    stop_price=297000
                )
            ]
        )

        self.assertTrue(result["eligible"])

    def test_total_exposure_exceeded(self):

        result = self.evaluate(
            current_exposure=16000000,
            available_cash=34000000,
            occupied_symbols=["7203"]
        )

        self.assertFalse(result["eligible"])

        self.assertIn(
            "Total exposure exceeded",
            result["reasons"]
        )

    def test_position_count_exceeded(self):

        result = self.evaluate(
            occupied_symbols=["7203", "9984"]
        )

        self.assertFalse(result["eligible"])

        self.assertIn(
            "Position count exceeded",
            result["reasons"]
        )

    def test_existing_symbol_rejected(self):

        result = self.evaluate(
            occupied_symbols=["5803"]
        )

        self.assertFalse(result["eligible"])

        self.assertIn(
            "5803: Duplicate exposure",
            result["reasons"]
        )

    def test_duplicate_batch_symbol(self):

        result = self.evaluate(
            orders=[
                self.order(),
                self.order()
            ]
        )

        self.assertFalse(result["eligible"])

        self.assertIn(
            "5803: Duplicate exposure",
            result["reasons"]
        )

    def test_valid_two_orders(self):

        result = self.evaluate(
            orders=[
                self.order(),
                self.order(
                    symbol="7203",
                    entry_price=150000,
                    stop_price=148000
                )
            ]
        )

        self.assertTrue(result["eligible"])

        self.assertEqual(
            result["total_investment"],
            40000000
        )

        self.assertEqual(
            result["remaining_cash"],
            10000000
        )

        self.assertEqual(
            result["projected_position_count"],
            2
        )

    def test_invalid_stop(self):

        with self.assertRaises(OrderRiskError):

            self.evaluate(
                orders=[
                    self.order(
                        stop_price=250000
                    )
                ]
            )

    def test_invalid_quantity(self):

        with self.assertRaises(OrderRiskError):

            self.evaluate(
                orders=[
                    self.order(quantity=True)
                ]
            )

    def test_invalid_equity(self):

        with self.assertRaises(OrderRiskError):

            self.evaluate(equity=0)


if __name__ == "__main__":

    unittest.main()
