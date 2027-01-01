import sqlite3
import json

from contextlib import closing

from database import DB_PATH
from paper_config import PaperConfig as C
from paper_portfolio_integrity import verify_portfolio
from paper_sell_manager import verify_sell_state
from paper_risk_snapshot import build_account_snapshot


def require(condition, message):

    if not condition:
        raise RuntimeError(message)


def verify_database(conn):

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

    require(
        not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall(),
        "Foreign key check failed"
    )

    tables = (
        "paper_accounts",
        "paper_ledger",
        "paper_orders",
        "paper_order_events",
        "paper_fills",
        "paper_positions",
        "paper_sell_orders",
        "paper_sell_fills",
        "paper_sell_events"
    )

    counts = {}

    for table in tables:

        counts[table] = conn.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

    require(
        counts["paper_accounts"] == 1,
        "Invalid account count"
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

    require(
        account["mode"] == "PAPER",
        "Invalid account mode"
    )

    require(
        account["initial_capital"]
        == C.INITIAL_CAPITAL * C.MONEY_SCALE,
        "Initial capital mismatch"
    )

    verify_portfolio(conn)
    verify_sell_state(conn)

    snapshot = build_account_snapshot(conn)

    cost = conn.execute("""
        SELECT COALESCE(SUM(acquisition_cost), 0)
        FROM paper_positions
        WHERE account_id = ?
    """, (C.ACCOUNT_ID,)).fetchone()[0]

    require(
        account["cash_balance"] + cost
        == account["initial_capital"]
           + account["realized_pnl"],
        "Accounting conservation failed"
    )

    require(
        0 <= account["reserved_cash"]
        <= account["cash_balance"],
        "Invalid cash reservation"
    )

    return {
        "mode": "PAPER",
        "validation_profile": "PAPER_ACCOUNT",
        "database_integrity": "PASS",
        "foreign_keys": "PASS",
        "account_integrity": "PASS",
        "portfolio_integrity": "PASS",
        "sell_integrity": "PASS",
        "accounting_conservation": "PASS",
        "table_counts": counts,
        "position_count": snapshot["position_count"],
        "pending_buy_count": snapshot["pending_buy_count"],
        "order_allowed": False
    }


def main():

    uri = DB_PATH.resolve().as_uri() + "?mode=ro"

    with closing(
        sqlite3.connect(uri, uri=True)
    ) as conn:

        conn.row_factory = sqlite3.Row

        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")

        result = verify_database(conn)

        print(json.dumps(
            result,
            ensure_ascii=False,
            indent=2
        ))

        print("DATABASE VERIFICATION PASSED")


if __name__ == "__main__":

    main()
