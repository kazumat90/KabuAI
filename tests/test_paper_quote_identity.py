import unittest

from paper_quote_identity import (
    make_quote_key,
    validate_quote_identity
)

from paper_order_manager import PaperOrderError


class QuoteIdentityTests(unittest.TestCase):

    def setUp(self):

        self.board = {
            "Symbol": "5803",
            "Exchange": 1,
            "Sell1": {
                "Price": 1500,
                "Qty": 200,
                "Time": "2026-12-30T10:00:00+09:00"
            },
            "Buy1": {
                "Price": 1499,
                "Qty": 200,
                "Time": "2026-12-30T10:00:00+09:00"
            }
        }

        self.order = {
            "symbol": "5803",
            "exchange": 1,
            "created_at": "2026-12-30T09:30:00+09:00",
            "updated_at": "2026-12-30T09:59:55+09:00"
        }


    def test_same_board(self):

        self.assertEqual(
            make_quote_key(self.board, "BUY"),
            make_quote_key(self.board, "BUY")
        )


    def test_buy_quantity_change(self):

        old = make_quote_key(self.board, "BUY")

        self.board["Sell1"]["Qty"] = 500

        self.assertEqual(
            old,
            make_quote_key(self.board, "BUY")
        )


    def test_buy_price_change(self):

        old = make_quote_key(self.board, "BUY")

        self.board["Sell1"]["Price"] = 1501

        self.assertEqual(
            old,
            make_quote_key(self.board, "BUY")
        )


    def test_sell_quantity_change(self):

        old = make_quote_key(self.board, "SELL")

        self.board["Buy1"]["Qty"] = 500

        self.assertEqual(
            old,
            make_quote_key(self.board, "SELL")
        )


    def test_sell_price_change(self):

        old = make_quote_key(self.board, "SELL")

        self.board["Buy1"]["Price"] = 1498

        self.assertEqual(
            old,
            make_quote_key(self.board, "SELL")
        )


    def test_new_quote_time(self):

        old = make_quote_key(self.board, "BUY")

        self.board["Sell1"]["Time"] = (
            "2026-12-30T10:00:01+09:00"
        )

        self.assertNotEqual(
            old,
            make_quote_key(self.board, "BUY")
        )


    def test_different_symbol(self):

        old = make_quote_key(self.board, "BUY")

        self.board["Symbol"] = "7203"

        self.assertNotEqual(
            old,
            make_quote_key(self.board, "BUY")
        )


    def test_different_exchange(self):

        old = make_quote_key(self.board, "BUY")

        self.board["Exchange"] = 3

        self.assertNotEqual(
            old,
            make_quote_key(self.board, "BUY")
        )


    def test_different_side(self):

        self.assertNotEqual(
            make_quote_key(self.board, "BUY"),
            make_quote_key(self.board, "SELL")
        )


    def test_timezone_normalization(self):

        old = make_quote_key(self.board, "BUY")

        self.board["Sell1"]["Time"] = (
            "2026-12-30T01:00:00+00:00"
        )

        self.assertEqual(
            old,
            make_quote_key(self.board, "BUY")
        )


    def test_valid_identity(self):

        key = make_quote_key(self.board, "BUY")

        self.assertEqual(
            validate_quote_identity(
                self.board,
                "BUY",
                key,
                self.order
            ),
            key
        )


    def test_forged_key(self):

        with self.assertRaises(PaperOrderError):

            validate_quote_identity(
                self.board,
                "BUY",
                "PAPER_BOARD:" + "0" * 64,
                self.order
            )


    def test_quote_before_order(self):

        self.order["updated_at"] = (
            "2026-12-30T10:00:05+09:00"
        )

        key = make_quote_key(self.board, "BUY")

        with self.assertRaises(PaperOrderError):

            validate_quote_identity(
                self.board,
                "BUY",
                key,
                self.order
            )


    def test_previous_day_order(self):

        self.order["created_at"] = (
            "2026-12-29T09:30:00+09:00"
        )

        key = make_quote_key(self.board, "BUY")

        with self.assertRaises(PaperOrderError):

            validate_quote_identity(
                self.board,
                "BUY",
                key,
                self.order
            )


if __name__ == "__main__":

    unittest.main()
