import unittest

from paper_exit_positions import replay_exit_prices


def buy(quantity=100, stop=248000, target=254000):

    return {
        "side": "BUY",
        "quantity": quantity,
        "stop_price": stop,
        "target_price": target
    }


def sell(quantity=100):

    return {
        "side": "SELL",
        "quantity": quantity,
        "stop_price": None,
        "target_price": None
    }


class ExitPositionCycleTests(unittest.TestCase):

    def test_first_purchase(self):

        result = replay_exit_prices(
            [buy()], 100
        )

        self.assertEqual(
            result["stop_price"], 248000
        )

        self.assertEqual(
            result["target_price"], 254000
        )


    def test_closed_position(self):

        result = replay_exit_prices(
            [buy(), sell()], 0
        )

        self.assertIsNone(result)


    def test_reopened_position(self):

        result = replay_exit_prices(
            [
                buy(),
                sell(),
                buy(
                    stop=268000,
                    target=274000
                )
            ],
            100
        )

        self.assertEqual(
            result["stop_price"], 268000
        )

        self.assertEqual(
            result["target_price"], 274000
        )


    def test_partial_sell(self):

        result = replay_exit_prices(
            [
                buy(quantity=300),
                sell(quantity=100)
            ],
            200
        )

        self.assertEqual(
            result["stop_price"], 248000
        )


    def test_multiple_buy_fills(self):

        result = replay_exit_prices(
            [
                buy(),
                buy(
                    stop=249000,
                    target=253000
                )
            ],
            200
        )

        self.assertEqual(
            result["stop_price"], 249000
        )

        self.assertEqual(
            result["target_price"], 253000
        )


    def test_multiple_cycles(self):

        result = replay_exit_prices(
            [
                buy(),
                sell(),
                buy(
                    stop=268000,
                    target=274000
                ),
                sell(),
                buy(
                    stop=298000,
                    target=304000
                )
            ],
            100
        )

        self.assertEqual(
            result["stop_price"], 298000
        )

        self.assertEqual(
            result["target_price"], 304000
        )


    def test_quantity_mismatch(self):

        with self.assertRaises(RuntimeError):

            replay_exit_prices(
                [buy()], 200
            )


    def test_oversell(self):

        with self.assertRaises(RuntimeError):

            replay_exit_prices(
                [
                    buy(),
                    sell(quantity=200)
                ],
                0
            )


    def test_invalid_exit_prices(self):

        with self.assertRaises(RuntimeError):

            replay_exit_prices(
                [
                    buy(
                        stop=260000,
                        target=250000
                    )
                ],
                100
            )


    def test_conflicting_exit_prices(self):

        with self.assertRaises(RuntimeError):

            replay_exit_prices(
                [
                    buy(),
                    buy(
                        stop=268000,
                        target=274000
                    )
                ],
                200
            )


if __name__ == "__main__":

    unittest.main()
