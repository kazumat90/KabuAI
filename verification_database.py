import sqlite3
import json

from contextlib import closing

from database import DB_PATH
from paper_config import PaperConfig as C


def require(condition, message):

    if not condition:

        raise RuntimeError(message)


def main():

    uri = (
        DB_PATH.resolve().as_uri()
        + "?mode=ro"
    )

    with closing(
        sqlite3.connect(uri, uri=True)
    ) as conn:

        conn.row_factory = sqlite3.Row

        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")

        integrity = [
            row[0]
            for row in conn.execute(
                "PRAGMA integrity_check"
            )
        ]

        require(
            integrity == ["ok"],
            "SQLite integrity check failed"
        )

        foreign_errors = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        require(
            not foreign_errors,
            "Foreign key check failed"
        )

        expected = {
            "paper_accounts": 1,
            "paper_ledger": 1,
            "paper_orders": 0,
            "paper_order_events": 0,
            "paper_fills": 0,
            "paper_positions": 0,
            "paper_sell_orders": 0,
            "paper_sell_fills": 0,
            "paper_sell_events": 0
        }

        counts = {}

        for table, expected_count in expected.items():

            count = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            counts[table] = count

            require(
                count == expected_count,
                f"Unexpected row count: {table}"
            )

        account = conn.execute("""
            SELECT *
            FROM paper_accounts
            WHERE id = ?
        """, (C.ACCOUNT_ID,)).fetchone()

        require(
            account is not None,
            "Paper account missing"
        )

        capital = (
            C.INITIAL_CAPITAL * C.MONEY_SCALE
        )

        require(
            account["mode"] == "PAPER",
            "Invalid account mode"
        )

        require(
            account["initial_capital"] == capital,
            "Initial capital mismatch"
        )

        require(
            account["cash_balance"] == capital,
            "Cash balance mismatch"
        )

        require(
            account["reserved_cash"] == 0,
            "Unexpected reserved cash"
        )

        require(
            account["realized_pnl"] == 0,
            "Unexpected realized PnL"
        )

        ledger = conn.execute("""
            SELECT *
            FROM paper_ledger
            WHERE account_id = ?
        """, (C.ACCOUNT_ID,)).fetchone()

        require(
            ledger is not None,
            "Initial ledger missing"
        )

        require(
            ledger["event_type"] == "INITIAL_CAPITAL"
            and ledger["cash_delta"] == capital
            and ledger["balance_after"] == capital,
            "Initial ledger mismatch"
        )

        result = {
            "mode": "PAPER",
            "validation_profile": "UNUSED_ACCOUNT",
            "database_integrity": "PASS",
            "foreign_keys": "PASS",
            "account_integrity": "PASS",
            "table_counts": counts,
            "cash_unchanged": True,
            "reserved_cash_zero": True,
            "realized_pnl_zero": True,
            "order_allowed": False
        }

        print(json.dumps(
            result,
            ensure_ascii=False,
            indent=2
        ))

        print("DATABASE VERIFICATION PASSED")


if __name__ == "__main__":

    main()
