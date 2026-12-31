import unittest

from paper_exposure_risk import (
    calculate_position_risk,
    calculate_pending_risk,
    ExposureRiskError
)

from paper_portfolio_risk import (
    calculate_portfolio_risk
)


class PaperExposureRiskTests(unittest.TestCase):

    def position(self, **overrides):

        result = {
            "symbol": "5803",
            "quantity": 100,
            "acquisition_cost": 15000000,
            "current_price": 153000,
            "stop_price": 148000
        }

        result.update(overrides)

        return result

    def pending(self, **overrides):

        result = {
            "order_id": 1,
            "symbol": "7203",
            "remaining_quantity": 100,
            "limit_price": 100000,
            "stop_price": 99000
        }

        result.update(overrides)

        return result

    def evaluate(self, **overrides):

        settings = {
            "cash_balance": 50000000,
            "reserved_cash": 0,
            "daily_realized_loss": 0,
            "positions": [],
            "pending_orders": []
        }

        settings.update(overrides)

        return calculate_portfolio_risk(
            **settings
        )

    def position_risk(self, **overrides):

        position = self.position(**overrides)

        position.pop("symbol")

        return calculate_position_risk(
            **position
        )

    def test_position_profit(self):

        result = self.position_risk()

        self.assertEqual(
            result["market_value"], 15300000
        )

        self.assertEqual(
            result["unrealized_pnl"], 300000
        )

        self.assertEqual(
            result["position_risk"], 500000
        )

    def test_position_loss(self):

        result = self.position_risk(
            current_price=149000
        )

        self.assertEqual(
            result["unrealized_pnl"], -100000
        )

        self.assertEqual(
            result["position_risk"], 200000
        )

    def test_position_stop_breached(self):

        result = self.position_risk(
            current_price=147000
        )

        self.assertTrue(result["stop_breached"])

    def test_position_stop_equal(self):

        result = self.position_risk(
            current_price=148000
        )

        self.assertTrue(result["stop_breached"])

    def test_position_invalid_quantity(self):

        with self.assertRaises(ExposureRiskError):

            self.position_risk(quantity=0)

    def test_position_invalid_price(self):

        with self.assertRaises(ExposureRiskError):

            self.position_risk(current_price=0)

    def test_position_boolean_rejected(self):

        with self.assertRaises(ExposureRiskError):

            self.position_risk(quantity=True)

    def test_pending_risk(self):

        result = calculate_pending_risk(
            100, 100000, 99000
        )

        self.assertEqual(
            result["reserved_cash"], 10000000
        )

        self.assertEqual(
            result["pending_risk"], 100000
        )

    def test_pending_invalid_stop(self):

        with self.assertRaises(ExposureRiskError):

            calculate_pending_risk(
                100, 100000, 100000
            )

    def test_pending_invalid_quantity(self):

        with self.assertRaises(ExposureRiskError):

            calculate_pending_risk(
                -100, 100000, 99000
            )

    def test_empty_portfolio(self):

        result = self.evaluate()

        self.assertEqual(
            result["market_equity"], 50000000
        )

        self.assertEqual(
            result["daily_risk_limit"], 1000000
        )

        self.assertTrue(
            result["new_buy_risk_eligible"]
        )

        self.assertFalse(result["order_allowed"])

    def test_portfolio_unrealized_profit(self):

        result = self.evaluate(
            cash_balance=35000000,
            positions=[self.position()]
        )

        self.assertEqual(
            result["market_equity"], 50300000
        )

        self.assertEqual(
            result["risk_equity"], 50000000
        )

        self.assertEqual(
            result["remaining_daily_risk"], 500000
        )

    def test_portfolio_unrealized_loss(self):

        result = self.evaluate(
            cash_balance=35000000,
            positions=[
                self.position(
                    current_price=149000
                )
            ]
        )

        self.assertEqual(
            result["risk_equity"], 49900000
        )

        self.assertEqual(
            result["daily_risk_limit"], 998000
        )

    def test_portfolio_pending_order(self):

        result = self.evaluate(
            reserved_cash=10000000,
            pending_orders=[self.pending()]
        )

        self.assertEqual(
            result["available_cash"], 40000000
        )

        self.assertEqual(
            result["pending_order_risk"], 100000
        )

    def test_portfolio_combined_risk(self):

        result = self.evaluate(
            cash_balance=35000000,
            reserved_cash=10000000,
            daily_realized_loss=200000,
            positions=[self.position()],
            pending_orders=[self.pending()]
        )

        self.assertEqual(
            result["daily_risk_used"], 800000
        )

        self.assertEqual(
            result["remaining_daily_risk"], 200000
        )

        self.assertEqual(
            result["occupied_symbol_count"], 2
        )

    def test_portfolio_daily_limit(self):

        result = self.evaluate(
            daily_realized_loss=1000000
        )

        self.assertFalse(
            result["new_buy_risk_eligible"]
        )

        self.assertEqual(
            result["remaining_daily_risk"], 0
        )

    def test_portfolio_stop_blocks_buy(self):

        result = self.evaluate(
            cash_balance=35000000,
            positions=[
                self.position(
                    current_price=147000
                )
            ]
        )

        self.assertFalse(
            result["new_buy_risk_eligible"]
        )

        self.assertIn(
            "Stop price breached",
            result["blocking_reasons"]
        )

    def test_portfolio_reservation_mismatch(self):

        with self.assertRaises(ExposureRiskError):

            self.evaluate(
                reserved_cash=1
            )

    def test_portfolio_duplicate_position(self):

        with self.assertRaises(ExposureRiskError):

            self.evaluate(
                positions=[
                    self.position(),
                    self.position()
                ]
            )

    def test_portfolio_duplicate_pending_order(self):

        with self.assertRaises(ExposureRiskError):

            self.evaluate(
                reserved_cash=20000000,
                pending_orders=[
                    self.pending(),
                    self.pending()
                ]
            )


if __name__ == "__main__":

    unittest.main()
