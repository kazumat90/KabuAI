import unittest

from decimal import Decimal

from tick_size import (
    get_tick_size,
    round_price,
    is_valid_price,
    TickSizeError
)


class TickSizeTests(unittest.TestCase):

    def test_topix500(self):

        self.assertEqual(
            get_tick_size(2528, "10003"),
            Decimal("0.5")
        )

    def test_standard(self):

        self.assertEqual(
            get_tick_size(2528, "10000"),
            Decimal("1")
        )

    def test_round_down(self):

        self.assertEqual(
            round_price(
                2510.54874,
                "10003",
                "DOWN"
            ),
            Decimal("2510.5")
        )

    def test_round_up(self):

        self.assertEqual(
            round_price(
                2562.90252,
                "10003",
                "UP"
            ),
            Decimal("2563.0")
        )

    def test_boundary(self):

        self.assertEqual(
            get_tick_size(3000, "10003"),
            Decimal("0.5")
        )

        self.assertEqual(
            get_tick_size(3001, "10003"),
            Decimal("1")
        )

    def test_boundary_rounding(self):

        self.assertEqual(
            round_price(
                3000.1,
                "10000",
                "DOWN"
            ),
            Decimal("3000")
        )

    def test_valid_price(self):

        self.assertTrue(
            is_valid_price(2528.5, "10003")
        )

        self.assertFalse(
            is_valid_price(2528.3, "10003")
        )

    def test_unknown_group(self):

        with self.assertRaises(TickSizeError):

            get_tick_size(2528, "99999")

    def test_invalid_price(self):

        with self.assertRaises(TickSizeError):

            get_tick_size(float("nan"), "10003")

    def test_invalid_direction(self):

        with self.assertRaises(TickSizeError):

            round_price(2528, "10003", "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
