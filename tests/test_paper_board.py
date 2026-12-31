import unittest

from paper_board_matcher import match_order
from paper_position_valuation import value_position


class PaperBoardTests(unittest.TestCase):

    def board(self, ask=1495, qty=200, bid=1494):

        return {
            "Symbol": "5803",
            "Sell1": {
                "Price": ask,
                "Qty": qty,
                "Sign": "0101"
            },
            "Buy1": {
                "Price": bid,
                "Qty": qty,
                "Sign": "0101"
            }
        }

    def match(self, **overrides):

        args = {
            "side": "BUY",
            "order_type": "LIMIT",
            "remaining_quantity": 300,
            "trading_unit": 100,
            "board": self.board(),
            "limit_price": 1500,
            "stop_price": 1480
        }

        args.update(overrides)

        return match_order(**args)

    def test_buy_partial(self):

        result = self.match()

        self.assertTrue(result["matched"])
        self.assertEqual(result["fill_quantity"], 200)
        self.assertEqual(result["fill_price"], 1495)
        self.assertEqual(result["remaining_quantity"], 100)
        self.assertEqual(result["gross_amount"], 299000)

    def test_buy_full(self):

        result = self.match(
            remaining_quantity=100
        )

        self.assertEqual(result["fill_quantity"], 100)
        self.assertEqual(result["remaining_quantity"], 0)

    def test_buy_limit_not_reached(self):

        result = self.match(
            board=self.board(ask=1501)
        )

        self.assertFalse(result["matched"])
        self.assertEqual(
            result["reason"],
            "LIMIT_NOT_REACHED"
        )

    def test_buy_limit_equal(self):

        result = self.match(
            board=self.board(ask=1500)
        )

        self.assertTrue(result["matched"])

    def test_buy_stop_breached(self):

        result = self.match(
            board=self.board(ask=1479)
        )

        self.assertFalse(result["matched"])
        self.assertEqual(
            result["reason"],
            "STOP_BREACHED"
        )

    def test_insufficient_liquidity(self):

        result = self.match(
            board=self.board(qty=50)
        )

        self.assertFalse(result["matched"])

    def test_quantity_rounded(self):

        result = self.match(
            board=self.board(qty=250)
        )

        self.assertEqual(result["fill_quantity"], 200)

    def test_missing_quote(self):

        result = self.match(board={})

        self.assertFalse(result["matched"])

    def test_special_quote(self):

        board = self.board()

        board["Sell1"]["Sign"] = "0102"

        result = self.match(board=board)

        self.assertFalse(result["matched"])

    def test_sell_market(self):

        result = self.match(
            side="SELL",
            order_type="MARKET",
            limit_price=None,
            stop_price=None
        )

        self.assertTrue(result["matched"])
        self.assertEqual(result["fill_price"], 1494)
        self.assertEqual(result["fill_quantity"], 200)

    def test_sell_limit(self):

        result = self.match(
            side="SELL",
            limit_price=1490,
            stop_price=None
        )

        self.assertTrue(result["matched"])

    def test_sell_limit_not_reached(self):

        result = self.match(
            side="SELL",
            limit_price=1500,
            stop_price=None
        )

        self.assertFalse(result["matched"])

    def test_invalid_order_quantity(self):

        with self.assertRaises(ValueError):

            self.match(remaining_quantity=150)

    def test_no_real_order(self):

        self.assertFalse(
            self.match()["order_allowed"]
        )

    def position(self):

        return {
            "symbol": "5803",
            "symbol_name": "Test",
            "quantity": 100,
            "acquisition_cost": 150000
        }

    def test_valuation_profit(self):

        result = value_position(
            self.position(),
            self.board(bid=1545)
        )

        self.assertEqual(result["market_value"], 154500)
        self.assertEqual(result["unrealized_pnl"], 4500)
        self.assertEqual(result["unrealized_pnl_rate"], 3)

    def test_valuation_loss(self):

        result = value_position(
            self.position(),
            self.board(bid=1470)
        )

        self.assertEqual(result["unrealized_pnl"], -3000)
        self.assertEqual(result["unrealized_pnl_rate"], -2)

    def test_valuation_missing_quote(self):

        result = value_position(
            self.position(),
            {"Symbol": "5803"}
        )

        self.assertFalse(result["valuation_ready"])
        self.assertIsNone(result["market_value"])

    def test_valuation_symbol_mismatch(self):

        with self.assertRaises(ValueError):

            value_position(
                self.position(),
                {"Symbol": "7203"}
            )


if __name__ == "__main__":
    unittest.main()
