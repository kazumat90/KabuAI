import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

import database

from paper_database import (
    initialize_account,
    get_account,
    get_ledger,
    verify_account,
    to_minor,
    from_minor,
    PaperAccountError
)


class PaperAccountTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()

        self.addCleanup(self.temp.cleanup)

        db = patch.object(
            database,
            "DB_PATH",
            Path(self.temp.name) / "paper.sqlite3"
        )

        db.start()

        self.addCleanup(db.stop)


    def test_initialize(self):

        self.assertTrue(initialize_account())

        account = get_account()

        self.assertEqual(
            account["cash_balance"], 500000
        )

        self.assertEqual(
            account["available_cash"], 500000
        )

        self.assertEqual(
            account["mode"], "PAPER"
        )


    def test_duplicate_initialization(self):

        self.assertTrue(initialize_account())

        self.assertFalse(initialize_account())

        self.assertEqual(len(get_ledger()), 1)


    def test_initial_ledger(self):

        initialize_account()

        ledger = get_ledger()

        self.assertEqual(
            ledger[0]["event_type"],
            "INITIAL_CAPITAL"
        )

        self.assertEqual(
            ledger[0]["cash_delta"],
            500000
        )


    def test_integrity(self):

        initialize_account()

        self.assertTrue(verify_account())


    def test_balance_mismatch(self):

        initialize_account()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_accounts
                SET cash_balance = cash_balance - 100
            """)

        with self.assertRaises(PaperAccountError):

            verify_account()


    def test_ledger_mismatch(self):

        initialize_account()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_ledger
                SET balance_after = balance_after - 100
            """)

        with self.assertRaises(PaperAccountError):

            verify_account()


    def test_money_conversion(self):

        self.assertEqual(
            to_minor(2528.5), 252850
        )

        self.assertEqual(
            from_minor(252850), 2528.5
        )


    def test_invalid_money(self):

        for value in (
            float("nan"),
            float("inf"),
            True,
            "invalid",
            0.001
        ):

            with self.subTest(value=value):

                with self.assertRaises(PaperAccountError):

                    to_minor(value)


    def test_initialization_does_not_reset(self):

        initialize_account()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_accounts
                SET cash_balance = 40000000
            """)

            conn.execute("""
                INSERT INTO paper_ledger (
                    account_id,
                    event_type,
                    event_key,
                    cash_delta,
                    balance_after,
                    created_at
                )
                VALUES (
                    1, 'TEST', 'TEST:1',
                    -10000000, 40000000, ?
                )
            """, (database.now(),))

        self.assertFalse(initialize_account())

        self.assertEqual(
            get_account()["cash_balance"],
            400000
        )

        self.assertTrue(verify_account())


    def test_reserved_cash(self):

        initialize_account()

        with database.connect_db() as conn:

            conn.execute("""
                UPDATE paper_accounts
                SET reserved_cash = 10000000
            """)

        self.assertEqual(
            get_account()["available_cash"],
            400000
        )


if __name__ == "__main__":

    unittest.main()
