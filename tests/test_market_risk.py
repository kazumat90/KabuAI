import unittest

import pandas as pd

from market_risk import evaluate_market_trade


class MarketRiskTests(unittest.TestCase):

    def setUp(self):

        self.current = pd.Timestamp(
            "2026-12-30 09:40:00",
            tz="Asia/Tokyo"
        )

        self.timestamp = (
            self.current
            - pd.Timedelta(seconds=5)
        ).isoformat()

        self.ai_finished = (
            self.current
            - pd.Timedelta(seconds=10)
        ).isoformat()

        self.stock = {
            "symbol": "5803",
            "name": "TEST",
            "current_price": 2528,
            "minimum_cost": 252800,
            "intraday": {
                "atr": 8.72563,
                "candle_time":
                    "2026-12-30T09:30:00+09:00"
            }
        }

        self.decision = {
            "symbol": "5803",
            "decision": "BUY",
            "confidence": 72
        }

        self.info = {
            "Symbol": "5803",
            "Exchange": 1,
            "PriceRangeGroup": "10003",
            "UpperLimit": 3022,
            "LowerLimit": 2022,
            "TradingUnit": 100
        }

        self.board = {
            "Symbol": "5803",
            "Exchange": 1,
            "CurrentPrice": 2529,
            "SecurityType": 1,
            "CurrentPriceStatus": 1,
            "BidSign": "0101",
            "AskSign": "0101",
            "CurrentPriceTime": self.timestamp,
            "TradingVolume": 1000000,
            "Buy1": {
                "Price": 2528,
                "Qty": 1000, "Sign": "0101",
                "Time": self.timestamp
            },
            "Sell1": {
                "Price": 2530,
                "Qty": 1000, "Sign": "0101",
                "Time": self.timestamp
            }
        }

    def evaluate(self):

        result = evaluate_market_trade(
            stock=self.stock,
            decision=self.decision,
            info=self.info,
            board=self.board,
            ai_finished_at=self.ai_finished,
            current=self.current,
            equity=500000,
            available_cash=500000
        )

        self.assertFalse(result["order_allowed"])

        return result

    def test_approved(self):

        result = self.evaluate()

        self.assertEqual(
            result["status"], "APPROVED"
        )

        self.assertEqual(result["entry_price"], 2530)
        self.assertEqual(result["quantity"], 100)
        self.assertEqual(result["investment"], 253000)

    def test_stale_price(self):

        self.board["CurrentPriceTime"] = (
            "2026-12-30T09:35:00+09:00"
        )

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_stale_ask(self):

        self.board["Sell1"]["Time"] = (
            "2026-12-30T09:35:00+09:00"
        )

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_future_timestamp(self):

        self.board["CurrentPriceTime"] = (
            "2026-12-30T09:41:00+09:00"
        )

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_wide_spread(self):

        self.board["Buy1"]["Price"] = 2500

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_price_change(self):

        self.board["Buy1"]["Price"] = 2599
        self.board["Sell1"]["Price"] = 2600
        self.board["CurrentPrice"] = 2600

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_crossed_quotes(self):

        self.board["Buy1"]["Price"] = 2531

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_insufficient_quantity(self):

        self.board["Sell1"]["Qty"] = 50

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_zero_volume(self):

        self.board["TradingVolume"] = 0

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_stale_ai(self):

        self.ai_finished = (
            "2026-12-30T09:30:00+09:00"
        )

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_stale_technical(self):

        self.stock["intraday"]["candle_time"] = (
            "2026-12-30T09:20:00+09:00"
        )

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_closed_market(self):

        self.current = pd.Timestamp(
            "2027-01-01 09:40:00",
            tz="Asia/Tokyo"
        )

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_invalid_unit(self):

        self.info["TradingUnit"] = 0

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )

    def test_missing_quote(self):

        self.board["Sell1"] = None

        self.assertEqual(
            self.evaluate()["status"], "REJECTED"
        )


if __name__ == "__main__":
    unittest.main()

