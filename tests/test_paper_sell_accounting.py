import unittest

from paper_sell_accounting import (
    calculate_sell_accounting,
    SellAccountingError
)


class SellAccountingTests(unittest.TestCase):

    def test_full_profit(self):

        result = calculate_sell_accounting(
            100, 25000000, 100, 255000
        )

        self.assertEqual(
            result["realized_pnl"], 500000
        )

        self.assertEqual(
            result["remaining_quantity"], 0
        )

        self.assertEqual(
            result["remaining_cost"], 0
        )


    def test_full_loss(self):

        result = calculate_sell_accounting(
            100, 25000000, 100, 245000
        )

        self.assertEqual(
            result["realized_pnl"], -500000
        )


    def test_break_even(self):

        result = calculate_sell_accounting(
            100, 25000000, 100, 250000
        )

        self.assertEqual(
            result["realized_pnl"], 0
        )


    def test_partial_sell(self):

        result = calculate_sell_accounting(
            200, 50000000, 100, 255000
        )

        self.assertEqual(
            result["allocated_cost"], 25000000
        )

        self.assertEqual(
            result["remaining_cost"], 25000000
        )

        self.assertEqual(
            result["remaining_quantity"], 100
        )


    def test_fee(self):

        result = calculate_sell_accounting(
            100, 25000000, 100, 255000,
            fee=10000
        )

        self.assertEqual(
            result["cash_delta"], 25490000
        )

        self.assertEqual(
            result["realized_pnl"], 490000
        )


    def test_rounding_conservation(self):

        first = calculate_sell_accounting(
            300, 44910001, 100, 150000
        )

        second = calculate_sell_accounting(
            first["remaining_quantity"],
            first["remaining_cost"],
            100,
            150000
        )

        third = calculate_sell_accounting(
            second["remaining_quantity"],
            second["remaining_cost"],
            100,
            150000
        )

        total = sum(
            result["allocated_cost"]
            for result in (
                first, second, third
            )
        )

        self.assertEqual(total, 44910001)

        self.assertEqual(
            third["remaining_cost"], 0
        )


    def test_oversell(self):

        with self.assertRaises(SellAccountingError):

            calculate_sell_accounting(
                100, 25000000, 200, 255000
            )


    def test_zero_position(self):

        with self.assertRaises(SellAccountingError):

            calculate_sell_accounting(
                0, 0, 100, 255000
            )


    def test_zero_sell_quantity(self):

        with self.assertRaises(SellAccountingError):

            calculate_sell_accounting(
                100, 25000000, 0, 255000
            )


    def test_invalid_price(self):

        with self.assertRaises(SellAccountingError):

            calculate_sell_accounting(
                100, 25000000, 100, -1
            )


    def test_invalid_fee(self):

        with self.assertRaises(SellAccountingError):

            calculate_sell_accounting(
                100, 25000000, 100, 255000,
                fee=-1
            )


    def test_fee_exceeds_proceeds(self):

        with self.assertRaises(SellAccountingError):

            calculate_sell_accounting(
                100, 25000000, 100, 255000,
                fee=30000000
            )


    def test_invalid_numeric_types(self):

        for value in (True, 100.0, "100", None):

            with self.subTest(value=value):

                with self.assertRaises(
                    SellAccountingError
                ):

                    calculate_sell_accounting(
                        100, 25000000,
                        value, 255000
                    )


    def test_integer_overflow(self):

        with self.assertRaises(SellAccountingError):

            calculate_sell_accounting(
                100, 25000000, 100,
                9223372036854775807
            )


if __name__ == "__main__":

    unittest.main()
